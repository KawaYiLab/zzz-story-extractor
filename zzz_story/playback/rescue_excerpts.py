"""Bind the unplaced TGS city excerpts without adding them to either quest chain."""

from __future__ import annotations

from collections import Counter

from ..sources.dialogue_nodes import scan_dialogues
from ..sources.rescue_chat import rescue_speaker
from ..sources.rescue_excerpts import (
    ALL_KEYS,
    BLOCKS,
    EXISTING,
    EXISTING_TEXT,
    KEYS,
    NAMES,
    NEW,
    NEW_KEYS,
    NEW_TEXT,
    SCANS,
    asset_path,
    excerpt_key,
    registered,
)
from .city_route import require
from .dialogue import script_reading, validate_dialogue
from .recovery import _digest, extend_media, recover, shared_rows
from .targets import LineIndex


def _check_scene(item, rows):
    token = item["id"]
    path = asset_path(token)
    require(registered(item) and item["dialogue"].keys() == {path} and not item.get("scenes")
            and not {"rescue_context", "special_tape", "catalog_chapter", "relocated", "line_routes"}.intersection(item),
            "搜救片段被错误关联到任务、回放或单一视角")
    validate_dialogue(item, rows)
    script = dict(item["dialogue"][path])
    # Staging is local to the unplaced script. It cannot contribute to the
    # general city-object matcher or cause a second visit to the same device.
    for field, value in script.pop("excerpt_staging", {}).items():
        require(field in ("city_marks", "city_actor") and field not in script, "搜救片段的站位标记不符")
        script[field] = value
    occurrences = {}
    for side in ("M", "F"):
        ordered = script_reading(item, rows, side)
        require(tuple(r["source_key"] for r in ordered) == KEYS[token], "搜救片段的对白顺序与原脚本不符")
    for line in item["lines"]:
        row = rows[line]
        key, link = row["source_key"], row["perform"]
        require(row["line_id"] == "EX_" + key and row["family"] == "Chat" and not row.get("selected_variant")
                and link["sides"] == ["F", "M"] and not row.get("has_voice"), "搜救片段的原文或视角不符")
        if token in NEW:
            owners = [t for t, keys in NEW.items() if key in keys]
            require([row["recovered_from"], *row.get("recovered_also", [])] == owners and excerpt_key(item, key, link)
                    and item["recovered"][line] == _digest(row), "共用的搜救对白来源或原文不符")
        else:
            require(link["assets"] == [path] and "recovered_from" not in row and len(link["occurrences"]) == 1,
                    "搜救片段应引用原有行")
        local = [o for o in link["occurrences"] if o["asset"] == path]
        require(len(local) == 1 and link["is_option"] is local[0]["is_option"], "搜救片段的节点类型不符")
        occ, = local
        occurrences[key] = [{k: v for k, v in occ.items() if k != "asset"}]
        actor = NAMES.get(occ["avatar"])
        if token == "perform:3019004" and not occ["is_option"]:
            actor = rescue_speaker(script, key, link)
            require(actor == "汀曼大师" and row["speaker_source"] == "scene_alias"
                    and row["speaker_status"] == "inferred", "汀曼大师的出场、槽位或署名不符")
        kind = "option" if occ["is_option"] else "dialogue" if actor else "unknown"
        require(row.get("speaker") == actor and row["line_type"] == kind,
                "搜救片段混用了发言人、未署名原文或选项")
    require(_digest(dict(script, occurrences=occurrences)) == SCANS[token], "搜救片段的节点、跳转或出场有变化")


def _check(items, report, selected):
    require(items.keys() == SCANS.keys() and report["media"] == list(SCANS) and report["trigger_verified"] is False
            and report["blocks"] == {str(k): v for k, v in BLOCKS.items()}, "搜救片段的登记清单不符")
    rows = {r["line_id"]: r for r in selected}
    require(len(selected) == len(rows) == len(ALL_KEYS) and {r["source_key"] for r in selected} == ALL_KEYS,
            "搜救片段原文缺失或重复")
    for keys, expected in ((NEW_KEYS, NEW_TEXT), (ALL_KEYS - NEW_KEYS, EXISTING_TEXT)):
        require(_digest({k: rows["EX_" + k]["text"] for k in keys}) == expected, "搜救片段的原文变化")
    for token, item in items.items():
        require(item["id"] == token, "搜救片段的演出编号变化")
        _check_scene(item, rows)


def check_excerpts(index, extra):
    items = {k: m for k, m in index.media.items() if "rescue_excerpt" in m}
    report = index.diagnostics.get("rescue_excerpts")
    selected = [r for r in extra if r["source_key"] in ALL_KEYS]
    if not items and report is None and not any(r["source_key"] in NEW_KEYS for r in selected):
        return set()
    require(report, "缺少搜救片段的来源")
    _check(items, report, selected)
    return set(items)


def connect_excerpts(index, resources, tables, text, speakers, extra, *, other=()):
    """Accept both alternative HDD exchanges together, retaining their two shared lines once."""
    if speakers is None or not index.legacy or SCANS.keys() & index.media.keys():
        return
    if any(str(resources.entries.get(f"Blocks/{k}.blk", {}).get("md5")) != h for k, h in BLOCKS.items()):
        return
    selected = [r for r in extra if r["source_key"] in ALL_KEYS]
    if any(r["source_key"] in NEW_KEYS for r in selected) or any(
        r["source_key"] in ALL_KEYS for source in other for r in source
    ):
        return
    owners = Counter(p for row in tables.perform.values() for p in {row.wise, row.belle} if p)
    lines = LineIndex.build([], [], selected)
    items = {t: dict(lines.resolve(t, tables, text), registry_only=True, rescue_excerpt=True) for t in SCANS}
    if any(not registered(m) or owners[asset_path(t)] != 1 for t, m in items.items()):
        return
    paths = {asset_path(t) for t in items}
    scans, _ = scan_dialogues(resources, paths, text=text, retain_occurrences=paths)
    if any(_digest(scans.get(asset_path(t))) != fingerprint for t, fingerprint in SCANS.items()):
        return
    proposals = []
    for token, item in items.items():
        path = asset_path(token)
        script = {k: v for k, v in scans[path].items() if k != "occurrences"}
        fields = {k: script.pop(k) for k in ("city_actor", "city_marks") if k in script}
        if fields:
            script["excerpt_staging"] = fields
        item["dialogue"] = {path: script}
        if token in EXISTING:
            continue
        new = recover(item, item["dialogue"], set(), speakers, text, len(extra))
        if not new:
            return
        proposals.append((item, new))
    report = dict(media=list(SCANS), blocks={str(k): v for k, v in BLOCKS.items()}, trigger_verified=False)
    try:
        added = shared_rows(proposals, len(extra))
        for item, new in proposals:
            ids = {r["line_id"] for r in new}
            item.update(extend_media(item, [r for r in added if r["line_id"] in ids]))
        _check(items, report, [*selected, *added])
    except (ValueError, TypeError, KeyError, IndexError):
        return
    index.media.update(items)
    index.diagnostics["rescue_excerpts"] = report
    index.diagnostics["dialogue"]["recovered"].extend(r["line_id"] for r in added)
    extra.extend(added)
