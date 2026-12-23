"""Stream the archive's format-1 JSON bundle into a gzip file."""

import gzip
import json
from pathlib import Path
from typing import TextIO

from .manifest import DIAGNOSTICS, package_metadata, read_manifest
from .validate import validate_narrative

MAX_UPLOAD_BYTES = 256 * 1024 * 1024
MAX_BUNDLE_BYTES = 2 * 1024 * 1024 * 1024
_AGENT_AUDIT = "agents/dialogue-audit.jsonl"
_LEGACY_AGENT_SUBSET = "agents/unassigned-dialogue.jsonl"


def _write_member(output: TextIO, path: Path) -> None:
    # Each JSONL or Markdown file is one JSON string in the archive protocol.
    output.write('"')
    with path.open(encoding="utf-8") as source:
        while chunk := source.read(128 * 1024):
            output.write(json.dumps(chunk, ensure_ascii=False)[1:-1])
    output.write('"')


def write_bundle(corpus: Path, destination: Path) -> None:
    manifest = read_manifest(corpus)
    validate_narrative(corpus, manifest)
    compact, diagnostics = package_metadata(manifest)
    if diagnostics is not None and (corpus / "lore" / DIAGNOSTICS).exists():
        if (corpus / "lore" / DIAGNOSTICS).read_bytes() != diagnostics.encode():
            raise ValueError("已有播放诊断文件与待写内容不符")
        diagnostics = None
    with gzip.open(destination, "wt", encoding="utf-8", newline="\n", compresslevel=6) as out:
        out.write('{"format":1,"manifest":')
        json.dump(compact, out, ensure_ascii=False, separators=(",", ":"))
        for name in ("story", "supplement", "extra"):
            out.write(f',"{name}":')
            path = corpus / f"{name}.jsonl"
            if name != "story" and not path.is_file():
                out.write("null")
            else:
                _write_member(out, path)
        out.write(',"lore":{')
        lore = corpus / "lore"
        members = {p.relative_to(lore).as_posix(): p for p in lore.rglob("*")
                   if p.is_file() and p.suffix in {".md", ".jsonl"}}
        # The server reads the unassigned subset only for older exports that
        # lack the full audit. Both files contain the same unassigned rows.
        if _AGENT_AUDIT in members:
            members.pop(_LEGACY_AGENT_SUBSET, None)
        for index, (name, path) in enumerate(sorted(members.items())):
            if index:
                out.write(",")
            out.write(json.dumps(name, ensure_ascii=False))
            out.write(":")
            _write_member(out, path)
        if diagnostics is not None:
            if members:
                out.write(",")
            out.write(json.dumps(DIAGNOSTICS) + ":")
            json.dump(diagnostics, out, ensure_ascii=False)
        out.write("}}")
        out.flush()
        if out.buffer.tell() > MAX_BUNDLE_BYTES:
            raise ValueError("语料包解压后超过绳网后端的 2 GiB 导入上限")
    if destination.stat().st_size > MAX_UPLOAD_BYTES:
        raise ValueError("语料包超过绳网后端的 256 MiB 上传上限")
