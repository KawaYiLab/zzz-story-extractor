"""Follow completed guide groups to the ordered UI tips in ConfigNewbie.bytes."""

from __future__ import annotations

import hashlib
import json
import re
import struct
from collections import Counter

from flatbuffers import flexbuffers

from ..perform_graph import asset_hash
from .city_progress import _GUIDE, _pair, _state
from .gameplay import _text_asset
from .legacy_tables import _table
from .season_guides import catalog, verify_catalog
from .season_guides import read_script as _script

_CONFIG = "Data/UI/ConfigNewbie.bytes"
_TABLES = {"ConfigNewbieItem", "NewbieGroup", "TipsConfig", "ConditionConfig"}
_INVALID = (ValueError, TypeError, KeyError, IndexError, AttributeError, struct.error, OverflowError)


def _source(resources):
    import UnityPy

    hashed = asset_hash(_CONFIG)
    found = []
    for block, paths in resources.locate({_CONFIG}).items():
        if _CONFIG not in paths:
            continue
        for cab, blob in resources.cabs(block):
            if hashed.encode() not in blob or b"ConfigNewbie" not in blob:
                continue
            env = UnityPy.load(blob)
            objects = {o.path_id: o for o in env.objects}
            for bundle in objects.values():
                if bundle.class_id != 142:
                    continue
                for name, info in bundle.read().m_Container:
                    if name != hashed:
                        continue
                    pointer = info.asset
                    obj = objects.get(pointer.m_PathID)
                    if pointer.m_FileID or not obj or obj.class_id != 49:
                        raise ValueError("invalid_tutorial_asset")
                    origin, raw = _text_asset(obj.get_raw_data())
                    if origin != "ConfigNewbie":
                        raise ValueError("wrong_tutorial_name")
                    found.append(
                        (
                            raw,
                            dict(
                                path=_CONFIG,
                                block=block,
                                cab=cab,
                                object=obj.path_id,
                                sha256=hashlib.sha256(raw).hexdigest(),
                            ),
                        )
                    )
    if len(found) != 1:
        raise ValueError("ambiguous_tutorial_asset")
    return found[0]


def _groups(raw, expected):
    groups = {}
    for ref in flexbuffers.GetRoot(raw).AsMap["NewbieGroup"].AsVector:
        record = ref.AsMap
        group = record["GroupId"].Value
        if type(group) is not int or group < 0 or group in groups:
            raise ValueError("invalid_tutorial_group")
        groups[group] = record
    if groups.keys() != expected.keys():
        raise ValueError("tutorial_catalog_mismatch")
    return groups


def _terms(step):
    """Only a standalone guide condition, or an explicit disjunction of guide conditions."""
    rule = step.get("completion", {})
    terms = rule.get("terms", ())
    if not step.get("parent") or not terms or rule.get("logic") != ("single" if len(terms) == 1 else "any"):
        return []
    result = []
    for row in terms:
        if row.get("kind") != 3080 or not (match := _GUIDE.fullmatch(row.get("arguments", ""))):
            return []
        result.append((row["id"], int(match[1])))
    if len({group for _, group in result}) != len(terms):
        return []
    return result


def _configurations(number, row, scripts, tips, text):
    # A table link identifies another UI configuration, not a protagonist.
    ids = [(0, number)] + [(i, row.number(i)) for i in (11, 12) if row.number(i)]
    if len({n for _, n in ids}) != len(ids):
        raise ValueError("duplicate_tutorial_script")
    return [_script(n, slot, scripts, tips, text) for slot, n in ids]


def _tutorial(index, key, terms, groups, conditions, raw_conditions, scripts, tips, text):
    result = []
    for condition, number in terms:
        row = groups[number]
        gate = _state(row.text(2), conditions)
        page = row.text(8)
        term = raw_conditions[condition]
        if (
            term.number(4) != 3080
            or term.number(5) != 1
            or term.text(1) != f"GroupID:{number}"
            or not page
            or row.text(2)
            and (not gate or not _pair({"gate": gate}, key, index.steps))
        ):
            raise ValueError("unconfirmed_tutorial_requirement")
        group = dict(condition=condition, group=number, page=page)
        if gate:
            group["gate"] = gate
        group["scripts"] = _configurations(number, row, scripts, tips, text)
        result.append(group)
    return {"logic": index.steps[key]["completion"]["logic"], "groups": result}


