"""Keep old catalog comparisons independent of the direct city call graph."""

from __future__ import annotations

from collections import defaultdict

from scripts.branch_assets import SIDES, token_for
from scripts.branch_history import condition_ids, digest
from zzz_story.clean import clean_text
from zzz_story.playback.city_route import require, required_stages
from zzz_story.playback.legacy_city import _reachable
from zzz_story.playback.older_catalog import catalog_chapter
from zzz_story.playback.voice import reading


def _required_sequence(proof, side, points):
    """Every path from the start to an exit must visit the same selected nodes."""
    required_stages(proof, side, [(at,) for at in points])
    return [list(at) for at in points]


def required_lines(index, number, routes, selections):
    item = index.media[token_for(number)]
    result = {}
    for side in SIDES:
        proof = item["dialogue"][item["assets"][side]]
        lines = reading(item, routes[side], side)
        points = []
        for pos, speaker, terms in selections:
            line = lines[pos]
            name = speaker if speaker else ("哲" if side == "F" else "铃")
            require(line.get("speaker") == name and all(t in line["text"] for t in terms),
                    f"关键台词或说话人不同 {number}/{side}")
            points.append(line["_address"])
        result[side] = _required_sequence(proof, side, tuple(points))
    return result


def _commission(index, row, record, snapshots, rules):
    # Older exports did not attach a synthesized commission_path. Check
    # its two source records directly, independently of the reading format.
    start, end = index.steps[10020232], index.steps[10020203]
    term = rules[1040140025]
    require(start["city_path"]["next"] == [10020203] and end["city_path"]["previous"] == [10020232]
            and start["commission_refs"] == [dict(mission=10010201, slot=19, step=10020203)]
            and end["legacy"] == [dict(mission=10010201, condition=term["id"], listed=True)]
            and end["completion"]["expression"] == str(term["id"])
            and term["kind"] == 3014 and term["arguments"] == "ID:10010201|State:3",
            "清理建材委托与咖啡店面谈的关系变化")
    for state in snapshots.values():
        before = state["tasks"][10020232]
        after = state["tasks"][10020203]
        require(before[1] == [10020203] and before[5] == 10010201 and after[0] == [10020232]
                and after[3:5] == ["1040140025", [10010201]] and state["transitions"][10210] == [False, ""],
                "咖啡店的后续委托或转场配置不符")
    others = [10020137, 10020307]
    require(row["city_targets"] == [201001] and all(index.steps[k]["city_targets"] == [201001] for k in others),
            "咖啡店的牧羊人对象不再相同")
    for side in SIDES:
        e = record["effects"][side]
        require(e["transition"] == 10210 and not e["conditional"], "咖啡店转场不符")
    return dict(mission=10010201, completion=1040140025, next=10020203, shared_target_steps=others,
                transition=10210, historical_destination=False, mission_start_verified=False)


def _edits(quest, snapshots, record):
    message = digest(["（手机振动…）", "好像是新消息，看看发生了什么…"])
    morning = digest(["（又是新的一天！）", f"（{quest['description']}）"])
    groups = {"message": [], "morning": []}
    for v, state in snapshots.items():
        signature = state["catalog"][3020066]["text"]
        if signature == message:
            require(state["titles"][10020301] == "似乎收到了某个情报商的私信…"
                    and state["descriptions"][10020301] == digest("似乎收到了来自某个情报商的信息，查看一下吧。")
                    and v in record["different_text"], "未找到与消息提示一致的历史目标")
            groups["message"].append(v)
        else:
            require(signature == morning and state["descriptions"][10020301] == digest(quest["description"])
                    and 10020301 not in state["titles"] and v in record["matching_registration_and_text"],
                    "早晨独白与目标的同步改词不符")
            groups["morning"].append(v)
        require(state["tasks"][10020301][1] == [10020307] and state["tasks"][10020307][1] == [10020303]
                and state["tasks"][10020303][1] == [10020283], "两个寻找家人的目标顺序变化")
    require(groups["message"] == ["1.1", "1.3"], "消息提示的版本范围变化")
    return dict(wording=groups, later_step=10020283, exact_description=True)


