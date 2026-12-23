"""Restore self-contained rescue dialogue without adding a caller or a replay slot."""

from __future__ import annotations

from collections import Counter

from ..sources.dialogue_nodes import scan_dialogues
from ..sources.rescue_gal import (
    BLOCK,
    BLOCK_HASH,
    GAP,
    MISSING,
    PREFIX,
    READABLE,
    SCANS,
    TEXT_SHA256,
    asset_path,
    registration,
    rescue_gal_line,
)
from .city_route import require
from .dialogue import validate_dialogue
from .recovery import _digest, _slots, extend_media, recover
from .targets import LineIndex

_ACTORS = {1011: "安比", 1031: "妮可", 1081: "比利", 2011: "哲"}


def _check_scene(token, item, rows):
    path = asset_path(token)
    require(
        item["id"] == token and registration(item) and item["dialogue"].keys() == {path}
        and not {"relocated", "line_routes", "catalog_chapter", "rescue_context", "special_tape"}.intersection(item),
        "搜救演出登记、视角或用途不符",
    )
    validate_dialogue(item, rows)
    keys = list(_slots(item["dialogue"]))
    require(item["lines"] == ["EX_" + key for key in keys] and set(item["lines"]) == item["recovered"].keys(),
            "搜救演出补录顺序与原指令不符")
    occurrences = {}
    for line, key in zip(item["lines"], keys, strict=True):
        row = rows[line]
        link = row["perform"]
        require(
            row["source_key"] == key and row["recovered_from"] == token and rescue_gal_line(item, key)
            and row["family"] == "GalGame" and not row.get("selected_variant") and not row.get("recovered_also")
            and link["assets"] == [path] and link["sides"] == ["F", "M"] and len(link["occurrences"]) == 1
            and not any(link.get(k) for k in ("copy_of", "paired_key", "explicit_gender", "avatars")),
            "搜救对白并非同一段双视角原文",
        )
        occ, = link["occurrences"]
        occurrences[key] = [{k: v for k, v in occ.items() if k != "asset"}]
        actor = _ACTORS.get(occ["actor_id"])
        kind = "option" if occ["is_option"] else "narration" if occ["is_narration"] else "dialogue"
        require(
            occ["asset"] == path and link["voice_keys"] == occ["voice_keys"]
            and bool(row.get("has_voice")) == bool(actor) == (kind == "dialogue")
            and link["is_option"] is occ["is_option"] and link["is_narration"] is occ["is_narration"]
            and row.get("speaker") == actor and row["line_type"] == kind,
            "搜救演出的配音、说话人或选项不符",
        )
    script = item["dialogue"][path]
    require(_digest(dict(script, occurrences=occurrences)) == SCANS[token][2], "搜救演出的原始节点或跳转变化")


def _check(registered, report, additions):
    require(
        registered.keys() == set(READABLE) and report["media"] == list(READABLE)
        and report["block_xxh64"] == BLOCK_HASH and report["trigger_verified"] is False
        and report["missing"] == dict(media=GAP, asset=asset_path(GAP), key=MISSING)
        and _digest(report["missing_script"]) == SCANS[GAP][2],
        "搜救演出或缺文清单不符",
    )
    rows = {row["line_id"]: row for row in additions}
    require(
        [r["line_id"] for r in additions] == [line for t in READABLE for line in registered[t]["lines"]]
        and len(rows) == len(additions) == 25
        and _digest({r["source_key"]: r["text"] for r in additions}) == TEXT_SHA256,
        "搜救原文缺失、重复或内容变化",
    )
    for token in READABLE:
        _check_scene(token, registered[token], rows)


def check_rescue_dialogues(index, extra):
    """Older packages without these registrations remain valid."""
    registered = {t: m for t, m in index.media.items() if "rescue_dialogue" in m}
    additions = [r for r in extra if r["source_key"].startswith(PREFIX)]
    report = index.diagnostics.get("rescue_dialogues")
    if not registered and not additions and report is None:
        return set()
    require(report and GAP not in index.media and not any(r["source_key"] == MISSING for r in extra),
            "搜救转场缺文与清单不符")
    _check(registered, report, additions)
    return set(registered)


def connect_rescue_dialogues(index, resources, tables, text, speakers, extra, *, other=()):
    """Admit the complete set atomically. No fallback from a missing key to a similar caption."""
    if speakers is None or not index.legacy or set(SCANS).intersection(index.media) or text.get(MISSING):
        return
    block = resources.entries.get(f"Blocks/{BLOCK}.blk", {})
    if str(block.get("md5")) != BLOCK_HASH:
        return
    owners = Counter(p for row in tables.perform.values() for p in {row.wise, row.belle} if p)
    lines = LineIndex()
    items = {
        t: dict(lines.resolve(t, tables, text), registry_only=True, rescue_dialogue=True)
        for t in SCANS
    }
    if any(not registration(item) or owners[asset_path(t)] != 1 for t, item in items.items()):
        return
    wanted = {asset_path(t) for t in SCANS}
    scripts, _ = scan_dialogues(resources, wanted, text=text, retain_occurrences=wanted)
    if any(_digest(scripts.get(asset_path(t))) != spec[2] for t, spec in SCANS.items()):
        return
    report = dict(
        media=list(READABLE), block_xxh64=BLOCK_HASH, trigger_verified=False,
        missing=dict(media=GAP, asset=asset_path(GAP), key=MISSING), missing_script=scripts[asset_path(GAP)],
    )
    if any(r["source_key"].startswith(PREFIX) or r["source_key"] == MISSING for source in (extra, *other) for r in source):
        return
    known = set()
    additions = []
    registered = {}
    for token in READABLE:
        path = asset_path(token)
        proof = {path: {k: v for k, v in scripts[path].items() if k != "occurrences"}}
        rows = recover(items[token], proof, known, speakers, text, len(extra) + len(additions))
        if not rows:
            return
        registered[token] = dict(extend_media(items[token], rows), dialogue=proof)
        additions.extend(rows)
        known.update(row["source_key"] for row in rows)
    try:
        _check(registered, report, additions)
    except (ValueError, TypeError, KeyError, IndexError):
        return
    index.diagnostics["dialogue"]["recovered"].extend(r["line_id"] for r in additions)
    index.diagnostics["rescue_dialogues"] = report
    index.media.update(registered)
    extra.extend(additions)