def _digest(records):
    raw = json.dumps(sorted(records.items()), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def _referenced(index):
    return {
        int(match[1])
        for step in index.steps.values()
        for term in step.get("completion", {}).get("terms", ())
        if term.get("kind") == 3080 and (match := _GUIDE.fullmatch(term.get("arguments", "")))
    }


def connect_tutorials(index, data, tables, text, resources):
    wanted = {k: refs for k, step in index.steps.items() if (refs := _terms(step))}
    if not _TABLES.issubset(data.tables) or not any(s.get("parent") for s in index.steps.values()):
        return
    report = index.diagnostics["city_tutorials"] = {}
    try:
        raw, source = _source(resources)
        scripts = _groups(raw, _table(data, "ConfigNewbieItem"))
        groups = _table(data, "NewbieGroup")
        tips = _table(data, "TipsConfig")
        conditions = _table(data, "ConditionConfig")
    except _INVALID as exc:
        report.update(status="unavailable", reason=type(exc).__name__)
        return
    accepted, skipped = {}, Counter()
    for key, terms in wanted.items():
        try:
            result = _tutorial(index, key, terms, groups, tables.conditions, conditions, scripts, tips, text)
        except _INVALID as exc:
            skipped[type(exc).__name__] += 1
            continue
        accepted[key] = result
        index.steps[key]["city_tutorial"] = result
    # Reverse direction. A gate does not require the player to run the
    # tutorial. Keep these out of the main sequence and the completion count.
    referenced = _referenced(index)
    openings, missing = {}, []
    for number, row in groups.items():
        if number in referenced:
            continue
        try:
            gate = _state(row.text(2), tables.conditions)
            if not gate or (gate["kind"] == 3010 and gate["state"] != 1):
                continue
            key = gate["step"]
            if not index.steps.get(key, {}).get("parent"):
                continue
            paths = _configurations(number, row, scripts, tips, text)
            group = {"group": number, "gate": gate, "page": row.text(8), "scripts": paths}
        except _INVALID:
            missing.append(number)
            continue
        openings.setdefault(key, []).append(group)
    for key, values in openings.items():
        index.steps[key]["city_guide_gates"] = values
    report.update(
        status="partial" if skipped or missing else "checked",
        source=source,
        catalog_size=len(scripts),
        steps=len(accepted),
        skipped=dict(skipped),
        sha256=_digest(accepted),
        openings={"steps": len(openings), "sha256": _digest(openings), "missing": sorted(missing)},
    )
    if 10020191 in index.steps and index.legacy:
        try:
            report["season_guides"] = catalog(groups, scripts, tips, conditions, text)
        except _INVALID as exc:
            report["season_guides_unavailable"] = type(exc).__name__


def _verify_script(script, names):
    positions = []
    if type(script["size"]) is not int or script["size"] <= 0 or not script["cues"]:
        raise ValueError("主城引导缺少可核对的提示")
    for cue in script["cues"]:
        pos, tip, name, text = (cue[k] for k in ("at", "tip", "source_key", "text"))
        if (
            type(pos) is not int
            or not 0 <= pos < script["size"]
            or type(tip) is not int
            or tip <= 0
            or type(cue["end_flag"]) is not bool
            or not isinstance(name, str)
            or not name.strip()
            or not isinstance(text, str)
            or not text.strip()
            or names.setdefault(tip, (name, text)) != (name, text)
            or names.setdefault(name, text) != text
        ):
            raise ValueError("主城引导节点与提示内容不符")
        positions.append(pos)
    if sorted(set(positions)) != positions:
        raise ValueError("主城引导节点次序无效")


def _check_paths(group, key, scripts, names):
    paths = group["scripts"]
    slots = [v["slot"] for v in paths]
    if (
        not paths
        or paths[0]["id"] != group["group"]
        or slots not in ([0], [0, 11], [0, 12], [0, 11, 12])
        or len({v["id"] for v in paths}) != len(paths)
    ):
        raise ValueError(f"主城引导分组无效 {key}")
    for script in paths:
        number = script["id"]
        signature = script["size"], script["cues"]
        if type(number) is not int or number <= 0 or scripts.setdefault(number, signature) != signature:
            raise ValueError("同一主城引导存在冲突配置")
        _verify_script(script, names)


def check_tutorials(index):
    verify_catalog(index)
    records = {k: s["city_tutorial"] for k, s in index.steps.items() if "city_tutorial" in s}
    report = index.diagnostics.get("city_tutorials", {})
    openings = {k: s["city_guide_gates"] for k, s in index.steps.items() if "city_guide_gates" in s}
    gates = report.get("openings", {})
    if not records and not report.get("steps") and not openings and not gates.get("steps"):
        return
    source = report.get("source", {})
    if (
        not _TABLES.issubset(index.diagnostics.get("data", {}).get("tables", {}))
        or report.get("status") not in ("partial", "checked")
        or report.get("steps") != len(records)
        or report.get("sha256") != _digest(records)
        or (openings or gates)
        and (gates.get("sha256") != _digest(openings) or gates.get("steps") != len(openings))
        or source.get("path") != _CONFIG
        or not re.fullmatch("[a-f0-9]{64}", source.get("sha256", ""))
        or not source.get("block")
        or not source.get("cab")
        or not source.get("object")
    ):
        raise ValueError("主城引导配置与来源或清单不符")
    names, scripts = {}, {}
    claimed = _referenced(index)
    for key, groups in openings.items():
        if not groups or not index.steps[key].get("parent"):
            raise ValueError(f"主城引导缺少开放步骤 {key}")
        for group in groups:
            gate = group["gate"]
            if (
                group["group"] in claimed
                or "condition" in group
                or not isinstance(group["page"], str)
                or gate["step"] != key
                or (gate["kind"], gate["state"]) not in {(3010, 1), (3014, 1), (3014, 3)}
                or type(gate["id"]) is not int
                or gate["id"] <= 0
            ):
                raise ValueError(f"主城引导开放条件不符 {key}")
            claimed.add(group["group"])
            _check_paths(group, key, scripts, names)
    for key, record in records.items():
        step = index.steps[key]
        refs = [(g["condition"], g["group"]) for g in record["groups"]]
        if not refs or refs != _terms(step) or record["logic"] != step["completion"]["logic"]:
            raise ValueError(f"主城引导与任务完成条件不符 {key}")
        for group in record["groups"]:
            parent = {k: v for k, v in group.items() if k != "scripts"}
            if (
                not group["page"]
                or "gate" in group
                and not _pair(group, key, index.steps)
                or "city_guide" in step
                and parent != step["city_guide"]
            ):
                raise ValueError(f"主城引导与任务入口不符 {key}")
            _check_paths(group, key, scripts, names)