def _actor_line(key, side, proof, rows, quest, snapshots):
    marks, _ = _reachable(proof, side)
    actor = proof.get("city_actor", {})
    if key == 10020232:
        at = ((0, 0), (0, 1), (0, 2), (2, 1), (4, 3), (5, 2), (5, 4))
        require(marks["enter", 201001] == [[0, 0]] and marks["look", 201001] == [[0, 1]]
                and [2, 1] in marks["speaker", 201001] and marks["exit", 10210] == [[5, 4]]
                and "晋升" in rows[0]["text"] and "一批废弃建材物料" in rows[6]["text"]
                and rows[6]["_address"] == (2, 1) and rows[6]["speaker"] == "「牧羊人」"
                and any(r["_address"] == (4, 3) and "接了" in r["text"] for r in rows)
                and rows[-1]["_address"] == (5, 2) and "咖啡" in rows[-1]["text"], "建材委托的交谈内容不符")
        result = dict(object=201001, offer=[2, 1], answer=[4, 3], departure=[5, 2])
    elif key == 10020301:
        at = ((0, 0), (0, 1), (0, 2))
        tag = 201024 if side == "F" else 201025
        require(marks["enter", tag] == [[0, 0]] and marks["speaker", tag] == [[0, 2]]
                and len(rows) == 2 and rows[1]["_address"] == (0, 2)
                and rows[1]["text"] == "（" + clean_text(quest["description"], side).text + "）"
                and all(s["actors"][tag][1] == "Workshop_NPCPos_ARole_Quest10020151" for s in snapshots.values()),
                "早晨独白的角色、站位或目标不符")
        result = dict(object=tag, description=[0, 2], position_names_other_step=10020151)
    elif key == 10020187:
        at = ((0, 0), (0, 1), (0, 2), (0, 4))
        require(actor["object"] == 2191 and marks["look", 2191] == [[0, 1]]
                and rows[2]["_address"] == (0, 4) and "调律" in rows[2]["text"] and rows[2]["speaker"] == "埃珐"
                and all(s["actors"][2004][0] == s["actors"][2191][0] == 100172151
                        and s["actors"][2004][1] != s["actors"][2191][1] for s in snapshots.values()),
                "调律邀请的角色与站位冲突有变")
        result = dict(object=2191, position_conflict=True, invitation=[0, 4])
    else:
        at = ((0, 2), (0, 3))
        lead = 2021 if side == "F" else 2011
        require(actor["object"] == 0 and rows[0]["_address"] == (0, 2), "旧目录独白存在未识别的任务对象")
        if key == 10021135:
            require(actor["speaker"] != lead and actor["speaker"] in (2011, 2021)
                    and "斯科特哨站" in rows[0]["text"] and rows[1]["text"] == "接受了对空部的任务"
                    and rows[1]["_address"] == rows[2]["_address"] == (0, 3)
                    and all(s["tasks"][key][0] == [10021134] for s in snapshots.values()),
                    "对空部任务的回家对话不符")
        else:
            require(key == 10021141 and actor["speaker"] == lead and "式舆防卫战" in rows[0]["text"]
                    and "军官" in rows[1]["text"], "式舆防卫战的独白内容不符")
        result = dict(speaker=actor["speaker"], object=None)
    result["mandatory_nodes"] = _required_sequence(proof, side, at)
    return result


def check_older(index, quests, snapshots, rules, row, record, routes):
    key = row["step"]
    item = index.media[record["media"]]
    require(catalog_chapter(item) == item["catalog_chapter"] == "Chapter02" and item["registry_only"],
            "旧目录路径与对照的演出不符")
    facts = dict(chapter="Chapter02", routes={}, trigger_verified=False)
    if key == 10020232:
        facts.update(_commission(index, row, record, snapshots, rules))
        require("一批废弃建材物料" in quests[10010201]["description"], "委托要求变化")
    elif key == 10020301:
        facts.update(_edits(quests[key], snapshots, record))
    elif key == 10020187:
        require(row["city_targets"] == [1003] and index.steps[10020255]["city_targets"] == [2191]
                and index.steps[10020186]["city_targets"] == index.steps[10020188]["city_targets"] == [2004],
                "调律邀请与主城对象归属变化")
        facts.update(other_step=10020255, adjacent_tags=[2004])
    for side in SIDES:
        proof = item["dialogue"][item["assets"][side]]
        rows = reading(item, routes[side], side)
        facts["routes"][side] = _actor_line(key, side, proof, rows, quests[key], snapshots)
    return facts


def join_points(tasks, snapshots, rules):
    """Report the full inbound set. An array alone has no AND/OR or time semantics."""
    junctions = defaultdict(list)
    for v, state in snapshots.items():
        for key, (before, *_) in state["tasks"].items():
            if len(before) < 2:
                continue
            require(all(p in tasks and key in state["tasks"][p][1] for p in before), "汇合步骤缺少前置")
            sources = []
            for p in before:
                expr = state["tasks"][p][3]
                levels = [rules[i]["value"] for i in condition_ids(expr) if rules[i]["kind"] == 3007]
                sources.append(dict(step=p, completion=expr, levels=levels))
            data = junctions[key]
            if data and data[-1]["sources"] == sources:
                data[-1]["versions"].append(v)
            else:
                data.append(dict(versions=[v], sources=sources, source_order_verified=False, trigger_verified=False))
    for key, variants in junctions.items():
        tasks[key].setdefault("playback", {})["joins"] = variants
