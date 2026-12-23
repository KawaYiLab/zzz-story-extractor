"""Read selected text members of a local extraction directory or a format-1 gzip bundle."""

from __future__ import annotations

import gzip
import hashlib
import json
from collections.abc import Iterator
from pathlib import Path

from .bundle import MAX_BUNDLE_BYTES, MAX_UPLOAD_BYTES
from .manifest import read_manifest, restore_metadata


class CorpusReader:
    def __init__(self, source: Path, *members: str):
        self.source = source
        self._text: dict[str, str] = {}
        if source.is_dir():
            self.manifest = read_manifest(source)
        else:
            if source.stat().st_size > MAX_UPLOAD_BYTES:
                raise ValueError("本地语料包超过大小限制")
            with gzip.open(source, "rb") as handle:
                raw = handle.read(MAX_BUNDLE_BYTES + 1)
            if len(raw) > MAX_BUNDLE_BYTES:
                raise ValueError("语料解压后超过大小限制")
            package = json.loads(raw)
            del raw
            if not isinstance(package, dict) or package.get("format") != 1:
                raise ValueError("仅支持 format=1 的语料包")
            lore = package.get("lore", {})
            if not isinstance(lore, dict):
                raise ValueError("语料包的 lore 不是文件映射")
            self.manifest = restore_metadata(package.get("manifest"), lore.get)
            for name in members:
                value = (
                    lore.get(name[5:]) if name.startswith("lore/") else package.get(name.removesuffix(".jsonl"))
                )
                if value is not None:
                    if not isinstance(value, str):
                        raise ValueError(f"{name} 应为 JSONL 文本")
                    self._text[name] = value

    def has_member(self, member: str) -> bool:
        return (self.source / member).is_file() if self.source.is_dir() else member in self._text

    def rows(self, member: str) -> Iterator[dict]:
        if self.source.is_dir():
            with (self.source / member).open(encoding="utf-8") as handle:
                for line in handle:
                    if line.strip():
                        yield json.loads(line)
        else:
            if member not in self._text:
                raise ValueError(f"语料包缺少 {member}")
            # Only LF delimits JSONL. U+2028 and U+2029 can occur within a quote.
            text = self._text[member]
            start = 0
            while start < len(text):
                end = text.find("\n", start)
                if end == -1:
                    end = len(text)
                line = text[start:end]
                if line.strip():
                    yield json.loads(line)
                start = end + 1

    def digest(self, member: str) -> str:
        """Compare a member's published UTF-8 bytes with the manifest."""
        if self.source.is_dir():
            with (self.source / member).open("rb") as handle:
                return hashlib.file_digest(handle, "sha256").hexdigest()
        if member not in self._text:
            raise ValueError(f"语料包缺少 {member}")
        return hashlib.sha256(self._text[member].encode("utf-8")).hexdigest()
