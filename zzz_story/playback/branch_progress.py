"""Trace consumers of branch states. A predicate reads a state and never writes it."""

from __future__ import annotations

import re
from collections import defaultdict

from .city_goals import related_goals
from .city_travel import _adjacent

_STATE = re.compile(r"ID:([1-9]\d{0,9})\|State:(0|[1-9]\d{0,9})")


def _positive(n):
    return type(n) is int and n > 0


def _terms(rule):
    """Do not turn an unknown expression or a missing conjunct into a single check."""
    terms = rule.get("terms", ())
    ids = [term.get("id") for term in terms]
    if not ids or not all(map(_positive, ids)) or len(set(ids)) != len(ids):
        return ()
    if len(ids) == 1:
        if rule.get("logic") != "single":
            return ()
        expression = str(ids[0])
    else:
        op = {"any": "|", "all": "&"}.get(rule.get("logic"))
        if not op:
            return ()
        expression = op.join(map(str, ids))
    return terms if rule.get("expression") == expression else ()


def _state(term):
    if term.get("kind") not in (3014, 3540):
        return None
    raw = term.get("arguments")
    match = isinstance(raw, str) and _STATE.fullmatch(raw)
    if not match:
        return None
    key, state = map(int, match.groups())
    # 3540 has the same argument shape but different semantics. Keep it raw.
    if term["kind"] == 3014 and not (
        _positive(term.get("quest")) and type(term.get("state")) is int
        and (term["quest"], term["state"]) == (key, state)
    ):
        return None
    return dict(step=key, state=state, kind=term["kind"], id=term["id"])


def state_readers(index, keys):
    """Keep the entire source rule, including unrelated terms and OR alternatives."""
    result = defaultdict(list)
    for source, records in (("step", index.steps), ("journey", index.journey)):
        for key, row in records.items():
            if not _positive(key) or row.get("id") != key:
                continue
            for field in ("activation", "completion"):
                rule = row.get(field, {})
                for term in _terms(rule):
                    state = _state(term)
                    if not state or state["step"] not in keys or (source == "step" and state["step"] == key):
                        continue
                    result[state["step"]].append({
                        "source": source, "reader": key, "field": field, **state, "rule": rule,
                    })
    access = getattr(index, "diagnostics", {}).get("season_access", {})
    if access.get("status") == "checked":
        for gate in access.get("mixed_tasks", ()):
            for pos, term in enumerate(gate["rule"]["terms"]):
                state = _state(term)
                if not state or state["step"] not in keys or gate["reader"] == state["step"]:
                    continue
                # Repeated operands may occur on either side of a disjunction.
                # Their positions are distinct references, never separate calls.
                result[state["step"]].append(dict(**gate, **state, source="step", mixed=True, ordinal=pos,
                                                  trigger_verified=False))
    return dict(result)


def _single(step, field="completion"):
    terms = _terms(step.get(field, {}))
    return terms[0] if len(terms) == 1 else {}


def repeated_goals(steps, quests, path):
    """Report repeated literal objectives on one track without collapsing their distinct keys."""
    seen = defaultdict(list)
    for key in path:
        step = steps[key]
        quest = quests[key]
        if not (target := quest.get("target")) or not (tags := step.get("city_targets")):
            continue
        goal = step["parent"], step["chain"], tuple(tags), target
        for before in seen[goal]:
            a = quests[before]
            yield dict(
                steps=[before, key], targets=tags, target_keys=[a["target_key"], quest["target_key"]],
                description_keys=[a["description_key"], quest["description_key"]],
                same_description=bool(a.get("description")) and a["description"] == quest.get("description"),
                same_completion=steps[before]["completion"] == step["completion"],
            )
        seen[goal].append(key)


def _ui_readers(steps):
    """Type and parameter must both match. Posts and letters reuse numbers."""
    patterns = {
        3080: ("NewbieGroup", re.compile(r"GroupID:([1-9]\d*)")),
        3061: ("MessageGroupConfig", re.compile(r"LetterGroupID:([1-9]\d*)\|Status:2")),
        3106: ("InterknotConfig", re.compile(r"PostID:([1-9]\d*)")),
    }
    result = defaultdict(list)
    for key, step in steps.items():
        term = _single(step)
        if term.get("kind") not in patterns:
            continue
        source, pattern = patterns[term["kind"]]
        if hit := pattern.fullmatch(term.get("arguments", "")):
            result[source, int(hit[1])].append(dict(step=key, condition=term["id"]))
    return result


