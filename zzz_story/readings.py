"""Add the readings, the outlines and the story table to a finished extraction."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

from .fetch import PROJECT_ROOT
from .manifest import read_manifest

SCRIPTS = PROJECT_ROOT / "scripts"
# The order of the stories was checked against this version. A new one needs a review first.
VERSION = "3.4.0"


def missing_basis(corpus: Path) -> str:
    """Why this extraction cannot get readings, or an empty string."""
    manifest = read_manifest(corpus)
    version = manifest.get("source_version")
    if version != VERSION:
        return f"读本目前只适配 {VERSION}，这份语料是 {version}"
    playback = manifest.get("playback") or {}
    if playback.get("status") != "partial" or "legacy" not in playback.get("files", {}):
        return "没有读到同版本的本机游戏数据，无法确定剧情先后"
    return ""


def _steps(corpus: Path, folder: Path) -> Iterator[tuple]:
    seasons = {n: folder / f"season{n}" for n in (1, 2, 3)}
    stories = folder / "stories"
    yield "第一季读本", "export_season1.py", corpus, "--mcp", "--output", seasons[1]
    yield "第一季剧情脉络", "outline_season1.py", corpus, seasons[1]
    for n in (2, 3):
        yield f"第{'二三'[n - 2]}季读本和剧情脉络", "export_readings.py", corpus, "--season", n, "--output", seasons[n]
    known = [v for path in seasons.values() for v in ("--reading", path)]
    yield "其他故事的读本、剧情脉络和故事总表", "export_stories.py", corpus, "--output", stories, *known
    # Every export reads the untouched extraction, so nothing is installed before the last one is done.
    for n, path in seasons.items():
        yield f"第{'一二三'[n - 1]}季的安装文件", "install_playback_lore.py", corpus, path, "--season", n
    yield "其他故事的安装文件", "install_playback_lore.py", corpus, stories, "--stories"


def add_readings(corpus: Path, folder: Path) -> None:
    """Run the export scripts one after another. Each needs about 2 GB, which a process of its own gives back."""
    folder.mkdir(parents=True, exist_ok=True)
    for label, script, *arguments in _steps(corpus, folder):
        print(f"正在生成{label}……", flush=True)
        done = subprocess.run(
            [sys.executable, str(SCRIPTS / script), *map(str, arguments)], cwd=PROJECT_ROOT,
            env={**os.environ, "PYTHONUTF8": "1"}, capture_output=True, encoding="utf-8", errors="replace",
        )
        lines = [v.strip() for v in done.stderr.splitlines() if v.strip()]
        if done.returncode:
            raise RuntimeError(f"{label}没有生成（{lines[-1] if lines else f'退出码 {done.returncode}'}）")
        # A script that finished may still name scenes it could not place.
        for line in lines:
            print(f"  {line}", flush=True)
