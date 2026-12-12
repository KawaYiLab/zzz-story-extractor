import gzip
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from zzz_story import upload
from zzz_story.cli import main

LOGIN = "/v1/auth/login"
UPLOAD = "/v1/admin/story/corpus"
LOGOUT = "/v1/auth/logout"
JOB = "/v1/admin/story/imports/7"
RECEIPT = {"id": "42", "sourceVersion": "3.3.0", "active": True}
QUEUED = {"id": "7", "state": "queued", "stage": "queued", "progressDone": 0, "progressTotal": 0}
STORING = {**QUEUED, "state": "running", "stage": "storing", "progressDone": 30, "progressTotal": 120}
DONE = {**QUEUED, "state": "succeeded", "stage": "done", "corpus": RECEIPT, "reused": False}


@pytest.fixture
def backend(monkeypatch):
    calls = []
    replies = {
        LOGIN: (200, {"token": "iks_session"}),
        UPLOAD: (202, QUEUED),
        JOB: [(200, STORING), (200, DONE)],
        LOGOUT: (204, None),
    }
    monkeypatch.setattr(upload, "_sleep", lambda seconds: None)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def respond(self):
            size = int(self.headers.get("Content-Length", 0))
            calls.append((self.command, self.path, self.headers, self.rfile.read(size)))
            reply = replies[self.path]
            if isinstance(reply, list):
                reply = reply.pop(0) if len(reply) > 1 else reply[0]
            status, value, *extra = reply
            body = b"" if value is None else json.dumps(value).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            for name, header in (extra[0] if extra else {}).items():
                self.send_header(name, header)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = do_POST = do_PUT = respond

    with HTTPServer(("127.0.0.1", 0), Handler) as httpd:
        url = f"http://127.0.0.1:{httpd.server_port}"
        monkeypatch.setenv("IK_SERVER", url)
        monkeypatch.setenv("NO_PROXY", "127.0.0.1")
        for var in ("IK_ACCOUNT", "IK_PASSWORD", "IK_TOKEN"):
            monkeypatch.delenv(var, raising=False)
        thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        try:
            yield url, calls, replies
        finally:
            httpd.shutdown()
            thread.join()


