"""Cross-reference OVA objectives without attributing script calls to them.

A retained target is different from an unambiguous one-step contact. An
address in a transition record is also not evidence of arrival, especially
when the position flag is off. Keep these comparisons outside city_clues.
"""

from __future__ import annotations

import re

from ..sources.city_ui import ui_positions
from ..sources.legacy_tables import _table
from .chat_timelines import timeline_positions
from .outcomes import choices_for_nodes
from .special_contacts import _spoken
from .special_routes import project_special
from .special_scope import folder_for


def _adjacent(steps, key, field):
    source = steps[key]
    path = source.get("city_path", {})
    links = path.get(field, ())
    if len(links) != 1 or links[0] not in steps:
        return None
    other = steps[links[0]]
    back, delta = ("previous", 1) if field == "next" else ("next", -1)
    if (
        other["parent"] == source["parent"]
        and other["chain"] == source["chain"]
        and other["offset"] == source["offset"] + delta
        and other.get("city_path", {}).get(back) == [key]
    ):
        return links[0]
    return None


def _rest(index, item, steps):
    if not item.get("special_shared"):
        return None
    candidates = []
    for key, step in steps.items():
        targets = step.get("city_targets", ())
        if len(targets) != 1:
            continue
        obj = index.legacy.get(f"object:{targets[0]}", {})
        pos = obj.get("position", "")
        if (
            pos.endswith("_StoreNPC_BedMale")
            and obj.get("alternate") == pos.removesuffix("Male") + "Female"
            and key in obj.get("sole", ())
        ):
            candidates.append((key, targets[0]))
    if len(candidates) != 1:
        return None
    key, tag = candidates[0]
    found = {}
    for side, path in item["assets"].items():
        proof = item["dialogue"][path]
        calls = timeline_positions(proof)
        if len(calls) != 1:
            return None
        (((s, n), call),) = calls.items()
        post = ui_positions(proof).get((s, n + 1))
        suffix = "F" if side == "F" else ""
        if (
            call["op"] != "play"
            or not call.get("binding")
            or not re.fullmatch(r"Cutscene_Overnight_MainCharacter_[0-9]+" + suffix, call["timeline_key"])
            or not post
            or post["kind"] != "post"
            or not post.get("article")
        ):
            return None
        choice = _arm(proof, side, (s, n))
        if not choice or _arm(proof, side, (s, n + 1)) != choice:
            return None
        found[side] = (call["timeline_key"].removesuffix("F"), post["post"], choice)
    if found["M"] == found["F"]:
        timeline, post, choice = found["M"]
        return dict(kind="rest", step=key, tag=tag, timeline=timeline, post=post, option=choice)
    return None


def _arm(proof, side, at):
    answers = choices_for_nodes(proof, side, [at])
    if not answers or len(answers) != 1 or len(answers[0]) != 1:
        return None
    (((s, n), selected),) = answers[0]
    menu = proof["sections"][s][n].get("options", ())
    if len(menu) == 2:
        return menu[selected][0]
    return None


def _departure(proof, at):
    """Require a single two-way choice with explicit opposite result writes."""
    parts = proof["sections"]
    if len(parts) != 3 or not all(parts):
        return None
    options = parts[0][-1].get("options", ())
    if (
        len(options) != 2
        or {tuple(dest) for _, dest in options} != {(1, 0), (2, 0)}
        or any(set(n) != {"say"} for n in parts[0][:-1])
        or any(set(n) != {"say"} for g in parts[1:] for n in g[1:])
        or at[0] not in (1, 2)
        or at[1] != len(parts[at[0]]) - 1
        or parts[at[0]][at[1]] != {"say": []}
        or parts[at[0]][0] != {"set": {"TalkChoosen1": 1}}
        or parts[3 - at[0]][0] != {"set": {"TalkChoosen1": 0}}
    ):
        return None
    keys = {s: key for key, (s, _) in options}
    selected = keys[at[0]]
    if selected != keys[3 - at[0]] and all(_arm(proof, side, at) == selected for side in ("M", "F")):
        return selected, keys[3 - at[0]]
    return None


def _speakers(item, rows):
    names = {}
    for line in item["lines"]:
        row = rows[line]
        if not row.get("speaker"):
            continue
        for occ in (row.get("perform") or {}).get("occurrences", ()):
            key = occ.get("avatar") or ""
            if occ["asset"] == item["assets"]["M"] and key.startswith("Companion_Chat_" + folder_for(item) + "_"):
                names.setdefault(key, set()).add(row["speaker"])
    return {k: next(iter(v)) for k, v in names.items() if len(v) == 1 and _spoken(item, rows, k)}


