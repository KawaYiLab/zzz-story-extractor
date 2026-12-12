"""Publish the extracted gzip bundle to the InterKnot story archive."""

import getpass
import os
import time
from pathlib import Path

import requests

DEFAULT_SERVER = "https://ik.tiwat.cn"
UPLOAD_PATH = "/v1/admin/story/corpus"
IMPORTS_PATH = "/v1/admin/story/imports"
# 轮询导入任务的间隔与最长等待时间（秒）。超时只是不再等待，服务器上的导入照常进行。
POLL_EVERY = 2.0
WAIT_LIMIT = 3 * 3600
# 后端正在接收另一份语料包时返回 503 和 Retry-After，按它重试几次。
UPLOAD_RETRIES = 5
# 轮询时连续这么多次网络错误或 5xx（比如后端正在重启）才放弃等待。
POLL_FAILURES = 15
STAGES = {
    "queued": "排队中",
    "preparing": "解压校验",
    "indexing": "建立索引",
    "storing": "写入数据库",
    "loading": "加载校验",
    "activating": "切换生效",
    "done": "完成",
    "failed": "失败",
}

_sleep = time.sleep
_clock = time.monotonic


def _reply(response: requests.Response, action: str, statuses: tuple[int, ...]) -> dict:
    try:
        body = response.json()
    except ValueError:
        body = None
    if response.status_code not in statuses:
        detail = (body.get("detail") or body.get("title") or body.get("code")) if isinstance(body, dict) else None
        raise RuntimeError(f"{action}返回 HTTP {response.status_code}" + (f"：{detail}" if detail else ""))
    if not isinstance(body, dict):
        raise RuntimeError(f"无法读取后端的{action}回执。")
    return body


def _login(session: requests.Session, server: str, account: str | None) -> str:
    try:
        account = account or input("绳网管理员邮箱或用户名：").strip()
        if not account:
            raise RuntimeError("请输入绳网管理员邮箱或用户名。")
        password = os.environ.get("IK_PASSWORD") or getpass.getpass("绳网管理员密码：")
    except EOFError:
        raise RuntimeError("需要管理员账号和密码，也可以设置 IK_TOKEN 后重试。") from None
    response = session.post(
        server + "/v1/auth/login", json={"identifier": account, "password": password, "client": "app"},
        timeout=30, allow_redirects=False,
    )
    token = _reply(response, "登录", (200,)).get("token")
    if not isinstance(token, str) or not token:
        raise RuntimeError("登录回执缺少会话令牌。")
    return token


def _put(session: requests.Session, server: str, data: bytes) -> requests.Response:
    for attempt in range(UPLOAD_RETRIES + 1):
        response = session.put(
            server + UPLOAD_PATH, data=data, headers={"Content-Type": "application/gzip"},
            timeout=(10, 300), allow_redirects=False,
        )
        retry_after = response.headers.get("Retry-After")
        if response.status_code != 503 or not retry_after or attempt == UPLOAD_RETRIES:
            return response
        try:
            delay = min(max(float(retry_after), 1.0), 30.0)
        except ValueError:
            delay = 5.0
        print(f"后端正在接收另一份语料包，{delay:g} 秒后重试……", flush=True)
        _sleep(delay)
    return response


def _activated(corpus: object) -> dict:
    if not isinstance(corpus, dict):
        raise RuntimeError("后端回执缺少语料版本信息。")
    if corpus.get("active") is not True:
        raise RuntimeError("后端尚未确认这份语料已生效。")
    if not corpus.get("id") or not corpus.get("sourceVersion"):
        raise RuntimeError("后端回执缺少语料版本信息。")
    return corpus


def _describe(job: dict) -> str:
    stage = job.get("stage") or job.get("state") or "?"
    text = f"导入进度：{STAGES.get(stage, stage)}"
    done, total = job.get("progressDone"), job.get("progressTotal")
    if isinstance(done, int) and isinstance(total, int) and total > 0:
        text += f" {done}/{total}（{done * 100 // total}%）"
    return text


def _wait(session: requests.Session, server: str, job: dict) -> dict:
    job_id = job.get("id")
    if not job_id:
        raise RuntimeError("后端回执缺少导入任务 ID。")
    url = f"{server}{IMPORTS_PATH}/{job_id}"
    pending = f"导入任务 {job_id} 仍在服务器上进行，可稍后在管理后台或 GET {IMPORTS_PATH}/{job_id} 查看结果。"
    deadline = _clock() + WAIT_LIMIT
    last = None
    failures = 0
    try:
        while True:
            state = job.get("state")
            line = _describe(job)
            if line != last and state != "failed":
                print(line, flush=True)
                last = line
            if state == "succeeded":
                return job
            if state == "failed":
                error = job.get("error") if isinstance(job.get("error"), dict) else {}
                reason = error.get("message") or error.get("code") or "原因未知"
                raise RuntimeError(f"导入失败（任务 {job_id}），生效版本保持不变：{reason}")
            if state not in ("queued", "running"):
                raise RuntimeError(f"无法识别导入任务的状态：{state}")
            if _clock() > deadline:
                raise RuntimeError(f"等待超时。{pending}")
            _sleep(POLL_EVERY)
            try:
                response = session.get(url, timeout=30, allow_redirects=False)
            except requests.RequestException as exc:
                response, error = None, type(exc).__name__
            else:
                error = f"HTTP {response.status_code}" if response.status_code >= 500 else None
            if error:
                failures += 1
                if failures >= POLL_FAILURES:
                    raise RuntimeError(f"多次查询导入进度失败（{error}）。{pending}")
                continue
            failures = 0
            job = _reply(response, "查询导入进度", (200,))
    except KeyboardInterrupt:
        raise RuntimeError(f"已停止等待。{pending}") from None


def upload_bundle(path: Path, server: str, *, account: str | None, token: str | None) -> None:
    if not path.is_file():
        raise RuntimeError(f"找不到 {path}，请先运行「一键提取.cmd」。")
    server = server.rstrip("/")
    data = path.read_bytes()
    print(f"准备将 {path.name}（{len(data) / 1024 / 1024:.1f} MB）上传到 {server}", flush=True)
    with requests.Session() as session:
        session.headers["User-Agent"] = "zzz-story-extractor/upload"
        owns_session = not token
        if owns_session:
            token = _login(session, server, account)
        session.headers["Authorization"] = f"Bearer {token}"
        try:
            print("正在上传……", flush=True)
            response = _put(session, server, data)
            if response.status_code == 202:
                job = _reply(response, "上传", (202,))
                print(f"上传完成，后端已开始导入（任务 {job.get('id')}），等待校验、建立索引并切换……", flush=True)
                job = _wait(session, server, job)
                corpus = _activated(job.get("corpus"))
                reused = "（与已有版本内容相同，直接复用）" if job.get("reused") else ""
            else:
                # 旧版后端同步导入，直接返回生效的版本。
                corpus = _activated(_reply(response, "上传", (200, 201)))
                reused = ""
            print(f"语料已生效{reused}。游戏版本 {corpus['sourceVersion']}，语料版本 ID {corpus['id']}。", flush=True)
        finally:
            if owns_session:
                try:
                    session.post(server + "/v1/auth/logout", timeout=30, allow_redirects=False)
                except requests.RequestException:
                    pass
