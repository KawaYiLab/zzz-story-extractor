"""Separate the two meetings by the vendor plan, task edges and lunch references."""

from __future__ import annotations

from itertools import pairwise

from scripts.branch_assets import SIDES, token_for
from scripts.branch_city_checks import _scene
from scripts.branch_meeting import (
    CALLS,
    CAST,
    CHATS,
    LUNCH,
    PLACE,
    REMINDERS,
    STEPS,
    UNTIMED,
)
from scripts.branch_older import _required_sequence
from zzz_story.playback.city_route import require
from zzz_story.playback.dialogue_graph import control_graph
from zzz_story.playback.reading_sources import source_scene

CHAIN = (10020253, *STEPS, 10020252, 10020254, 10020257, 10020259)


def meeting_links(key):
    if key in STEPS:
        # Both objectives use exactly the same pair, so neither script can
        # be assigned to one of them by actor ID or presence in the table.
        for number in CHATS:
            yield token_for(number), "meeting_actor", dict(shared_steps=list(STEPS))
        for number in (*REMINDERS, *CALLS):
            yield token_for(number), "meeting_bubble", dict(shared_steps=list(STEPS))
    elif key == 10020257:
        yield token_for(LUNCH), "meeting_bubble", dict(mentions="乔普师傅")


def _objectives(index, quests, tasks, snapshots):
    tags = [row[0] for row in CAST.values()]
    owners = {k: r["city_targets"] for k, r in index.steps.items() if set(tags).intersection(r.get("city_targets", ()))}
    require(owners == dict.fromkeys(STEPS, tags), "临街出口的对象另有主城目标")
    for k in CHAIN:
        step = index.steps[k]
        require(step["parent"] == 100301001 and tasks[k]["playback"]["matching_goals"] == list(snapshots),
                "进货到午饭后的目标或说明变化")
        for name in ("activation", "completion"):
            expected = "30120010" if k == 10020257 and name == "completion" else ""
            require(step[name]["expression"] == expected, "进货任务状态条件发生变化")
    for a, b in pairwise(CHAIN):
        require(index.steps[a]["city_path"]["next"] == [b] and index.steps[b]["city_path"]["previous"] == [a]
                and all(h["tasks"][a][1] == [b] and h["tasks"][b][0] == [a] for h in snapshots.values()),
                "临街出口、牧羊人和拉面店的先后关系变化")
    pair = tasks[STEPS[0]]["playback"]["same_description_next"]
    require(pair["step"] == STEPS[1] and pair["versions"] == list(snapshots)
            and all(pair["same"][field] for field in ("tag", "npc", "position", "kind")),
            "临街出口的两项目标不再共用同样的说明和人物")
    for section, k in enumerate(STEPS, 1):
        city = index.steps[k]["city_objective"]
        require(city["kind"] == 1 and city["section"] == section and city["sections"] == [section]
                and all(t in quests[k]["description"] for t in ("临街出口", "会合", "塔维斯", "供货商"))
                and [(r["tag"], r["npc"], r["name"], r["position"]) for r in city["objects"]] ==
                [(*actor, PLACE) for actor in CAST.values()]
                and all(not obj["interactions"] and obj["versions"] == list(snapshots)
                        for obj in tasks[k]["playback"]["object_checks"]), "临街出口的交互、人物或位置不同")
    require("吃过午饭一起出发" in quests[10020257]["description"] and "乔普师傅" in quests[10020257]["description"]
            and "乔普师傅说铃已经独自出发" in quests[10020259]["description"], "午饭后的约定或独自出发的说明变化")


def _choices(proof, side):
    """The public-transport/lunch plan is only reachable via the second option."""
    nodes, edges = control_graph(proof["sections"], side)
    require(edges[0, 2] == [(1, 0), (2, 0)] and edges[1, 0] == [(1, 1)]
            and edges[2, 0] == [(2, 1)] and edges[2, 1] == [(2, 2)] and nodes[2, 2] == {"jump": [1, 1]}
            and edges[1, 2] == [(-1, -1)], "会合时的回答、跳转或汇合点发生变化")
    return dict(
        required=_required_sequence(proof, side, ((0, 1), (0, 2), (1, 1), (1, 2))),
        responses=[dict(option=key, lines=points) for (key, _), points in zip(
            nodes[0, 2]["options"], ([[1, 0]], [[2, 0], [2, 1]]), strict=True
        )], join=[1, 1], unbound=[1, 2],
    )