def interface_checks(index, keys, gates):
    result = defaultdict(list)
    if not gates:
        return result
    consumers = _ui_readers(index.steps)
    for item in gates:
        rule = item["rule"]
        for term in _terms(rule):
            state = _state(term)
            if not state or state["kind"] != 3014 or state["step"] not in keys:
                continue
            checks = []
            for check in consumers[item["source"], item["reader"]]:
                activation = index.steps[check["step"]].get("activation", {})
                checks.append({**check, "same_activation": rule == activation})
            result[state["step"]].append({**item, **state, "completion_checks": checks})
    return result


def _parallel_paths(index, quests, keys):
    """Compare complete original localization keys. Never splice different parents."""
    matches = related_goals(index.steps, quests, index.steps)
    result = defaultdict(list)
    for key in keys:
        for edge in matches.get(key, ()):
            if edge["relation"] != "other_parent":
                continue
            peer = edge["peer"]
            left, right = index.steps[key], index.steps[peer]
            after = _adjacent(index.steps, key)
            other = _adjacent(index.steps, peer)
            shared_next = bool(after and other and any(
                e["peer"] == other and e["relation"] == "other_parent" for e in matches.get(after, ())
            ))
            result[key].append({
                **edge, "parent": right["parent"], "parent_name": right["parent_name"],
                "same_targets": left["city_targets"] == right["city_targets"],
                "same_completion": left["completion"] == right["completion"],
                "completion": right["completion"], "activation": right["activation"],
                **({"next": [after, other]} if shared_next else {}),
            })
    return result


def time_checks(index, keys):
    """A condition in either slot is an observation. Keep the other slot intact."""
    result = defaultdict(list)
    data = index.diagnostics.get("season_conditions", {})
    for item in data.get("time_events", ()):
        for check in item["checks"]:
            for term in _terms(check["rule"]):
                state = _state(term)
                if state and state["kind"] == 3014 and state["step"] in keys:
                    result[state["step"]].append(dict(
                        source="TimeEvent", reader=item["id"], slot=check["slot"], **state,
                        event=item, trigger_verified=False,
                    ))
    return result


def branch_checks(index, quests, keys):
    """Join direct requirements, outside readers and parallel objectives without merging them."""
    result = defaultdict(dict)
    data = index.diagnostics.get("season_conditions", {})
    for key, rows in time_checks(index, keys).items():
        result[key]["time_checks"] = rows
    for key, rules in interface_checks(index, keys, data.get("gates", ())).items():
        result[key]["interface_checks"] = rules
    for key, peers in _parallel_paths(index, quests, keys).items():
        result[key]["parallel_tasks"] = peers
    for node in index.journey.values():
        if "kind" not in node:
            for key in node["quests"]:
                if key in keys:
                    result[key].setdefault("jump_only", []).append(node["id"])
    values = {r["id"]: r for r in data.get("operands", ()) if r["kind"] == 3007}
    for key in keys:
        if (term := _single(index.steps[key])).get("kind") == 3007 and term["id"] in values:
            result[key]["completion_operand"] = values[term["id"]]
    refs = {row["step"]: row for row in data.get("references", ())}
    for key in refs.keys() & keys:
        ref = refs[key]
        result[key]["city_references"] = ref
        mission = ref["mentioned"]
        if not mission or mission in ref["listed"] or quests.get(mission, {}).get("kind") != 3:
            continue
        path = [key]
        while (nxt := _adjacent(index.steps, path[-1])) in keys and nxt not in path:
            path.append(nxt)
            if nxt in refs and (refs[nxt]["mentioned"] or refs[nxt]["listed"]):
                finish = _state(_single(index.steps[nxt]))
                if refs[nxt]["listed"] == [mission] and _gate(finish or {}, mission):
                    result[key]["commission_path"] = dict(steps=path, mission=mission, completion=finish)
                break
    return result


