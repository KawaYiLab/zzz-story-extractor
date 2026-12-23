"""Tape-local city scripts. A script registration is never a witnessed quest call."""

from __future__ import annotations

import re
from collections import Counter, defaultdict

from ..sources.dialogue_nodes import scan_dialogues
from ..sources.legacy_tables import _table
from .ambient import validate_bubble
from .dialogue import _validated
from .random_menu import menu_reading
from .special_comparisons import attach_comparisons, check_comparison
from .special_contacts import attach_special_contacts
from .special_routes import (
    extend_special,
    project_special,
    supplements,
    verify_supplements,
)
from .special_scope import borrowed_lines, folder_for, tape_folders
from .targets import LineIndex


def _check_scope(item, folder, rows):
    # An explicitly timed Bubble can reuse a Chat's keys. The cue and its
    # actual occurrence must still agree on the exact resource and time.
    kinds = ("Chat", "Bubble") if item["kind"] == "Bubble" else ("Chat",)
    prefix = tuple(f"Companion_{kind}_{folder}_" for kind in kinds)
    borrowed = borrowed_lines(item, project_special(item, rows))
    if (
        not item["lines"]
        or "legacy_lines" in item
        or any(
            rows[k].get("domain") != "companion"
            or rows[k]["chapter"] != "companion." + folder
            or not rows[k]["source_key"].startswith(prefix)
            for k in item["lines"]
            if k not in borrowed
        )
    ):
        raise ValueError("invalid_special_scope")
    return borrowed


def _missing_tail(item, proof, sources):
    # A single straight run, ending in a contiguous sequence of absent keys.
    # Keep every original node in the proof and stop at the first missing text.
    if item["kind"] != "Chat" or len(proof) != 1 or item["assets"]["F"] != item["assets"]["M"]:
        return None
    parts = next(iter(proof.values()))["sections"]
    if len(parts) != 1 or any(set(n) != {"say"} or len(n["say"]) > 1 for n in parts[0]):
        return None
    indexed = [(i, k) for i, node in enumerate(parts[0]) for k in node["say"]]
    pos = next((i for i, (_, key) in enumerate(indexed) if not sources.get(key)), None)
    if not pos or any(sources.get(key) for _, key in indexed[pos:]):
        return None
    stem = item["assets"]["M"].split("/")[-1][:-6]
    if any(key != f"{stem}_{i:02d}" for i, (_, key) in enumerate(indexed, 1)):
        return None
    return {"node": indexed[pos][0], "keys": [key for _, key in indexed[pos:]]}


def _project(item, scripts, rows, sources, family, text, *, pending=None):
    paths = sorted(set(item["assets"].values()))
    if any(path not in scripts for path in paths):
        raise ValueError("no_script")
    proof = {
        p: {k: scripts[p][k] for k in ("block", "cab", "object", "sha256", "sections", "cues") if k in scripts[p]}
        for p in paths
    }
    occurrences = {p: scripts[p]["occurrences"] for p in paths}
    item = extend_special(item, supplements(item, proof, occurrences, sources, family))
    if borrowed := _check_scope(item, folder_for(item), rows):
        item["special_shared"] = borrowed
        if pending is not None:
            for path, document in proof.items():
                if any(pending.get(path, {}).get(k) != v for k, v in document.items()):
                    raise ValueError("conflicting_special_script")
                for name in ("city_ui", "timeline_calls"):
                    if name in pending[path]:
                        document[name] = pending[path][name]
    if item["kind"] == "Bubble":
        item["bubble"] = proof
        validate_bubble(item, rows)
        return item
    if any("random" in n or "shuffle" in n for v in proof.values() for g in v["sections"] for n in g):
        item["random_menu"] = proof[paths[0]]
        menu_reading(item, rows)
        return item
    if tail := _missing_tail(item, proof, sources):
        events = occurrences[paths[0]]
        for offset, key in enumerate(tail["keys"]):
            hit = events.get(key, ())
            if (
                key in text
                or len(hit) != 1
                or hit[0]["section"] != 0
                or hit[0]["node"] != tail["node"] + offset
                or hit[0]["node_type"] != "MainCityChatPlayStoryNode"
                or hit[0]["text_field"] != "dialogueKey"
            ):
                raise ValueError("ambiguous_special_tail")
        item["special_missing_tail"] = tail
    return _validated(item, proof, rows)


def _family(index):
    return index.diagnostics.get("legacy", {}).get("locations", {}).get("siblings", {})


def _slot_names(data, text):
    candidates = defaultdict(list)
    for uid, row in _table(data, "AvatarBase").items():
        key = row.text(2)
        if re.fullmatch(r"Avatar_(Male|Female)_Size[0-9]+_[A-Za-z]+", key):
            slot = key.rsplit("_", 1)[-1]
            candidates[slot].append({"id": uid, "key": key, "name": text.get(key)})
    return {k: v[0] for k, v in candidates.items() if len(v) == 1 and v[0]["name"]}


def _slots(item, rows):
    return {
        o.get("speaker_slot")
        for k in item["lines"]
        for o in (rows[k].get("perform") or {}).get("occurrences", ())
        if o["asset"] in item["assets"].values() and o["node_type"] == "GalBubbleStoryNode"
    }


