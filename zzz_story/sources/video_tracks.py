"""Join Procedure movies to the Chinese clips on their configured audio timelines."""

from __future__ import annotations

import hashlib
import math
import re
import struct
from collections import defaultdict
from pathlib import Path

from ..odin import Node, OdinError, perform_entries
from .playback_resources import Resources, unity_scripts
from .timeline_events import _string
from .voice_tracks import _references

_CONFIG = "Data/ScriptConfig/Timeline/"
_AUDIO = "Assets/NapResources/CameraAnim/Audio/"
_TYPES = {
    "SubtitleTrack": ("SubtitleClip", 8),
    "WwiseAudioTrack": ("WwiseAudioClip", 28),
    "EDDialogTrack": ("EDDialogClip", 4),
}
_TEXT = re.compile(r"(?:CS_[\w.]+|(?:TL|Csr)_C\d+_\w+_\d+|C\d{3}_EP\d+[BG]?_\d+(?:_Lyric)?)")


def config_paths() -> set[str]:
    # These are the 3.4 config shards. Resolve each through the active
    # catalog, even when the same name also exists in an older base block.
    paths = {_CONFIG + "TimelineData.asset"}
    for major, start, end in ((1, 4, 7), (2, 0, 8), (3, 0, 4)):
        for minor in range(start, end + 1):
            paths.add(f"{_CONFIG}TimelineData/TimelineData_{major}.{minor}.asset")
    return paths


def timeline_data(entries: list, wanted: set[str]) -> dict[str, Node]:
    """Read dictionary keys and struct fields. Neighbouring strings are not a mapping."""
    roots = [e.value for e in entries if e.name == "timelineDatas"]
    if len(roots) != 1 or not isinstance(roots[0], Node):
        raise OdinError("missing TimelineData dictionary")
    arrays = [e.value for e in roots[0].entries if not e.name and isinstance(e.value, list)]
    if len(arrays) != 1:
        raise OdinError("ambiguous TimelineData dictionary")
    records = {}
    for pair in arrays[0]:
        if not isinstance(pair, Node):
            continue
        key, value = pair.get("$k"), pair.get("$v")
        if key not in wanted or not isinstance(value, Node) or value.type_name != "MoleMole.TimelineData, Logic":
            continue
        if key in records:
            raise OdinError(f"duplicate TimelineData entry {key}")
        records[key] = value
    return records


def movie_paths(entries: list, wanted: set[str]) -> dict[str, dict[str, str]]:
    paths = {}
    for key, value in timeline_data(entries, wanted).items():
        base = value.get("timelineResPath")
        female = value.get("timelineResPathFemale") or base
        if all(isinstance(v, str) and v.startswith(_AUDIO) and v.endswith(".playable") for v in (base, female)):
            paths[key] = {
                "M": base.removeprefix("Assets/NapResources/"),
                "F": female.removeprefix("Assets/NapResources/"),
            }
    return paths


def _subtitle(raw: bytes, kind: str) -> tuple[str, str] | None:
    name, offset = _string(raw, 28)
    if not re.fullmatch(re.escape(kind) + r"(?:\(Clone\))*", name):
        return None
    voice = ""
    if kind == "WwiseAudioClip":
        voice, pos = _string(raw, offset)
        # The first field is the editor label. It can stay unchanged after
        # the actual text key is replaced, or remain set on a silent line.
        _, pos = _string(raw, pos + 4)
        key, end = _string(raw, pos)
        tail = 64
    elif kind == "EDDialogClip":
        key, end = _string(raw, offset + 16)
        tail = 4
    elif kind == "SubtitleClip":
        key, end = _string(raw, offset)
        tail = 8
    else:
        return None
    if _TEXT.fullmatch(key) and len(raw) == end + tail:
        return key, voice
    return None


def _clips(objects: dict, classes: dict, track: int, cursor: int) -> list[dict]:
    """3.4 TimelineClip records have variable curves and display names."""
    raw = objects[track]
    clip_type, tail = _TYPES[classes[track]]
    _, cursor = _string(raw, cursor)
    count = struct.unpack_from("<I", raw, cursor)[0]
    cursor += 4
    result = []
    for position in range(count):
        version, seconds = struct.unpack_from("<id", raw, cursor)
        file, clip, duration = struct.unpack_from("<iqd", raw, cursor + 20)
        if (
            version != 1
            or struct.unpack_from("<iq", raw, cursor + 48) != (0, track)
            or not math.isfinite(seconds)
            or seconds < 0
            or not math.isfinite(duration)
            or duration <= 0
        ):
            return []
        cursor += 92
        for _ in range(2):
            size = struct.unpack_from("<I", raw, cursor)[0]
            cursor += 16 + size * 28
            if cursor > len(raw):
                return []
        _, cursor = _string(raw, cursor + 52)
        if file or classes.get(clip) != clip_type or clip not in objects:
            continue
        if text := _subtitle(objects[clip], clip_type):
            key, voice = text
            result.append(
                {
                    "track": track,
                    "clip": clip,
                    "position": position,
                    "seconds": seconds,
                    "duration": duration,
                    "source_key": key,
                    "kind": clip_type,
                    **({"voice": voice} if voice else {}),
                }
            )
    return result if len(raw) - cursor == tail else []


