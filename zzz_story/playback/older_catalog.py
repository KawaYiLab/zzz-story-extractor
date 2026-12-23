"""Strict ownership for early dialogue stored entirely in the extra corpus.

Both actual Perform paths, every legacy scene, and the family must agree.
The catalog describes the resource, not a quest call, tape, or play order.
"""

from __future__ import annotations

import re

_FOLDERS = {
    "00": {"0", "00", "000"},
    "01": {"1", "01"},
    "02": {"2", "02"},
    "025": {"025"},
    "03": {"03"},
    "040": {"040"},
    "050": {"050"},
    "060": {"060"},
    "070": {"070"},
}
_FAMILIES = {"Chat": {"Chat"}, "GalGame": {"Galgame"}, "Bubble": {"Bubble", "MainBubble"}}
_PATH = re.compile(
    r"Data/ScriptConfig/Perform/Data/(Chat|GalGame|Bubble)/Chapter(\d+)/"
    r"(MainChat|Chat|GalGame|MainBubble|Bubble)_Chapter(\d+)_(?:(?:SRL\d+|Inlevel)_)?\d+(?:_\d+)?F?\.asset"
)
_SCENE = re.compile(r"legacy\.(Chat|Galgame|MainBubble|Bubble)Chapter(\d+)")


def catalog_chapter(item: dict) -> str | None:
    kind = item.get("kind")
    assets = item.get("assets", {})
    if (
        kind not in _FAMILIES
        or item.get("binding") != "perform_asset"
        or item.get("scenes")
        or not item.get("legacy_scenes")
        or not item.get("lines")
        or item["lines"] != item.get("legacy_lines")
        or assets.keys() != {"F", "M"}
    ):
        return None
    folders = set()
    for path in assets.values():
        if not isinstance(path, str) or not (match := _PATH.fullmatch(path)):
            return None
        if (
            match[1] != kind
            or match[3].removeprefix("Main") != kind
            or (match[2] != match[4] and (kind, match[2], match[4]) != ("Bubble", "00", "000"))
        ):
            return None
        folders.add(match[2])
    if len(folders) != 1 or (folder := folders.pop()) not in _FOLDERS:
        return None
    scenes = item["legacy_scenes"]
    # The append-only recovery chapter may accompany a previously bound
    # GalGame. It can never identify a chapter on its own.
    if kind == "GalGame" and scenes[-1] == {
        "chapter": "legacy.Perform",
        "family": kind,
        "scene": item["id"].removeprefix("perform:"),
    }:
        scenes = scenes[:-1]
    if not scenes:
        return None
    for scene in scenes:
        source = _SCENE.fullmatch(scene["chapter"])
        if (
            not source
            or source[1] not in _FAMILIES[kind]
            or scene["family"] != kind
            or source[2] not in _FOLDERS[folder]
        ):
            return None
    return "Chapter" + folder


def _spoken_address(item, row, side):
    path = item["assets"][side]
    link = row.get("perform") or {}
    hits = link.get("occurrences", ())
    if (
        row.get("selected_variant") != side
        or link.get("assets") != [path]
        or link.get("sides") != [side]
        or len(hits) != 1
        or hits[0].get("asset") != path
        or hits[0].get("node_type") != "GalPlayStoryNode"
        or hits[0].get("text_field") != "dialogueKey"
        or hits[0].get("is_option") is not False
        or hits[0].get("is_narration") is not False
    ):
        raise ValueError("invalid_catalog_variant")
    return hits[0]["section"], hits[0]["node"]


