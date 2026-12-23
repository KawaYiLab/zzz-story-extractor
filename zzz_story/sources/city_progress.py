"""Match task conditions against typed city tutorial and message tables.

A step may require a thread to reach a state, or a thread may be gated by
a step. Neither relation is an instruction to open a UI automatically.
"""

from __future__ import annotations

import re
import struct
from collections import defaultdict
from hashlib import sha256
from json import dumps

from .legacy_tables import _table
from .playback_tables import rows

_STATE = re.compile(r"ID:([1-9]\d*)\|State:([13])")
_LETTER = re.compile(r"LetterGroupID:([1-9]\d*)\|Status:2")
_GUIDE = re.compile(r"GroupID:([1-9]\d*)")


def thread_digest(rows: list) -> str:
    """Compare event order, transitions, sender IDs and exact text keys to the independent audit."""
    return sha256(dumps(rows, ensure_ascii=False, separators=(",", ":")).encode("utf8")).hexdigest()


def _term(step: dict, kind: int, pattern):
    rule = step["completion"]
    if rule["logic"] != "single" or len(rule["terms"]) != 1:
        return None
    term = rule["terms"][0]
    if term.get("kind") == kind and (m := pattern.fullmatch(term["arguments"])):
        return term["id"], int(m[1])
    return None


def _state(expression, conditions):
    if not re.fullmatch(r"[1-9]\d*", expression):
        return None
    if not (term := conditions.get(int(expression))) or term.kind not in (3010, 3014):
        return None
    if match := _STATE.fullmatch(term.arguments):
        return {"id": int(expression), "kind": term.kind, "step": int(match[1]), "state": int(match[2])}
    return None


def _pair(guide, key, steps):
    gate = guide["gate"]
    if gate["step"] == key:
        return gate["kind"] in (3010, 3014) and gate["state"] == 1
    if gate["kind"] != 3014 or gate["state"] not in (1, 3) or gate["step"] not in steps:
        return False
    previous, step = steps[gate["step"]], steps[key]
    return (
        previous["chain"] == step["chain"]
        and previous["offset"] + 1 == step["offset"]
        and previous["parent"] == step["parent"]
    )


def _guides(data, conditions, steps):
    table = _table(data, "NewbieGroup")
    result = {}
    for key, step in steps.items():
        if not step["parent"] or not (ref := _term(step, 3080, _GUIDE)):
            continue
        condition, group = ref
        if not (row := table.get(group)) or not (gate := _state(row.text(2), conditions)):
            continue
        guide = {"group": group, "condition": condition, "gate": gate, "page": row.text(8)}
        if guide["page"] and _pair(guide, key, steps):
            result[key] = guide
    return result


def _messages(data, conditions, steps):
    groups = _table(data, "MessageGroupConfig")
    if not groups or "MessageConfig" not in data.tables:
        return {}
    links = defaultdict(dict)
    for key, step in steps.items():
        if not step["parent"] or not (ref := _term(step, 3061, _LETTER)):
            continue
        condition, group = ref
        if group in groups:
            links[key][group] = {"group": group, "required": {"id": condition, "status": 2}}
    for group, row in groups.items():
        # An availability condition with other conjuncts may be unrelated to this story.
        gate = _state(row.text(3), conditions)
        if not gate or gate["kind"] != 3014 or gate["state"] != 1:
            continue
        key = gate["step"]
        if key in steps and steps[key]["parent"]:
            links[key].setdefault(group, {"group": group})["gate"] = gate
    wanted = {n for group in links.values() for n in group}
    scripts = message_scripts(data, wanted)
    result = defaultdict(list)
    for key, items in links.items():
        for group, link in items.items():
            contact = groups[group].number(7)
            if contact > 0 and scripts[group]:
                info = {**link, "contact": contact, "script_sha256": thread_digest(scripts[group])}
                if groups[group].number(9) == 1:
                    info["group_chat"] = True
                prior = _state(groups[group].text(3), conditions)
                if (
                    "required" in link
                    and prior
                    and prior["kind"] == 3014
                    and prior["state"] == 3
                    and _pair({"gate": prior}, key, steps)
                ):
                    info["after_step"] = prior
                result[key].append(info)
    return dict(result)


def message_scripts(data, wanted):
    return message_rows(rows(data.tables["MessageConfig"].data), wanted)


def message_rows(records, wanted):
    """Use the same sender, reply and text fields for current and archived FileCfg rows."""
    scripts = defaultdict(list)
    for row in records:
        group = row.number(0)
        if group in wanted:
            scripts[group].append(
                [row.number(k) for k in (1, 2, 4, 9, 10, 11, 14, 17)] + [row.text(k) for k in (7, 12, 13, 15, 16)]
            )
    return scripts


def connect_progress(index, assets, tables):
    for name, load in (("city_guide", _guides), ("city_letters", _messages)):
        try:
            values = load(assets, tables.conditions, index.steps)
        except (ValueError, TypeError, IndexError, struct.error, KeyError) as exc:
            index.diagnostics[name] = {"status": "unavailable", "reason": type(exc).__name__}
            continue
        if values:
            for key, row in values.items():
                index.steps[key][name] = row
            index.diagnostics[name] = {"steps": len(values)}


def check_progress(index):
    """Recheck both directions without needing the local client on the reading machine."""
    tables = index.diagnostics.get("data", {}).get("tables", {})
    observed = defaultdict(set)
    definitions = {}
    for key, step in index.steps.items():
        if guide := step.get("city_guide"):
            gate = guide["gate"]
            if (
                "NewbieGroup" not in tables
                or not step["parent"]
                or _term(step, 3080, _GUIDE) != (guide["condition"], guide["group"])
                or not isinstance(guide["page"], str)
                or not guide["page"]
                or not _pair(guide, key, index.steps)
            ):
                raise ValueError(f"主城引导条件不符 {key}")
            observed["city_guide"].add(key)
        groups = set()
        for item in step.get("city_letters", ()):
            group = item["group"]
            signature = item["contact"], item["script_sha256"], item.get("group_chat", False)
            if (
                not {"MessageGroupConfig", "MessageConfig"}.issubset(tables)
                or not step["parent"]
                or type(group) is not int
                or group <= 0
                or group in groups
                or type(item["contact"]) is not int
                or item["contact"] <= 0
                or not re.fullmatch("[0-9a-f]{64}", item["script_sha256"])
                or definitions.setdefault(group, signature) != signature
                or not (item.get("gate") or item.get("required"))
            ):
                raise ValueError(f"主城短信引用无效 {key}")
            groups.add(group)
            if "group_chat" in item and item["group_chat"] is not True:
                raise ValueError(f"主城短信群组标记不符 {key}")
            if prior := item.get("after_step"):
                if (
                    "required" not in item
                    or prior["kind"] != 3014
                    or prior["state"] != 3
                    or not _pair({"gate": prior}, key, index.steps)
                ):
                    raise ValueError(f"主城短信上一步与开放条件不符 {key}")
            if gate := item.get("gate"):
                if (
                    gate != {"kind": 3014, "step": key, "state": 1, "id": gate["id"]}
                    or type(gate["id"]) is not int
                    or gate["id"] <= 0
                ):
                    raise ValueError(f"主城短信开放条件不符 {key}")
            if required := item.get("required"):
                if required["status"] != 2 or _term(step, 3061, _LETTER) != (required["id"], group):
                    raise ValueError(f"主城短信完成条件不符 {key}")
            observed["city_letters"].add(key)
    for name in ("city_guide", "city_letters"):
        if len(observed[name]) != index.diagnostics.get(name, {}).get("steps", 0):
            raise ValueError("主城引导或短信步骤数不符")