def movie_clips(objects: dict[int, bytes], classes: dict[int, str], timeline: int) -> list[dict]:
    """Require local, bidirectional ownership from TimelineAsset through the Chinese group."""
    if classes.get(timeline) != "TimelineAsset":
        return []
    _, origin = _string(objects[timeline], 28)
    roots, _ = _references(objects[timeline], origin + 4)
    pending = [(root, timeline, None) for root in roots]
    seen = {timeline}
    result = []
    while pending:
        key, parent, channel = pending.pop()
        if key in seen or key not in objects:
            continue
        raw = objects[key]
        name, offset = _string(raw, 28)
        if struct.unpack_from("<iq", raw, offset + 40) != (0, parent):
            continue
        seen.add(key)
        children, cursor = _references(raw, offset + 52)
        if classes.get(key) == "GroupTrack":
            if name in {"EN", "JP", "KR"}:
                continue
            if name in {"CH", "CN"}:
                channel = name
            pending.extend((child, key, channel) for child in children)
        elif channel and classes.get(key) in _TYPES:
            for entry in _clips(objects, classes, key, cursor):
                result.append({**entry, "channel": channel, "timeline": timeline})
    return sorted(result, key=lambda r: (r["seconds"], r["track"], r["position"]))


def timeline_configs(resources: Resources, failures: list):
    for block, paths in sorted(resources.locate(config_paths()).items()):
        wanted = {Path(p).stem for p in paths}
        for cab, blob in resources.cabs(block):
            if b"ConfigTimelineData" not in blob:
                continue
            objects, classes = unity_scripts(blob)
            for key, raw in objects.items():
                if classes[key] != "ConfigTimelineData":
                    continue
                try:
                    name, entries = perform_entries(raw)
                    if name not in wanted:
                        continue
                except (ValueError, struct.error):
                    failures.append(cab)
                    continue
                yield cab, key, {"block": block, "name": name, "sha256": hashlib.sha256(blob).hexdigest()}, entries


def scan_movies(resources: Resources, names: set[str]) -> tuple[dict, dict, dict]:
    configs = defaultdict(list)
    clips = defaultdict(list)
    sources = {}
    failures = []
    for cab, key, source, entries in timeline_configs(resources, failures):
        try:
            rows = movie_paths(entries, names)
        except (ValueError, struct.error):
            failures.append(cab)
            continue
        sources[cab] = source
        for movie, bindings in rows.items():
            configs[movie].append({"cab": cab, "object": key, "paths": bindings})
    selected = {k: v[0] for k, v in configs.items() if len(v) == 1}
    targets = {p for conf in selected.values() for p in conf["paths"].values()}
    for block, paths in sorted(resources.locate(targets).items()):
        for cab, blob in resources.cabs(block):
            if b"TimelineAsset" not in blob:
                continue
            objects, classes = unity_scripts(blob)
            for key, raw in objects.items():
                if classes[key] != "TimelineAsset":
                    continue
                try:
                    name, _ = _string(raw, 28)
                    path = f"CameraAnim/Audio/{name}.playable"
                    if path not in paths:
                        continue
                    cues = movie_clips(objects, classes, key)
                except (ValueError, struct.error):
                    failures.append(cab)
                    continue
                sources[cab] = {"block": block, "name": name, "sha256": hashlib.sha256(blob).hexdigest()}
                clips[path].append({"cab": cab, "timeline": key, "cues": cues})
    found = {k: v[0] for k, v in clips.items() if len(v) == 1}
    return (
        selected,
        found,
        {
            "manifest_sha256": resources.digest,
            "requested": len(names),
            "configured": len(selected),
            "resolved_timelines": len(found),
            "missing_movies": sorted(names - selected.keys()),
            "missing_timelines": sorted(targets - found.keys()),
            "invalid_cabs": failures,
            "sources": sources,
        },
    )