def _compare(index, item, rows, tape, evidence):
    steps = {
        k: s
        for k, s in index.steps.items()
        if s.get("parent") and s.get("resource_groups") == tape["resource_groups"]
    }
    if evidence is None:
        return _rest(index, item, steps)
    if item["assets"]["M"] != item["assets"]["F"]:
        return None
    proof = item["dialogue"][item["assets"]["M"]]
    number = re.match(r"Special[0-9]+", folder_for(item))[0]
    obj, at = evidence["object"], evidence["at"]
    if (
        not re.fullmatch(r"[A-Za-z0-9_]+_NPCPos_" + number + r"_[0-9]+_[0-9]+", obj["position"])
        or not obj["name_key"].startswith("Companion_Chat_" + folder_for(item) + "_")
        or not obj["name"].strip()
        or type(obj["tag"]) is not int
        or obj["tag"] <= 0
        or len(at) != 2
        or any(type(i) is not int or i < 0 for i in at)
        or at[0] >= len(proof["sections"])
        or at[1] >= len(proof["sections"][at[0]])
    ):
        return None
    owners = {k for k, s in steps.items() if obj["tag"] in s.get("city_targets", ())}
    names = _speakers(item, rows)
    if list(names.values()) != [obj["name"]]:
        return None
    if "transition" not in evidence:
        key = int(obj["position"].split("_")[-2])
        if key not in owners or obj["name_key"] not in names:
            return None
        following = _adjacent(steps, key, "next")
        if (
            owners == {key, following}
            and steps[key]["city_targets"] == [obj["tag"]]
            and len(steps[following]["city_targets"]) > 1
            and proof["sections"][at[0]][at[1]] == {"say": []}
            and all(choices_for_nodes(proof, s, [at]) == ((),) for s in ("M", "F"))
        ):
            return dict(kind="retained", step=key, following=following, evidence=evidence)
        return None
    transition = evidence["transition"]
    found = re.fullmatch(r"[A-Za-z0-9_]+_PlayerPos_" + number + r"_([1-9][0-9]*)", transition["position"])
    if (
        not found
        or (place := int(found[1])) not in steps
        or type(transition["id"]) is not int
        or transition["id"] <= 0
        or type(transition["flag"]) is not bool
        or not (options := _departure(proof, at))
    ):
        return None
    relevant = owners.intersection({place, _adjacent(steps, place, "previous")})
    if not relevant:
        return None
    # For a target retained across both steps, the transition's own name
    # distinguishes the second step. Never project the exit onto the first.
    step = place if place in relevant else relevant.pop()
    return dict(
        kind="departure",
        step=step,
        position_step=place,
        option=options[0],
        other=options[1],
        speaker_key=next(iter(names)),
        evidence=evidence,
    )


def _witnesses(item, scripts, transitions, objects):
    path = item["assets"]["M"]
    if path != item["assets"]["F"]:
        if item.get("special_shared"):
            yield None
        return
    marks = scripts[path].get("city_marks", ())
    if len(marks) != 1:
        return
    ((s, n, op, value),) = marks
    if op == "look" and value in objects:
        yield {"at": [s, n], "object": objects[value]}
    if op == "exit" and value in transitions:
        row = transitions[value]
        if "_PlayerPos_Special" not in (position := row.text(7)):
            return
        transition = dict(id=value, position=position, flag=row.flag(6))
        for obj in objects.values():
            yield {"at": [s, n], "object": obj, "transition": transition}


def attach_comparisons(index, data, text, scripts, rows, folders):
    objects = _table(data, "MainCityObject")
    transitions = _table(data, "TransitionConfig")
    targets = {}
    for folder, tape in folders.items():
        pool = {}
        for step in index.steps.values():
            if step.get("resource_groups") != tape["resource_groups"]:
                continue
            for tag in step.get("city_targets", ()):
                if tag in pool or tag not in objects:
                    continue
                obj = objects[tag]
                key = obj.text(4)
                if key.startswith("Companion_Chat_" + folder + "_") and (name := text.get(key)):
                    pool[tag] = dict(tag=tag, name_key=key, position=obj.text(2), name=name)
        targets[folder] = pool
    for item in index.media.values():
        if "special_tape" not in item or "dialogue" not in item or "special_contact" in item:
            continue
        folder = folder_for(item)
        matches = []
        for proof in _witnesses(item, scripts, transitions, targets[folder]):
            if match := _compare(index, item, project_special(item, rows), folders[folder], proof):
                matches.append(match)
        if len(matches) == 1:
            item["special_comparison"] = matches[0]


def check_comparison(index, item, rows, tape):
    match = item["special_comparison"]
    tables = index.diagnostics.get("data", {}).get("tables", {})
    required = {"MainCityObject", "MainCityQuest"}
    if match["kind"] == "departure":
        required.add("TransitionConfig")
    if (
        "special_contact" in item
        or "dialogue" not in item
        or not required <= tables.keys()
        or _compare(index, item, project_special(item, rows), tape, match.get("evidence")) != match
    ):
        raise ValueError("独家视界的任务对照与对象、选项或任务链不符")


def comparison_label(match):
    if match["kind"] == "rest":
        return "睡前查看绳网"
    name = match["evidence"]["object"]["name"]
    return name + (" · 出发选择" if match["kind"] == "departure" else " · 交谈")


def comparison_note(match, *, detail=False):
    if match["kind"] == "rest":
        return "本盘只有这一步以床为目标。选择躺下后，两个视角都会播放过夜演出并打开同一篇绳网帖子。"
    source = match["evidence"]
    name = source["object"]["name"]
    if match["kind"] == "retained":
        return f"本步只要求找{name}。下一步仍保留这个目标。对白开场转向的角色就是这个人，站位名称含有本步编号。"
    cfg = source["transition"]
    which = "本步" if match["step"] == match["position_step"] else "下一步"
    label = f"交谈对象与任务目标同名。出发选项请求的转场中，位置名称含有{which}编号。暂缓时没有这个请求。"
    if detail:
        label += f" 转场 `{cfg['id']}`，配置位置 `{cfg['position']}`，位置标志 `{int(cfg['flag'])}`。"
    return label
