"""Apply verified movie cues to a reading without changing source order or line IDs."""

from __future__ import annotations

import math
from collections import defaultdict
from pathlib import Path

from ..sources.playback_resources import Resources
from ..sources.video_tracks import scan_movies
from ..story.model import SceneKey
from ..story.supplements import _assign_supplement_ids
from ..story.video import video_subtitles
from ..textmap import TextMap
from .evidence import Evidence
from .movie_cast import cast_table, movie_speakers
from .targets import unreferenced_lines


def _stem(asset: str) -> str:
    return Path(asset).stem if asset.startswith(("Procedure/", "CreateRole/")) else ""


def movie_sources(story: list[dict], supplement: list[dict]) -> dict[str, list[dict]]:
    groups = defaultdict(list)
    for row in story:
        if row["family"] == "Timeline":
            groups[row["source_key"]].append(row)
    for row in supplement:
        if row["family"] == "CS":
            groups[row["source_key"]].append(row)
    return groups


def project_movie(item: dict, movie: dict, sources: dict, files: dict) -> None:
    """Reconstruct each route independently, keeping an ordered union for mixed views."""
    paths = {}
    for side in ("M", "F"):
        name = _stem(item["assets"][side])
        ref = movie["configs"].get(name)
        if not ref:
            raise ValueError(f"动画没有对应的时间轴配置 {name}")
        paths[side] = ref["paths"][side]
        if ref["cab"] not in files or not ref["object"]:
            raise ValueError(f"动画时间轴配置来源缺失 {name}")
    if set(paths.values()) != movie["tracks"].keys():
        raise ValueError("动画时间轴与播放配置不符")
    records = {}
    times = {}
    routes = {}
    for side, path in paths.items():
        track = movie["tracks"][path]
        if files[track["cab"]]["name"] != Path(path).stem:
            raise ValueError(f"动画轨道与资源名称不符 {path}")
        sequence = []
        last = -1.0
        visited = set()
        for cue in track["cues"]:
            second = cue["seconds"]
            position = cue["track"], cue["position"]
            if (
                not math.isfinite(second)
                or second < 0
                or second < last
                or not math.isfinite(cue["duration"])
                or cue["duration"] <= 0
                or cue["channel"] not in {"CH", "CN"}
                or cue["timeline"] != track["timeline"]
                or not cue["clip"]
                or position in visited
            ):
                raise ValueError(f"字幕片段与动画时间轴不符 {path}")
            visited.add(position)
            last = second
            for row in sources.get(cue["source_key"], ()):
                key = row["line_id"]
                sequence.append(key)
                records[key] = row
                times[key] = min(times.get(key, second), second)
        routes[side] = sequence
    if not records or not set(item["lines"]).issubset(records):
        return
    item["movie"] = movie
    item["binding"] = "movie_timeline"
    item["status"] = "linked"
    item["lines"] = sorted(records, key=times.get)
    item["movie_lines"] = routes
    item["scenes"] = [
        s._asdict()
        for s in dict.fromkeys(SceneKey.from_record(r) for r in records.values() if r["family"] == "Timeline")
    ]


def connect_movies(
    index: Evidence,
    resources: Resources,
    text: TextMap,
    story: list[dict],
    supplement: list[dict],
    *,
    avatars=None,
) -> None:
    videos = {token: item for token, item in index.media.items() if item["kind"] == "Video"}
    requested = {_stem(a) for item in videos.values() for a in item["assets"].values()} - {""}
    configs, tracks, report = scan_movies(resources, requested)
    bound = {}
    additions = defaultdict(set)
    for token, item in videos.items():
        names = {side: _stem(asset) for side, asset in item["assets"].items()}
        if not all(name in configs for name in names.values()):
            continue
        paths = {configs[name]["paths"][side] for side, name in names.items()}
        if not paths.issubset(tracks):
            continue
        bound[token] = {
            "configs": {k: configs[k] for k in sorted(set(names.values()))},
            "tracks": {k: tracks[k] for k in sorted(paths)},
        }
        for path in paths:
            for cue in tracks[path]["cues"]:
                if cue["source_key"].startswith("Csr_"):
                    additions[cue["source_key"]].add(token.split(":")[1])
    for row in supplement:
        additions.pop(row["source_key"], None)
    added = video_subtitles([], text, clips=additions)
    if added:
        supplement.extend(added)
        _assign_supplement_ids(supplement)
    sources = movie_sources(story, supplement)
    cast = cast_table(avatars, text, tracks) if avatars is not None else {}
    report["cast"] = cast
    for token, proof in bound.items():
        item = index.media[token]
        project_movie(item, proof, sources, report["sources"])
        if "movie" in item and (labels := movie_speakers(item, cast)):
            item["movie_speakers"] = labels
    # A TL_* key can belong to a Procedure video in the updated script.
    # Only retain aliases that still explain otherwise unreferenced lines.
    missing = unreferenced_lines(story, index.media)
    for token, item in list(index.media.items()):
        # The movie pass only reassigns main-story subtitles. Old catalog
        # entries deliberately reference extra.jsonl and cannot be superseded
        # by a new main-story subtitle binding.
        if item.get("registry_only") and not item.get("catalog_chapter") and missing.isdisjoint(item["lines"]):
            del index.media[token]
    report["new_subtitles"] = len(added)
    report["missing_source_keys"] = sorted(
        {
            cue["source_key"]
            for track in tracks.values()
            for cue in track["cues"]
            if cue["source_key"] not in sources
        }
    )
    index.diagnostics["movies"] = report


def timing(item: dict, side: str | None) -> dict[str, list[tuple[str, float]]]:
    """Keep route-specific times. A common movie may point to two different timelines."""
    result = defaultdict(list)
    movie = item.get("movie")
    if not movie:
        return {}
    for route in (side,) if side else ("M", "F"):
        name = _stem(item["assets"][route])
        path = movie["configs"][name]["paths"][route]
        for cue in movie["tracks"][path]["cues"]:
            result[cue["source_key"]].append((route, cue["seconds"]))
    return result
