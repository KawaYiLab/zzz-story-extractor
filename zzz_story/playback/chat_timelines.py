"""A chat issuing a timeline request is different from a quest starting the chat."""

from __future__ import annotations

import re

from ..sources.chat_timelines import check_binding, resolve_timelines
from .dialogue_graph import reverse_order


def bind_chat_timelines(scripts, eligible, resources):
    wanted = set()
    for path, proof in scripts.items():
        if path not in eligible:
            proof.pop("timeline_calls", None)
        for row in proof.get("timeline_calls", ()):
            wanted.add(row["timeline_key"])
    if not wanted:
        return {}
    matches = resolve_timelines(resources, wanted)
    for proof in scripts.values():
        for row in proof.get("timeline_calls", ()):
            if binding := matches.get(row["timeline_key"]):
                row["binding"] = binding
    return {"verified": sorted(matches), "missing": sorted(wanted - matches.keys())}


def timeline_positions(proof) -> dict:
    result = {}
    groups = proof["sections"]
    for row in proof.get("timeline_calls", ()):
        at = row["at"]
        if (
            row.keys() - {"at", "timeline_key", "op", "wait", "binding"}
            or not isinstance(at, list)
            or len(at) != 2
            or any(type(i) is not int or i < 0 for i in at)
            or at[0] >= len(groups)
            or at[1] >= len(groups[at[0]])
            or groups[at[0]][at[1]] != {"say": []}
            or tuple(at) in result
            or not isinstance(row["timeline_key"], str)
            or not re.fullmatch(r"[A-Za-z0-9_]+", row["timeline_key"])
            or row["op"] not in ("play", "stop")
            or type(row["wait"]) is not bool
        ):
            raise ValueError("invalid_chat_timeline")
        if "binding" in row:
            check_binding(row["timeline_key"], row["binding"])
        result[tuple(at)] = row
    return result


def timeline_effects(proof, edges):
    """Pair a stop only when *every* route has the same latest start for that literal key."""
    calls = timeline_positions(proof)
    result = {}
    if not calls:
        return result
    order = reverse_order(edges)
    for key in sorted({c["timeline_key"] for c in calls.values()}):
        pending = {(0, 0): {None}}
        for addr in reversed(order):
            active = pending.pop(addr)
            event = calls.get(addr)
            if event and event["timeline_key"] == key:
                row = {**event, "kind": "timeline"}
                if event["op"] == "play":
                    active = {addr}
                else:
                    if None not in active and len(active) == 1:
                        row["play_at"] = list(next(iter(active)))
                    active = {None}
                result[addr] = row
            for child in edges[addr]:
                pending.setdefault(child, set()).update(active)
    plays = [addr for addr in reversed(order) if result.get(addr, {}).get("op") == "play"]
    if len(plays) > 1:
        # A topological order alone does not order different branches. Number
        # requests only when they are all present on every route through this chat.
        required = {}
        for addr in order:
            children = edges[addr]
            required[addr] = set.intersection(*(required[c] for c in children)) if children else set()
            if result.get(addr, {}).get("op") == "play":
                required[addr].add(addr)
        if required[0, 0] == set(plays):
            for number, addr in enumerate(plays, 1):
                result[addr]["ordinal"] = number
            for row in result.values():
                if start := row.get("play_at"):
                    row["ordinal"] = result[tuple(start)]["ordinal"]
    return result


def timeline_title(call: dict) -> str:
    key = call["timeline_key"]
    title = "过夜演出" if re.fullmatch(r"Cutscene_Overnight_MainCharacter_\d+F?", key) else "场景演出"
    return (f"第 {call['ordinal']} 段" if "ordinal" in call else "") + title


def check_chat_timelines(index):
    report = index.diagnostics.get("dialogue", {}).get("city_timelines", {})
    matched = set(report.get("verified", ()))
    missing = set(report.get("missing", ()))
    bindings = {}
    if matched & missing:
        raise ValueError("主城时间轴的资源状态矛盾")
    for item in index.media.values():
        for proof in item.get("dialogue", {}).values():
            for row in proof.get("timeline_calls", ()):
                key = row["timeline_key"]
                binding = row.get("binding")
                if (
                    item["kind"] != "Chat"
                    or key not in (matched if binding else missing)
                    or bindings.setdefault(key, binding) != binding
                ):
                    raise ValueError(f"主城时间轴与资源索引不符 {key}")