def check_catalog_variants(item, rows):
    """A missing _F row needs its own node and an existing counterpart in the same slot."""
    if not item.get("catalog_chapter"):
        return
    additions = {k for k in item["lines"] if rows[k].get("chapter") == "legacy.Perform"}
    if additions != set(item.get("recovered", {})):
        raise ValueError("invalid_catalog_variant")
    for line in additions:
        row = rows[line]
        key = row["source_key"]
        original = [rows[k] for k in item["lines"] if rows[k]["source_key"] == key.removesuffix("_F")]
        if (
            item["kind"] != "GalGame"
            or len(set(item["assets"].values())) != 2
            or row.get("recovered_from") != item["id"]
            or not key.endswith("_F")
            or len(original) != 1
            or original[0]["line_id"] in additions
            or _spoken_address(item, row, "F") != _spoken_address(item, original[0], "M")
            or "relocated" in item
        ):
            raise ValueError("invalid_catalog_variant")


def source_chapters(item: dict) -> set[str]:
    if chapter := item.get("catalog_chapter"):
        return {chapter}
    return {s["chapter"] for s in item.get("scenes", ())}


def city_chapter(item: dict) -> str:
    """Use only after verifying that the chapter (including aliases) is unique."""
    return item.get("catalog_chapter") or item["scenes"][0]["chapter"]


def _speakers(item, rows, names):
    if item.get("kind") != "Chat" or not item.get("catalog_chapter") or len(set(item["assets"].values())) != 2:
        return {}
    result = {}
    for line in item["lines"]:
        row = rows[line]
        if row.get("speaker") or row.get("speaker_gap_reason") != "conflicting_display_names":
            continue
        roles = {}
        for side, path in item["assets"].items():
            occurrences = [v for v in row["perform"]["occurrences"] if v["asset"] == path]
            if len(occurrences) != 1:
                break
            hit = occurrences[0]
            key = hit.get("avatar")
            if (
                not key
                or hit.get("node_type") != "MainCityChatPlayStoryNode"
                or hit.get("is_option") is not False
                or hit.get("hide_name") is not False
                or hit.get("is_narration") is not False
                or not (name := names.get(key))
                or not isinstance(name, str)
                or not name.strip()
            ):
                break
            roles[side] = {"key": key, "name": name, "at": [hit["section"], hit["node"]]}
        if len(roles) == 2 and roles["F"]["name"] != roles["M"]["name"]:
            result[line] = roles
    return result


def attach_speakers(item, rows, text):
    """Attribute a shared line only on its own path. Never overwrite the source row."""
    if text and (mapping := _speakers(item, rows, text)):
        item["catalog_speakers"] = mapping


def check_speakers(item, rows):
    if "catalog_speakers" not in item:
        return
    expected = item["catalog_speakers"]
    names = {}
    for pair in expected.values():
        for info in pair.values():
            if names.setdefault(info["key"], info["name"]) != info["name"]:
                raise ValueError("同一旧版对话的显示名冲突")
    if not expected or "dialogue" not in item or _speakers(item, rows, names) != expected:
        raise ValueError("旧版对话显示名与原始资源位置不符")


def catalog_audit(index):
    """Separate registrations from newly readable text and task affiliations."""
    items = {token: item for token, item in index.media.items() if item.get("catalog_chapter")}
    existing = {k for token, item in index.media.items() if token not in items for k in item["lines"]}
    lines = {k for item in items.values() for k in item["lines"]}
    readable = {k for item in items.values() if item.get("dialogue") or item.get("bubble") for k in item["lines"]}
    tasks = {
        key: [r["media"] for r in step.get("city_clues", ()) if r["media"] in items]
        for key, step in index.steps.items()
    }
    return {
        "registered": len(items),
        "dialogues": sum("dialogue" in item for item in items.values()),
        "timed_bubbles": sum("bubble" in item for item in items.values()),
        "lines": len(lines),
        "otherwise_unbound_lines": len(lines - existing),
        "readable_lines": len(readable),
        "readable_otherwise_unbound": len(readable - existing),
        "route_specific_speakers": len({k for item in items.values() for k in item.get("catalog_speakers", {})}),
        "context_only": {k: v for k, v in tasks.items() if v},
        "without_both_routes": {
            t: item.get("dialogue_gap", "missing_timing")
            for t, item in items.items()
            if not item.get("dialogue") and not item.get("bubble")
        },
    }
