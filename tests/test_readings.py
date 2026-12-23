"""The one-click extraction adds the readings, or says why the package has none."""

import gzip
import json
from types import SimpleNamespace

import pytest

from zzz_story import cli, readings

PLAYBACK = dict(status="partial", files=dict(legacy="legacy.jsonl"))


def _corpus(folder, version=readings.VERSION, playback=PLAYBACK):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "story.jsonl").write_text("{}\n", encoding="utf8")
    (folder / "manifest.json").write_text(json.dumps(dict(source_version=version, playback=playback)), encoding="utf8")


def _runs(monkeypatch, failing="", warning=""):
    calls = []

    def run(command, **_):
        calls.append(command[1:])
        failed = bool(failing) and failing in command[1]
        return SimpleNamespace(returncode=int(failed), stderr="Traceback\n读本引用的原文不在语料中\n\n" if failed else warning)

    monkeypatch.setattr(readings.subprocess, "run", run)
    return calls


def _extract(monkeypatch, tmp_path, *arguments, **corpus):
    monkeypatch.setattr(cli, "extract", lambda out_dir, **_: _corpus(out_dir, **corpus))
    monkeypatch.setattr(cli, "write_bundle", lambda work, staged: staged.write_bytes(gzip.compress(b"new")))
    target = tmp_path / "out" / "story-corpus.json.gz"
    return cli.main(["--output", str(target), *arguments]), target


def test_every_export_runs_before_the_first_installation(monkeypatch, tmp_path):
    calls = _runs(monkeypatch)
    readings.add_readings(tmp_path / "corpus", tmp_path / "readings")
    names = [c[0].replace("\\", "/").rsplit("/", 1)[1] for c in calls]
    assert names == ["export_season1.py", "outline_season1.py", *["export_readings.py"] * 2, "export_stories.py", *["install_playback_lore.py"] * 4]
    assert all((readings.SCRIPTS / n).is_file() for n in names)
    exported = [c[c.index("--output") + 1] for c in calls if "--output" in c]
    # the story table counts what the seasons left over, and every export is installed once
    assert [v for a, v in zip(calls[4], calls[4][1:]) if a == "--reading"] == exported[:3]
    assert [c[2] for c in calls[5:]] == exported and calls[-1][-1] == "--stories"


def test_a_finished_export_still_shows_its_warnings(monkeypatch, tmp_path, capsys):
    _runs(monkeypatch, warning="Chapter250 有 1 个场景指定的任务不在读本里\n")
    readings.add_readings(tmp_path / "corpus", tmp_path / "readings")
    assert "Chapter250 有 1 个场景指定的任务不在读本里" in capsys.readouterr().out


def test_a_package_with_readings_says_so(monkeypatch, tmp_path, capsys):
    calls = _runs(monkeypatch)
    code, target = _extract(monkeypatch, tmp_path)
    assert code == 0 and len(calls) == 9 and gzip.decompress(target.read_bytes()) == b"new"
    assert "已包含读本、剧情脉络和故事总表" in capsys.readouterr().out
    assert [p.name for p in target.parent.iterdir()] == [target.name]


@pytest.mark.parametrize("arguments, corpus, reason", [
    ((), dict(version="3.5.0"), "这份语料是 3.5.0"),
    ((), dict(playback=dict(status="unavailable")), "没有读到同版本的本机游戏数据"),
    (("--no-readings",), {}, "已指定 --no-readings"),
])
def test_a_package_without_readings_warns_before_the_upload(monkeypatch, tmp_path, capsys, arguments, corpus, reason):
    calls = _runs(monkeypatch)
    code, target = _extract(monkeypatch, tmp_path, *arguments, **corpus)
    text = capsys.readouterr().out
    assert code == 0 and target.is_file() and not calls
    assert reason in text and "只有原文" in text and "上传会整包替换线上语料" in text


def test_a_failed_export_keeps_the_old_package(monkeypatch, tmp_path, capsys):
    old = tmp_path / "out" / "story-corpus.json.gz"
    old.parent.mkdir()
    old.write_bytes(b"old")
    calls = _runs(monkeypatch, failing="outline_season1")
    code, target = _extract(monkeypatch, tmp_path)
    assert code == 1 and len(calls) == 2 and target.read_bytes() == b"old"
    text = capsys.readouterr().err
    assert "第一季剧情脉络没有生成（读本引用的原文不在语料中）" in text and r".\.venv\Scripts\python.exe -m zzz_story --no-readings" in text


def test_the_option_belongs_to_the_extraction():
    with pytest.raises(SystemExit):
        cli.main(["--no-readings", "upload"])


def test_the_export_processes_are_real(tmp_path):
    # Without a corpus the first script fails by itself, and its own message reaches the user.
    with pytest.raises(RuntimeError, match="第一季读本没有生成（导出失败"):
        readings.add_readings(tmp_path / "missing", tmp_path / "readings")
