"""Keep format-1 metadata readable by the server's bounded JSON parser."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .writers import _atomic_write_text, write_json

# The server parses the manifest as one bounded value, and lore
# members as streams. Only move the optional diagnostics when necessary.
MAX_METADATA_BYTES = 1024 * 1024
DIAGNOSTICS = "narrative/playback/diagnostics.jsonl"


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _fits(value):
    return len(_json(value).encode("utf-8")) <= MAX_METADATA_BYTES


def package_metadata(manifest):
    """Return a compact manifest and optional member, without changing the caller's index."""
    if _fits(manifest):
        return manifest, None
    playback = dict(manifest.get("playback") or {})
    diagnostics = playback.pop("diagnostics", None)
    if not isinstance(diagnostics, dict) or not diagnostics or "diagnostics_file" in playback:
        raise ValueError("语料清单超过绳网后端的 1 MiB 上限")
    member = "".join(_json(dict(name=k, value=v)) + "\n" for k, v in diagnostics.items())
    playback["diagnostics_file"] = dict(
        path=DIAGNOSTICS, count=len(diagnostics), sha256=hashlib.sha256(member.encode()).hexdigest()
    )
    compact = dict(manifest, playback=playback)
    if not _fits(compact):
        raise ValueError("拆分播放诊断后，语料清单仍超过绳网后端的 1 MiB 上限")
    return compact, member


def restore_metadata(manifest, read):
    """Only read the known member. A supplied filename is never resolved on disk."""
    if not isinstance(manifest, dict):
        raise ValueError("缺少语料清单")
    playback = manifest.get("playback")
    if not isinstance(playback, dict) or "diagnostics_file" not in playback:
        return manifest
    ref = playback["diagnostics_file"]
    if (not isinstance(ref, dict) or ref.get("path") != DIAGNOSTICS or "diagnostics" in playback
            or type(ref.get("count")) is not int or ref["count"] <= 0):
        raise ValueError("播放诊断清单格式不符")
    raw = read(DIAGNOSTICS)
    if not isinstance(raw, str) or hashlib.sha256(raw.encode()).hexdigest() != ref.get("sha256"):
        raise ValueError("播放诊断文件缺失或摘要不符")
    diagnostics = {}
    for line in raw.removesuffix("\n").split("\n"):
        row = json.loads(line)
        if (not isinstance(row, dict) or set(row) != {"name", "value"} or not isinstance(row["name"], str)
                or not row["name"] or row["name"] in diagnostics):
            raise ValueError("播放诊断字段无效或重复")
        diagnostics[row["name"]] = row["value"]
    if len(diagnostics) != ref["count"]:
        raise ValueError("播放诊断条数与清单不符")
    restored = dict(playback, diagnostics=diagnostics)
    del restored["diagnostics_file"]
    return dict(manifest, playback=restored)


def read_manifest(directory: Path) -> dict:
    manifest = json.loads((directory / "manifest.json").read_bytes())
    return restore_metadata(manifest, lambda name: (directory / "lore" / name).read_bytes().decode("utf-8"))


def save_manifest(directory: Path, manifest: dict) -> None:
    compact, member = package_metadata(manifest)
    if member is not None:
        _atomic_write_text(directory / "lore" / DIAGNOSTICS, member, newline="\n")
    write_json(directory / "manifest.json", compact)