@pytest.fixture
def bundle(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "out/story-corpus.json.gz"
    path.parent.mkdir()
    data = {"format": 1, "manifest": {"source_version": "3.3.0"}, "story": '{"text":"哲与铃"}\n'}
    path.write_bytes(gzip.compress(json.dumps(data, ensure_ascii=False).encode(), mtime=42))
    return path


def test_upload_prompts_and_sends_the_exact_file(backend, bundle, monkeypatch, capsys):
    url, calls, _ = backend
    monkeypatch.setattr("builtins.input", lambda prompt: "admin@example.test")
    monkeypatch.setattr("getpass.getpass", lambda prompt: "private-password")
    data = bundle.read_bytes()
    assert main(["upload", "--server", url + "/"]) == 0
    assert [(m, p) for m, p, _, _ in calls] == [
        ("POST", LOGIN), ("PUT", UPLOAD), ("GET", JOB), ("GET", JOB), ("POST", LOGOUT)
    ]
    assert json.loads(calls[0][3]) == {"identifier": "admin@example.test", "password": "private-password", "client": "app"}
    assert {c[2]["Authorization"] for c in calls[1:]} == {"Bearer iks_session"}
    assert calls[1][2]["Content-Type"] == "application/gzip"
    assert calls[1][3] == bundle.read_bytes() == data
    captured = capsys.readouterr()
    assert "语料已生效" in captured.out and "3.3.0" in captured.out and "42" in captured.out
    assert "任务 7" in captured.out and "写入数据库 30/120（25%）" in captured.out
    assert "private-password" not in captured.out + captured.err and "iks_session" not in captured.out + captured.err


def test_upload_with_existing_token_only_sends_the_bundle(backend, bundle, monkeypatch):
    _, calls, _ = backend
    monkeypatch.setenv("IK_TOKEN", "iks_existing")
    assert main(["upload"]) == 0
    assert [(m, p) for m, p, _, _ in calls] == [("PUT", UPLOAD), ("GET", JOB), ("GET", JOB)]
    assert calls[0][2]["Authorization"] == calls[2][2]["Authorization"] == "Bearer iks_existing"
    assert calls[0][3] == bundle.read_bytes()


@pytest.mark.parametrize(("status", "body", "error"), [
    (403, {"detail": "需要管理员权限"}, "需要管理员权限"),
    (503, {"detail": "剧情库正在更新"}, "剧情库正在更新"),
    (202, None, "回执"),
    (202, {"state": "queued"}, "导入任务 ID"),
    (201, None, "回执"),
    (201, {**RECEIPT, "active": False}, "尚未确认"),
    (201, {"active": True}, "缺少语料版本信息"),
])
def test_unsuccessful_upload_reports_error_and_logs_out(backend, bundle, monkeypatch, capsys, status, body, error):
    _, calls, replies = backend
    replies[UPLOAD] = (status, body)
    monkeypatch.setenv("IK_ACCOUNT", "admin")
    monkeypatch.setenv("IK_PASSWORD", "private-password")
    assert main(["upload"]) != 0
    assert [p for _, p, _, _ in calls] == [LOGIN, UPLOAD, LOGOUT]
    captured = capsys.readouterr()
    assert error in captured.err and "语料已生效" not in captured.out


def test_login_failure_stops_before_upload(backend, bundle, monkeypatch, capsys):
    _, calls, replies = backend
    replies[LOGIN] = (401, {"detail": "账号或密码错误"})
    monkeypatch.setenv("IK_PASSWORD", "wrong-password")
    assert main(["upload", "--account", "admin"]) != 0
    assert [p for _, p, _, _ in calls] == [LOGIN]
    assert "账号或密码错误" in capsys.readouterr().err


def test_missing_bundle_stops_before_credentials_or_network(backend, tmp_path, monkeypatch, capsys):
    _, calls, _ = backend
    monkeypatch.chdir(tmp_path)
    assert main(["upload"]) != 0
    assert "一键提取.cmd" in capsys.readouterr().err
    assert calls == [] and not (tmp_path / "out").exists()


def test_older_backend_that_imports_synchronously_still_works(backend, bundle, monkeypatch, capsys):
    _, calls, replies = backend
    replies[UPLOAD] = (201, RECEIPT)
    monkeypatch.setenv("IK_TOKEN", "iks_existing")
    assert main(["upload"]) == 0
    assert [p for _, p, _, _ in calls] == [UPLOAD]
    assert "语料已生效" in capsys.readouterr().out


def test_failed_import_job_reports_the_reason(backend, bundle, monkeypatch, capsys):
    _, calls, replies = backend
    failed = {**QUEUED, "state": "failed", "stage": "failed",
              "error": {"code": "STORY_BUNDLE_INVALID", "message": "语料包不合格：主线为空"}}
    replies[JOB] = [(200, STORING), (200, failed)]
    monkeypatch.setenv("IK_ACCOUNT", "admin")
    monkeypatch.setenv("IK_PASSWORD", "private-password")
    assert main(["upload"]) != 0
    assert [p for _, p, _, _ in calls] == [LOGIN, UPLOAD, JOB, JOB, LOGOUT]
    captured = capsys.readouterr()
    assert "主线为空" in captured.err and "任务 7" in captured.err and "生效版本保持不变" in captured.err
    assert "语料已生效" not in captured.out


def test_busy_receiver_is_retried_after_retry_after(backend, bundle, monkeypatch, capsys):
    _, calls, replies = backend
    waits = []
    monkeypatch.setattr(upload, "_sleep", waits.append)
    replies[UPLOAD] = [(503, {"detail": "busy"}, {"Retry-After": "1"}), (202, QUEUED)]
    replies[JOB] = (200, DONE)
    monkeypatch.setenv("IK_TOKEN", "iks_existing")
    assert main(["upload"]) == 0
    assert [p for _, p, _, _ in calls] == [UPLOAD, UPLOAD, JOB]
    assert calls[0][3] == calls[1][3] == bundle.read_bytes()
    assert waits[0] == 1
    assert "重试" in capsys.readouterr().out


def test_polling_survives_a_backend_restart(backend, bundle, monkeypatch, capsys):
    _, calls, replies = backend
    replies[JOB] = [(502, None), (503, {"detail": "starting"}), (200, STORING), (200, DONE)]
    monkeypatch.setenv("IK_TOKEN", "iks_existing")
    assert main(["upload"]) == 0
    assert [p for _, p, _, _ in calls] == [UPLOAD, JOB, JOB, JOB, JOB]
    assert "语料已生效" in capsys.readouterr().out


def test_giving_up_waiting_says_the_server_keeps_importing(backend, bundle, monkeypatch, capsys):
    _, calls, replies = backend
    replies[JOB] = (200, STORING)
    monkeypatch.setattr(upload, "WAIT_LIMIT", -1)
    monkeypatch.setenv("IK_TOKEN", "iks_existing")
    assert main(["upload"]) != 0
    assert [p for _, p, _, _ in calls] == [UPLOAD]
    err = capsys.readouterr().err
    assert "等待超时" in err and "导入任务 7 仍在服务器上进行" in err


def test_interrupting_the_wait_keeps_the_server_job(backend, bundle, monkeypatch, capsys):
    _, calls, _ = backend

    def interrupt(seconds):
        raise KeyboardInterrupt

    monkeypatch.setattr(upload, "_sleep", interrupt)
    monkeypatch.setenv("IK_ACCOUNT", "admin")
    monkeypatch.setenv("IK_PASSWORD", "private-password")
    assert main(["upload"]) != 0
    assert [p for _, p, _, _ in calls] == [LOGIN, UPLOAD, LOGOUT]
    assert "已停止等待" in capsys.readouterr().err
