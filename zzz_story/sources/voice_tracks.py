"""Read subtitle keys from the selected Timeline's own Wwise audio tracks."""

from __future__ import annotations

import math
import struct
from collections.abc import Iterator

from .timeline_events import _string


def _references(data: bytes, offset: int) -> tuple[list[int], int]:
    size = struct.unpack_from("<I", data, offset)[0]
    end = offset + 4 + 12 * size
    if end > len(data):
        raise ValueError("incomplete Timeline track list")
    return [p for file, p in struct.iter_unpack("<iq", data[offset + 4 : end]) if file == 0 and p], end


def _walk(objects: dict[int, bytes], owner: int, origin: int) -> Iterator[tuple[int, int, int]]:
    roots, _ = _references(objects[owner], origin + 4)
    pending = [(ptr, owner) for ptr in roots]
    visited = {owner}
    while pending:
        ptr, parent = pending.pop()
        if ptr in visited or ptr not in objects:
            continue
        visited.add(ptr)
        raw = objects[ptr]
        name, offset = _string(raw, 28)
        if struct.unpack_from("<iq", raw, offset + 40) != (0, parent):
            continue
        children, cursor = _references(raw, offset + 52)
        pending.extend((p, ptr) for p in children)
        if name.startswith("Wwise Audio Track"):
            _, cursor = _string(raw, cursor)
            count = struct.unpack_from("<I", raw, cursor)[0]
            # 3.4 TimelineClip records in WwiseAudioTrack have a fixed
            # leading layout and stride. Refuse unknown extension fields.
            if count * 308 + 20 == len(raw) - cursor:
                for i in range(count):
                    yield ptr, i, cursor + i * 308


def _line(raw: bytes) -> tuple[str, str, tuple[int, int]] | None:
    kind, offset = _string(raw, 28)
    if not kind.startswith("WwiseAudioClip") or not raw[12]:
        return None
    voice, offset = _string(raw, offset)
    text_key, end = _string(raw, offset + 8)
    if not text_key.startswith("TL_") or len(raw) - end != 52:
        return None
    flags = struct.unpack_from("<II", raw, len(raw) - 8)
    return text_key, voice, flags


def timeline_voices(objects: dict[int, bytes], wanted: set[str]) -> list[dict]:
    result = []
    for timeline, raw in objects.items():
        if b"_Timeline" not in raw:
            continue
        try:
            name, offset = _string(raw, 28)
            stem = name.removesuffix("_Timeline")
            if name == stem or stem not in wanted:
                continue
            clips = []
            for track, position, cursor in _walk(objects, timeline, offset):
                payload = objects[track]
                seconds = struct.unpack_from("<d", payload, cursor + 8)[0]
                file, target = struct.unpack_from("<iq", payload, cursor + 24)
                if file or target not in objects or not math.isfinite(seconds) or seconds < 0:
                    continue
                if data := _line(objects[target]):
                    key, voice, flags = data
                    clips.append(
                        {
                            "resource": stem,
                            "timeline": timeline,
                            "track": track,
                            "clip": target,
                            "position": position,
                            "seconds": seconds,
                            "source_key": key,
                            "voice": voice,
                            "flags": list(flags),
                        }
                    )
            result.extend(clips)
        except (ValueError, struct.error):
            # Unfamiliar layouts do not establish route or timing evidence.
            continue
    return sorted(result, key=lambda x: (x["resource"], x["seconds"], x["track"], x["position"]))
