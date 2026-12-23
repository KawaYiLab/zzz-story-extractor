"""Resolve an in-chat timeline request through its prefab and linked PlayableDirector."""

from __future__ import annotations

import hashlib
import re
import struct
from collections import defaultdict
from pathlib import PurePosixPath

from ..perform_graph import asset_hash
from .playback_resources import Resources, unity_scripts
from .timeline_events import _string
from .video_tracks import timeline_configs, timeline_data

_ROOT = "Assets/NapResources/"
_KEY = re.compile(r"[A-Za-z0-9_]+")
_CAB = re.compile(r"CAB-[a-f0-9]{32}")


def timeline_call(node, section: int, position: int) -> dict | None:
    key, stop, wait = node.get("TimelineKey"), node.get("IsStop"), node.get("WaitFinish")
    if (
        (node.type_name or "").split(",")[0].split(".")[-1] != "MainCityChatPlayTimelineNode"
        or node.get("nodeType") != 32
        or not isinstance(key, str)
        or not _KEY.fullmatch(key)
        or type(stop) is not bool
        or type(wait) is not bool
    ):
        return None
    return {"at": [section, position], "timeline_key": key, "op": "stop" if stop else "play", "wait": wait}


def _prefabs(resources, wanted):
    configs = defaultdict(list)
    failures = []
    for cab, obj, source, entries in timeline_configs(resources, failures):
        try:
            rows = timeline_data(entries, wanted)
        except (ValueError, struct.error):
            failures.append(cab)
            continue
        for key, value in rows.items():
            path = value.get("_resPath")
            binding = None
            if (
                path == f"{_ROOT}CutScene_Runtime/{key}/{key}.prefab"
                and value.get("IgnoreTimelineResOverride") is True
            ):
                binding = {
                    "path": path.removeprefix(_ROOT),
                    "config": {**source, "cab": cab, "object": obj},
                }
            configs[key].append(binding)
    # A broken shard could hide a second definition of the same key.
    if failures:
        return {}
    return {k: v[0] for k, v in configs.items() if len(v) == 1 and v[0]}


def _director(env, root: int, key: str) -> dict | None:
    objects = {obj.path_id: obj for obj in env.objects}
    if root not in objects or objects[root].class_id != 1:
        return None
    game_object = objects[root].read()
    if game_object.m_Name != key or not game_object.m_IsActive:
        return None
    directors = [
        objects[ref.path_id]
        for component in game_object.m_Component
        if not (ref := component.component).file_id
        and ref.path_id in objects
        and objects[ref.path_id].class_id == 320
    ]
    if len(directors) != 1:
        return None
    obj = directors[0]
    data = obj.read()
    owner, target = data.m_GameObject, data.m_PlayableAsset
    externals = obj.assets_file.externals
    if (
        not data.m_Enabled
        or owner.file_id
        or owner.path_id != root
        or not target.path_id
        or not 0 < target.file_id <= len(externals)
    ):
        return None
    path = externals[target.file_id - 1].path
    cab = PurePosixPath(path).name
    if not _CAB.fullmatch(cab) or path != f"archive:/{cab}/{cab}":
        return None
    return {"director": obj.path_id, "file": target.file_id, "external": cab, "playable": target.path_id}


def _asset(resources: Resources, paths: set[str], *, prefab: bool) -> dict:
    import UnityPy

    matches = defaultdict(list)
    for block, subset in sorted(resources.locate(paths).items()):
        table = {asset_hash(p): p for p in subset}
        if len(table) != len(subset):
            continue
        for cab, raw in resources.cabs(block):
            if not _CAB.fullmatch(cab) or not any(h.encode() in raw for h in table):
                continue
            try:
                env = UnityPy.load(raw)
                for hashed, ref in env.container.items():
                    if ref.file_id or hashed not in table:
                        continue
                    path = table[hashed]
                    key = PurePosixPath(path).parent.name
                    fields = {
                        "cab": cab,
                        "object": ref.path_id,
                        "block": block,
                        "sha256": hashlib.sha256(raw).hexdigest(),
                    }
                    if prefab:
                        if not (director := _director(env, ref.path_id, key)):
                            continue
                        fields.update(director)
                    else:
                        objects, classes = unity_scripts(raw)
                        if classes.get(ref.path_id) != "TimelineAsset":
                            continue
                        name = _string(objects[ref.path_id], 28)[0]
                        if name not in (key + "_Timeline", key + "_TimeLine"):
                            continue
                        fields["name"] = name
                    matches[path].append(fields)
            except (ValueError, KeyError, TypeError, IndexError, AttributeError, struct.error):
                continue
    return {path: found[0] for path, found in matches.items() if len(found) == 1}


def _playable(path: str) -> str:
    # The path locates a candidate. The external file and object must match as well.
    return path.removesuffix(".prefab") + "_TimeLine.playable"


def _linked(prefab, timeline) -> bool:
    return prefab["external"] == timeline["cab"] and prefab["playable"] == timeline["object"]


def resolve_timelines(resources, wanted: set[str]) -> dict:
    if not wanted:
        return {}
    configs = _prefabs(resources, wanted)
    prefabs = _asset(resources, {record["path"] for record in configs.values()}, prefab=True)
    timelines = _asset(resources, {_playable(path) for path in prefabs}, prefab=False)
    result = {}
    for key, record in configs.items():
        path = record["path"]
        prefab, timeline = prefabs.get(path), timelines.get(_playable(path))
        if prefab and timeline and _linked(prefab, timeline):
            result[key] = {**record, "prefab": prefab, "timeline": timeline}
    return result


def check_binding(key, binding):
    prefab, timeline = binding["prefab"], binding["timeline"]
    if not (
        binding["path"] == f"CutScene_Runtime/{key}/{key}.prefab"
        and timeline["name"] in (key + "_Timeline", key + "_TimeLine")
        and _linked(prefab, timeline)
        and type(prefab["director"]) is int
        and prefab["director"]
        and type(prefab["file"]) is int
        and prefab["file"] > 0
        and all(
            _CAB.fullmatch(v["cab"])
            and type(v["object"]) is int
            and v["object"]
            and type(v["block"]) is int
            and v["block"] > 0
            and re.fullmatch("[a-f0-9]{64}", v["sha256"])
            for v in (binding["config"], prefab, timeline)
        )
    ):
        raise ValueError("invalid_chat_timeline_asset")