def _compare(index, routes, side):
    tag, _, name = CAST[side]
    result = dict(target=tag, name=name, chats={})
    for n in CHATS:
        proof, lines = _scene(index, routes, n, side)
        spoken = [r for r in lines if r["_choice"] is None]
        shown = [r for r in spoken if r.get("_speaker_witness")]
        marks = [[0, 0, "enter", tag]] + sorted([*r["_address"], "speaker", tag] for r in spoken)
        require(proof["city_marks"] == marks and len(spoken) == 5 and all(r.get("speaker") == name for r in spoken)
                and len(shown) == 3 and all(r["_speaker_witness"] == lines[0]["line_id"] for r in shown)
                and lines[-1].get("_unbound") and not any(r.get("_unbound") for r in lines[:-1]),
                "临街出口的登场、共用台词署名或末尾选择变化")
        record = result["chats"][token_for(n)] = dict(
            name_key=proof["actor_key"], entry_slot=proof["entry_slot"], speech_slot=proof["speech_slot"],
            speech=[list(r["_address"]) for r in spoken], witnesses={r["line_id"]: r["_speaker_witness"] for r in shown},
        )
        if n == CHATS[0]:
            other, short = _scene(index, routes, 30200051, side)
            pairs = list(zip(lines[-2:], short, strict=True))
            require("临街出口集合" in short[0]["text"] and "待会儿见" in short[1]["text"]
                    and all(a["text"] == b["text"] and a.get("speaker") == b.get("speaker")
                            and a["source_key"] != b["source_key"] for a, b in pairs),
                    "商讨进货时另一段交谈的结尾不符")
            record.update(
                required=_required_sequence(proof, side, ((0, 1), (1, 2), (2, 0), (2, 1), (2, 2))),
                unbound=[2, 2], parallel=dict(media=token_for(30200051), step=10020253,
                                             required=_required_sequence(other, side, tuple(r["_address"] for r in short)),
                                             pairs=[[a["line_id"], b["line_id"]] for a, b in pairs]),
            )
        else:
            record.update(_choices(proof, side))
            require("动作比我快" in lines[1]["text"] and "怎么安排" in lines[3]["text"]
                    and "公共交通" in lines[4]["text"] and "供货商" in lines[4]["text"]
                    and "午饭" in lines[5]["text"] and "下午" in lines[5]["text"]
                    and "现在就出发" in lines[-2]["text"], "进货计划不在询问安排的选项下")
    proof, shop = _scene(index, routes, 3019005, side)
    require(all(shop[i]["speaker"] == "乔普师傅" for i in (2, 3, 4))
            and "录像店的车" in shop[2]["text"] and "她自己负责进货" in shop[3]["text"]
            and "大桥" in shop[4]["text"], "乔普师傅目击的车辆、推测和去向不符")
    result["noodles"] = dict(media=token_for(3019005), step=10020257,
                             required=_required_sequence(proof, side, tuple(r["_address"] for r in shop[2:5])))
    return result


def attach_meeting(index, quests, tasks, source, snapshots, routes, resources):
    _objectives(index, quests, tasks, snapshots)
    report = source["street_meeting"] = dict(
        steps=list(CHAIN), shared_targets=list(STEPS), position=PLACE, versions=list(snapshots),
        routes={s: _compare(index, routes, s) for s in SIDES}, trigger_verified=False,
        order_verified_between_scripts=False, bubbles=[],
    )
    for k in CHAIN:
        checks = tasks[k]["playback"]
        checks["street_meeting"] = dict(shared_targets=k in STEPS, trigger_verified=False)
    for n in (*CHATS, *REMINDERS, *CALLS, LUNCH):
        token = token_for(n)
        record = resources[token]
        require(record["matching_registration_and_text"] == list(snapshots) and "scene" not in record,
                "临街出口的登记和原文版本变化或重复展示")
        facts = dict(comparison="meeting_actor" if n in CHATS else "meeting_bubble", trigger_verified=False)
        record["scene"] = source_scene(index, token, routes, facts)
        if n not in CHATS:
            item = index.media[token]
            row, = [routes["M"][k] for k in item["lines"]]
            occ, = row["perform"]["occurrences"]
            require((occ["start_time"], occ["end_time"]) == (0, 0 if n == UNTIMED else 3000)
                    and (n != LUNCH or "乔普师傅" in row["text"] and "午餐时间" in row["text"]),
                    "临街出口或午饭提示变化")
            report["bubbles"].append(dict(
                media=token, role="lunch" if n == LUNCH else "reminder" if n in REMINDERS else "call",
                slot=occ["speaker_slot"], start_ms=occ["start_time"], end_ms=occ["end_time"],
                timing_verified=n != UNTIMED, speaker_verified=False, trigger_verified=False,
            ))
