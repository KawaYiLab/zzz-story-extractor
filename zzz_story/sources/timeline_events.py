"""Unity Timeline markers that explicitly send an event back to a quest graph."""

from __future__ import annotations

import hashlib
import math
import re
import struct
from collections import defaultdict
from pathlib import Path

from .playback_resources import Resources

_EVENT = "Send Event To Graph Marker"
_TAG = re.compile(r"TL_C(\d)(\d)_[a-zA-Z0-9_]+")


def _string(raw: bytes, pos: int) -> tuple[str, int]:
    length = struct.unpack_from("<I", raw, pos)[0]
    end = pos + 4 + length
    if end > len(raw):
        raise ValueError("incomplete Unity string")
    return raw[pos + 4 : end].decode("utf-8"), (end + 3) & ~3


def _track_items(raw: bytes, parent: int) -> list[int]:
    # MarkerTrack 3.4. Its parent must point back to the exact TimelineAsset.
    if _string(raw, 28)[0] != "Markers" or struct.unpack_from("<iq", raw, 80) != (0, parent):
        return []
    _, offset = _string(raw, 96)
    clips, count = struct.unpack_from("<II", raw, offset)
    if clips or offset + 8 + 12 * count != len(raw):
        return []
    refs = struct.iter_unpack("<iq", raw[offset + 8 :])
    return [pointer for file, pointer in refs if not file and pointer]


def timeline_signals(objects: dict[int, bytes], wanted: set[str]) -> list[dict]:
    """Accept only linked, enabled class-114 records with bounded local references."""
    signals = []
    for timeline, raw in objects.items():
        if b"_Timeline" not in raw or len(raw) < 48:
            continue
        try:
            name = _string(raw, 28)[0]
            key = name.removesuffix("_Timeline")
            if key == name or key not in wanted:
                continue
            file, track = struct.unpack_from("<iq", raw, len(raw) - 16)
            if file or not track or track not in objects:
                continue
            markers = _track_items(objects[track], timeline)
        except (struct.error, ValueError):
            continue
        for marker in markers:
            payload = objects.get(marker)
            if not payload or _EVENT.encode() not in payload:
                continue
            try:
                kind, pos = _string(payload, 28)
                if kind != _EVENT or not payload[12]:
                    continue
                time = struct.unpack_from("<d", payload, pos)[0]
                event, end = _string(payload, pos + 8)
                if not event or not math.isfinite(time) or time < 0 or end + 12 != len(payload):
                    continue
            except (struct.error, ValueError):
                continue
            signals.append(
                {
                    "resource": key,
                    "event": event,
                    "seconds": time,
                    "timeline": timeline,
                    "track": track,
                    "marker": marker,
                }
            )
    return sorted(signals, key=lambda item: (item["resource"], item["seconds"], item["marker"]))


def _paths(names: set[str]) -> set[str]:
    # Candidate paths locate blocks only. Neither the version folder nor
    # any substring of an asset name counts as evidence of an event.
    return {
        f"CutScene_Runtime/Universal/{m[1]}.{m[2]}/{name}/{name}{suffix}"
        for name in names
        if (m := _TAG.fullmatch(name))
        for suffix in (".prefab", "_Timeline.playable")
    }


def scan_tracks(
    resources: Resources, names: set[str]
) -> tuple[dict[str, list[dict]], dict[str, list[dict]], dict]:
    import UnityPy

    from .voice_tracks import timeline_voices

    sources = {}
    signals = defaultdict(list)
    voices = defaultdict(list)
    if not names:
        return {}, {}, {"status": "empty"}
    by_block = resources.locate(_paths(names))
    playable = {
        Path(path).stem.removesuffix("_Timeline")
        for paths in by_block.values()
        for path in paths
        if path.endswith(".playable")
    }
    for block in sorted(by_block):
        # A dependency may appear inside many other prefabs with the same
        # CAB name but different packaging. Prefer the indexed playable;
        # inspect the prefab itself only for resources without a playable.
        wanted = {
            Path(path).stem.removesuffix("_Timeline")
            for path in by_block[block]
            if path.endswith(".playable") or Path(path).stem not in playable
        }
        if not wanted:
            continue
        key = f"Blocks/{block}.blk"
        for name, cab in resources.cabs(block):
            if b"_Timeline" not in cab or (_EVENT.encode() not in cab and b"WwiseAudioClip" not in cab):
                continue
            objects = {obj.path_id: obj.get_raw_data() for obj in UnityPy.load(cab).objects if obj.class_id == 114}
            markers = timeline_signals(objects, wanted)
            clips = timeline_voices(objects, wanted)
            if markers or clips:
                sources[name] = {"block": key, "sha256": hashlib.sha256(cab).hexdigest()}
            for marker in markers:
                signals[marker["resource"]].append({**marker, "cab": name})
            for clip in clips:
                voices[clip["resource"]].append({**clip, "cab": name})
    # Never choose one of two conflicting instances of a timeline.
    ambiguous = {
        k
        for k in signals.keys() | voices.keys()
        if len({(m["cab"], m["timeline"]) for m in signals.get(k, []) + voices.get(k, [])}) > 1
    }
    return (
        {k: v for k, v in signals.items() if k not in ambiguous},
        {k: v for k, v in voices.items() if k not in ambiguous},
        {
            "status": "partial",
            "requested": len(names),
            "catalog_matches": sum(map(len, by_block.values())),
            "manifest_sha256": resources.digest,
            "sources": sources,
            "missing_blocks": sorted({f"Blocks/{b}.blk" for b in by_block} & resources.missing),
            "ambiguous": sorted(ambiguous),
        },
    )