def _gate(gate, key):
    return (
        _positive(gate.get("id")) and _positive(gate.get("step")) and _positive(gate.get("state"))
        and gate["step"] == key and gate["state"] == 3 and gate.get("kind") == 3014
    )


def _ui_checks(step, before, term):
    guide = step.get("city_guide", {})
    if (
        term.get("kind") == 3080 and _positive(guide.get("group"))
        and guide.get("condition") == term["id"] and term.get("arguments") == f"GroupID:{guide['group']}"
        and _gate(guide.get("gate", {}), before)
    ):
        return dict(kind="guide", group=guide["group"], gate=guide["gate"])
    if term.get("kind") == 3061:
        matches = [
            item for item in step.get("city_letters", ())
            if _positive(item.get("group")) and item.get("required") == {"id": term["id"], "status": 2}
            and term.get("arguments") == f"LetterGroupID:{item['group']}|Status:2"
            and _gate(item.get("after_step", {}), before)
        ]
        if len(matches) == 1:
            item = matches[0]
            return dict(kind="letter", group=item["group"], gate=item["after_step"], status=2)
    return None


def _quest_checks(steps, target):
    """A task may open from either of two routes. Validate each return check independently."""
    rule = steps.get(target, {}).get("activation", {})
    terms = _terms(rule)
    if not terms or rule["logic"] not in ("single", "any"):
        return None
    alternatives = []
    for term in terms:
        gate = _state(term)
        if not gate or gate["kind"] != 3014 or gate["state"] != 3:
            return None
        before = gate["step"]
        if before not in steps or before == target or not (after := _adjacent(steps, before)):
            return None
        finish = _single(steps[after])
        if after == target or not _gate(_state(finish) or {}, target):
            return None
        alternatives.append({"gate": gate, "next": after, "condition": finish["id"]})
    if len({a["gate"]["step"] for a in alternatives}) != len(terms):
        return None
    return dict(kind="quest", quest=target, activation=rule, alternatives=alternatives)


def _visit_checks(steps, before, key, target):
    offer = steps[before].get("partner_invite", {})
    visit = steps[key].get("partner_visit", {})
    parts = visit.get("steps", ())
    start = _state(_single(steps[before]))
    if (
        offer.get("meeting") != key or visit.get("invitation") != before or not _positive(offer.get("group"))
        or visit.get("parent") != target or not parts or len(set(parts)) != len(parts)
        or any(steps.get(k, {}).get("parent") != target for k in parts)
        or any(_adjacent(steps, a) != b for a, b in zip(parts, parts[1:]))
        or not start or start["kind"] != 3014 or start["step"] != parts[0] or start["state"] != 1
    ):
        return None
    return dict(kind="visit", quest=target, group=offer["group"], gate=start, steps=parts)


def paired_check(index, key):
    """Match a preceding gate with a completion check on the same group or task.

    An opening condition on its own is insufficient. Neither a shared objective
    label nor a coincident identifier in an unrelated namespace is a link.
    """
    steps = index.steps
    step = steps[key]
    previous = step.get("city_path", {}).get("previous", ())
    if len(previous) != 1 or previous[0] not in steps or previous[0] == key:
        return None
    before = previous[0]
    term = _single(step)
    if not term or not _positive(before) or _adjacent(steps, before) != key:
        return None
    if term.get("kind") in (3061, 3080):
        pair = _ui_checks(step, before, term)
    elif (finish := _state(term)) and finish["kind"] == 3014 and finish["state"] == 3:
        target = finish["step"]
        if "partner_visit" in step:
            pair = _visit_checks(steps, before, key, target)
        else:
            pair = _quest_checks(steps, target)
            if pair:
                own = [a for a in pair["alternatives"] if a["gate"]["step"] == before and a["next"] == key]
                if len(own) != 1:
                    return None
                pair["gate"] = own[0]["gate"]
    else:
        return None
    if pair:
        return dict(previous=before, step=key, completion=term, **pair)
    return None
