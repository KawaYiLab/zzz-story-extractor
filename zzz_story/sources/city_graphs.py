"""Look up the JSON MainCityNodeGraph instances and their explicitly named templates."""

from __future__ import annotations

import json
import re
import struct
from collections import defaultdict
from pathlib import Path

from .gameplay import Asset, _text_asset
from .playback_resources import Resources
from .playback_tables import CityFile

_TREE = re.compile(r"Assets/NapResources/Data/MainCityNodeGraph/[A-Za-z0-9_]+\.json")
_EXTENSIONS = re.compile(r'"(?:[^"\\]|\\.)*"|//[^\r\n]*|,(?=\s*[\]}])')


def _unique(pairs: list) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate graph key")
        result[key] = value
    return result


def _document(raw: bytes) -> dict:
    text = raw.decode("utf-8-sig")
    try:
        return json.loads(text, object_pairs_hook=_unique)
    except json.JSONDecodeError:
        # Some shipped instances contain line comments and trailing commas.
        # Protect quoted strings (including escapes) in both passes.
        text = _EXTENSIONS.sub(lambda m: "" if m[0].startswith("//") else m[0], text)
        text = _EXTENSIONS.sub(lambda m: "" if m[0] == "," else m[0], text)
        return json.loads(text, object_pairs_hook=_unique)


def read_city_graphs(resources: Resources, configs: dict[int, CityFile]) -> tuple[dict, dict]:
    import UnityPy

    assets = defaultdict(list)
    selected = {}
    sources = {}
    issues = {}
    scanned = set()
    wanted = {c.path for c in configs.values()}
    # Some instances carry only parameters, with the actual nodes in a
    # different TextAsset. Neither the path stem nor a CAB neighbour is proof.
    for _ in range(2):
        paths = {path.removeprefix("Assets/NapResources/") for path in wanted if _TREE.fullmatch(path)}
        template_paths = set()
        for block, matched in sorted(resources.locate(paths).items()):
            if block not in scanned:
                scanned.add(block)
                for cab, raw in resources.cabs(block):
                    if b'"params"' not in raw and b'"nodes"' not in raw:
                        continue
                    for obj in UnityPy.load(raw).objects:
                        if obj.class_id != 49:
                            continue
                        try:
                            name, content = _text_asset(obj.get_raw_data())
                        except (ValueError, struct.error):
                            continue
                        if b'"params"' in content or b'"nodes"' in content:
                            assets[block, name].append(Asset(content, f"Blocks/{block}.blk", cab))
            for path in sorted(matched):
                key = "Assets/NapResources/" + path
                candidates = assets[block, Path(path).stem]
                if len(candidates) != 1:
                    issues[key] = "missing_or_duplicate"
                    continue
                asset = candidates[0]
                try:
                    graph = _document(asset.data)
                except (ValueError, RecursionError):
                    issues[key] = "invalid_json"
                    continue
                if not isinstance(graph, dict) or not isinstance(graph.get("params", {}), dict):
                    issues[key] = "invalid_graph"
                    continue
                selected[key] = graph
                sources[key] = asset.reference()
                if isinstance(graph.get("template"), str):
                    template_paths.add(graph["template"])
        for path in sorted(wanted - selected.keys() - issues.keys()):
            issues[path] = "unavailable"
        wanted = template_paths - selected.keys()
    return selected, {"sources": sources, "skipped": issues}
