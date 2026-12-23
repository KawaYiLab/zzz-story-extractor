"""Resolve optional playback assets against the same active resource manifest."""

from __future__ import annotations

import hashlib
import json
import struct
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import xxhash

from ..catalog import (
    Catalog,
    find_catalog_block,
    map_story_assets,
    resource_block_dirs,
    resource_manifest,
)
from ..mhy1 import MhyError, extract_mhy_named_files


def _verified(roots: tuple[Path, ...], key: str, entry: dict | None) -> tuple[Path, bytes] | None:
    if not entry:
        return None
    for folder in roots:
        path = folder.parent / key
        if not path.is_file() or path.stat().st_size != entry["fileSize"]:
            continue
        data = path.read_bytes()
        if str(xxhash.xxh64(data).intdigest()) == str(entry["md5"]):
            return path, data
    return None


@dataclass(slots=True)
class Resources:
    roots: tuple[Path, ...]
    entries: dict[str, dict]
    catalog: Catalog
    digest: str
    missing: set[str] = field(default_factory=set)

    @classmethod
    def open(cls, game: Path) -> Resources:
        roots = resource_block_dirs(game)
        manifest = next((resource_manifest(p) for p in roots if resource_manifest(p).is_file()), None)
        if not manifest:
            raise ValueError("缺少本机资源清单")
        raw = manifest.read_bytes()
        entries = {item["remoteName"]: item for item in json.loads(raw)["files"]}
        catalog_path = find_catalog_block(game)
        key = f"Blocks/{catalog_path.name}"
        source = _verified(roots, key, entries.get(key))
        if not source:
            raise ValueError("资源目录与清单不符")
        return cls(roots, entries, Catalog.from_path(source[0]), hashlib.sha256(raw).hexdigest())

    def locate(self, paths: set[str]) -> dict[int, set[str]]:
        return map_story_assets(self.catalog, paths)[0] if paths else {}

    def cabs(self, block: int) -> Iterator[tuple[str, bytes]]:
        key = f"Blocks/{block}.blk"
        try:
            if source := _verified(self.roots, key, self.entries.get(key)):
                yield from extract_mhy_named_files(source[1])
                return
        except (OSError, MhyError, ValueError, struct.error):
            # An optional block may be corrupt or removed during an update.
            pass
        self.missing.add(key)


def unity_scripts(cab: bytes, *, externals: list | None = None) -> tuple[dict[int, bytes], dict[int, str]]:
    """Collect local MonoBehaviour payloads with their verified MonoScript class names."""
    import UnityPy

    env = UnityPy.load(cab)
    if externals is not None and len(env.files) == 1:
        externals.extend(ref.path for ref in getattr(next(iter(env.files.values())), "externals", ()))
    classes = {o.path_id: o.read().m_ClassName for o in env.objects if o.class_id == 115}
    objects = {}
    names = {}
    for obj in env.objects:
        if obj.class_id != 114:
            continue
        raw = obj.get_raw_data()
        if len(raw) < 32 or not raw[12]:
            continue
        file, script = struct.unpack_from("<iq", raw, 16)
        if file == 0 and script in classes:
            objects[obj.path_id] = raw
            names[obj.path_id] = classes[script]
    return objects, names