def catalog_counts(index):
    summary = {}
    for item in index.media.values():
        if not (tid := item.get("special_tape")):
            continue
        stats = summary.setdefault(str(tid), Counter())
        stats[item["kind"]] += 1
        stats["supplemented"] += len(item.get("special_bindings", ()))
        stats["missing_text"] += len(item.get("special_missing_tail", {}).get("keys", ()))
        stats["menus"] += int("random_menu" in item)
        stats["contacts"] += int("special_contact" in item)
        if "special_comparison" in item:
            stats["comparisons"] += 1
    for tid, stats in summary.items():
        stats["lines"] = len(
            {key for m in index.media.values() if m.get("special_tape") == int(tid) for key in m["lines"]}
        )
    return summary


def connect_special_catalog(index, resources, tables, text, extra, data, *, story=(), pending=None):
    folders = tape_folders(index)
    if not folders:
        return
    rows = {r["line_id"]: r for r in extra if r.get("chapter", "").startswith("companion.Special")}
    rows.update((r["line_id"], r) for r in story if r["family"] == "MainChat")
    lines = LineIndex.build([], [], rows.values())
    candidates = []
    for key, spec in sorted(tables.perform.items()):
        token = f"perform:{key}"
        if spec.kind not in (3, 4) or "/Special" not in (spec.wise or ""):
            continue
        if token in index.media:
            item = index.media[token]
            if not item.get("registry_only") or item.get("dialogue_gap") != "missing_text" or not item["scenes"]:
                continue
        else:
            item = lines.resolve(token, tables, text)
            if item["scenes"]:
                continue
        if item["lines"] and (tape := folders.get(folder_for(item))):
            candidates.append({**item, "registry_only": True, "special_tape": tape["id"]})
    if not candidates:
        return
    wanted = {p for m in candidates for p in m["assets"].values()}
    bubbles = {p for m in candidates if m["kind"] == "Bubble" for p in m["assets"].values()}
    scripts, scan = scan_dialogues(resources, wanted, bubbles, text, retain_occurrences=wanted)
    names = _slot_names(data, text)
    skipped = {}
    for item in candidates:
        try:
            result = _project(item, scripts, rows, lines.sources, _family(index), text, pending=pending)
            if result["kind"] == "Bubble" and (slots := _slots(result, rows)) and slots <= names.keys():
                result["special_slots"] = {slot: names[slot] for slot in sorted(slots)}
                validate_bubble(result, rows)
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            skipped[item["id"]] = str(exc) if isinstance(exc, ValueError) else "invalid_schema"
            continue
        if gap := result.pop("dialogue_gap", None):
            gaps = index.diagnostics["dialogue"]["unprojected_media"]
            gaps[gap] -= 1
            if not gaps[gap]:
                del gaps[gap]
        index.media[item["id"]] = result
    if index.legacy:
        attach_special_contacts(index, data, text, scripts, rows, folders)
        attach_comparisons(index, data, text, scripts, rows, folders)
    index.diagnostics["special_catalog"] = {"scan": scan, "skipped": skipped, "tapes": catalog_counts(index)}


def check_special(index, item, base, lines, bound, folders):
    if "special_tape" not in item:
        if item.keys() & {
            "special_bindings",
            "special_missing_tail",
            "random_menu",
            "special_contact",
            "special_slots",
            "special_shared",
            "special_comparison",
        }:
            raise ValueError("独家视界补充信息没有录像带")
        return
    folder = folder_for(base)
    if (
        item.get("registry_only") is not True
        or "catalog_chapter" in item
        or folder not in folders
        or folders[folder]["id"] != item["special_tape"]
        or not base["lines"]
        or ("bubble" in item) != (base["kind"] == "Bubble")
        or len(item.keys() & {"dialogue", "bubble", "random_menu"}) != 1
    ):
        raise ValueError("独家视界补读条目与录像带或脚本类型不符")
    bound.update(verify_supplements(item, base, lines.sources, _family(index)))
    scope = {**base, "special_bindings": item.get("special_bindings", ())}
    if _check_scope(scope, folder, bound) != item.get("special_shared", []):
        raise ValueError("独家视界共用原文与主线来源不符")
    if "special_comparison" in item:
        check_comparison(index, item, bound, folders[folder])
    if "special_slots" in item:
        names = item["special_slots"]
        if (
            item["kind"] != "Bubble"
            or not names
            or set(names) != _slots(item, bound)
            or len({v["id"] for v in names.values()}) != len(names)
            or "AvatarBase" not in index.diagnostics.get("data", {}).get("tables", {})
        ):
            raise ValueError("独家视界气泡角色不符")
        for slot, role in names.items():
            if (
                not re.fullmatch(r"[A-Za-z]+", slot)
                or type(role["id"]) is not int
                or role["id"] <= 0
                or not re.fullmatch(r"Avatar_(Male|Female)_Size[0-9]+_" + slot, role["key"])
                or not role["name"].strip()
                or any(v["key"] == role["key"] and v != role for v in _family(index).values())
            ):
                raise ValueError("独家视界气泡角色资料不符")
    if "random_menu" in item:
        menu_reading(item, bound)
    if "special_missing_tail" in item:
        expected = _missing_tail(base, item.get("dialogue", {}), lines.sources)
        if not expected or expected != item["special_missing_tail"]:
            raise ValueError("独家视界缺文边界不符")
