"""Verify short timed bubbles and ordered OngoingTips groups independently of their callers."""

from __future__ import annotations

import re

from ..sources.playback_tables import consecutive_tips
from .special_routes import project_special


def bubble_reading(item: dict, rows: dict[str, dict], side: str) -> list[dict]:
    rows = project_special(item, rows)
    path = item["assets"][side]
    proof = item["bubble"][path]
    if (
        not isinstance(proof, dict)
        or type(proof.get("block")) is not int
        or type(proof.get("object")) is not int
        or not isinstance(proof.get("cab"), str)
        or not proof["cab"]
        or not re.fullmatch("[a-f0-9]{64}", proof.get("sha256", ""))
        or not isinstance(proof.get("cues"), list)
        or not proof["cues"]
    ):
        raise ValueError("invalid_bubble_source")
    occurrences = {}
    for key in item["lines"]:
        row = rows.get(key)
        if not row or row.get("selected_variant") not in (None, side):
            continue
        for occ in (row.get("perform") or {}).get("occurrences", ()):
            if occ.get("asset") != path:
                continue
            pos = occ.get("node")
            if (
                type(pos) is not int
                or pos <= 0
                or pos in occurrences
                or occ.get("section") != 0
                or occ.get("node_type") != "GalBubbleStoryNode"
                or occ.get("text_field") != "Text"
                or occ.get("is_option") is not False
            ):
                raise ValueError("ambiguous_bubble_text")
            occurrences[pos] = (row, occ)
    if len(occurrences) != len(proof["cues"]):
        raise ValueError("incomplete_bubble")
    result = []
    for n, cue in enumerate(proof["cues"], 1):
        if n not in occurrences or not isinstance(cue, list) or len(cue) != 3:
            raise ValueError("invalid_bubble_node")
        row, occ = occurrences[n]
        key, start, end = cue
        if (
            type(start) is not int
            or type(end) is not int
            or not 0 <= start < end
            or [row["source_key"], occ.get("start_time"), occ.get("end_time")] != cue
        ):
            raise ValueError("invalid_bubble_time")
        shown = {**row, "_bubble": {"node": n, "start_ms": start, "end_ms": end}}
        if role := item.get("special_slots", {}).get(occ.get("speaker_slot")):
            if row.get("speaker") and row["speaker"] != role["name"]:
                raise ValueError("conflicting_bubble_speaker")
            if not occ.get("hide_name") and not occ.get("is_narration"):
                shown.update(speaker=role["name"], line_type="dialogue")
        result.append(shown)
    result.sort(key=lambda r: r["_bubble"]["start_ms"])
    active = {}
    overlap = False
    for row in result:
        cue = row["_bubble"]
        slot = occurrences[cue["node"]][1].get("speaker_slot")
        active = {k: end for k, end in active.items() if end > cue["start_ms"]}
        if active:
            if not item.get("special_tape") or not slot or not all(active) or slot in active:
                raise ValueError("overlapping_bubble_cues")
            overlap = True
        active[slot] = cue["end_ms"]
    if overlap:
        for row in result:
            row["_bubble"]["parallel"] = True
    return result


def validate_bubble(item: dict, rows: dict) -> None:
    if (
        item["kind"] != "Bubble"
        or set(item["assets"]) != {"M", "F"}
        or not all(item["assets"].values())
        or set(item["assets"].values()) != set(item["bubble"])
    ):
        raise ValueError("invalid_bubble_binding")
    observed = {r["line_id"] for side in ("M", "F") for r in bubble_reading(item, rows, side)}
    if not observed or observed != set(item["lines"]):
        raise ValueError("incomplete_bubble")


def connect_bubbles(items: list[dict], scripts: dict, rows: dict) -> int:
    linked = 0
    for item in items:
        proof = {p: scripts[p] for p in sorted(set(item["assets"].values())) if p in scripts}
        try:
            validate_bubble({**item, "bubble": proof}, rows)
        except ValueError:
            continue
        item["bubble"] = proof
        linked += 1
    return linked


def tip_routes(item: dict, rows: dict[str, dict]) -> dict[str, list[str]]:
    """A registry group is readable if each position has exactly one row per side."""
    if item.get("kind") != "Ongoing" or not consecutive_tips(item.get("tip_positions", []), item["source_keys"]):
        return {}
    result = {}
    for side in ("F", "M"):
        selected = [
            rows[k] for k in item["lines"] if k in rows and rows[k].get("selected_variant") in (None, side)
        ]
        if [r["source_key"] for r in selected] != item["source_keys"]:
            return {}
        result[side] = [r["line_id"] for r in selected]
    if set(result["M"] + result["F"]) != set(item["lines"]):
        return {}
    return result
