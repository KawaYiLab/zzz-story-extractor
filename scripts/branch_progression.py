"""Chapter boundaries, merged objectives and version-specific side branches."""

from __future__ import annotations

from scripts.branch_contact_history import TRIAL, VISIT
from scripts.branch_history import BASELINE, condition_ids, digest
from scripts.branch_state_checks import _versions
from zzz_story.playback.city_route import require
from zzz_story.playback.legacy_city import _reachable
from zzz_story.playback.voice import reading


def family_choice(index, row, record, routes, locations, snapshots):
    """Check the two actor assignments and all outcomes, without treating a
    shared theme with the next chapter's opening as a direct script link.
    """
    token = record["media"]
    item = index.media[token]
    chapter, page, anchor, location = locations[token]
    require(chapter == "Chapter02" and page == "Chapter02-unplaced" and location["media"] == token
            and location["mode"] == "dialogue" and location["sequence_status"] == "unplaced",
            "第二章的交谈已不在待定位目录")
    for state in snapshots.values():
        require(state["tasks"][10020202][:2] == [[10020203], []] and state["transitions"][1004] == [False, ""],
                "幕间末步有新的连接或转场")
    require(row["city_targets"] == [2248, 2249] and row["parent"] == 100301001
            and not index.steps[10020204]["city_path"]["previous"], "幕间和第二章的交接发生变化")
    result = dict(chapter=chapter, page=page, anchor=anchor, routes={}, trigger_verified=False)
    for side, target in (("F", 2249), ("M", 2248)):
        proof = item["dialogue"][item["assets"][side]]
        found, required = _reachable(proof, side)
        actor = proof["city_actor"]
        lines = reading(item, routes[side], side)
        obj, = [o for o in row["objects"] if o["tag"] == target]
        require(index.legacy[f"object:{target}"]["owners"] == [10020202]
                and actor["object"] == target and actor["source_key"] == lines[0]["source_key"]
                and actor["speech"] == 2 and lines[0]["_address"] == (0, 2) and lines[0]["speaker"] == obj["name"]
                and found["enter", target] == [[0, 0]] and found["look", target] == [[0, 1]]
                and required == {("enter", target), ("look", target)} and found["exit", 1004] == [[2, 1]]
                and location["routes"][side] == [r["line_id"] for r in lines],
                "第二章开场对白与任务对象或选项不符")
        result["routes"][side] = dict(object=target, name=obj["name"], position=obj["position"],
                                      enter=[0, 0], look=[0, 1], speech=[0, 2])
    return result


def _time_controls(tasks, snapshots, rules):
    """Follow a short reciprocal prefix, stopping before any merge. A
    repeated period condition across tasks does not order the tasks.
    """
    periods = {}
    for version, state in snapshots.items():
        for key, row in state["tasks"].items():
            terms = condition_ids(row[3])
            if len(terms) != 1 or rules[terms[0]]["kind"] != 3212:
                continue
            rule = rules[terms[0]]
            require(rule["arguments"] == "Week:0|TimePeriod:4" and rule["value"] == 1 and rule["mode"] == 2
                    and state["periods"][4]["label"] == "凌晨", "主城时段含义发生变化")
            prefix = [key]
            while len(prefix) < 3:
                next_steps = state["tasks"][prefix[-1]][1]
                if len(next_steps) != 1:
                    break
                other = next_steps[0]
                if (other in prefix or other not in state["tasks"] or state["tasks"][other][0] != [prefix[-1]]
                        or tasks[other]["parent"] != tasks[key]["parent"]):
                    break
                prefix.append(other)
            require(len(prefix) == 3, "凌晨目标的后续任务发生变化")
            item = periods.setdefault(key, dict(step=key, condition=terms[0], prefix=prefix, versions=[],
                                                period=4, name="凌晨", trigger_verified=False))
            require(item["prefix"] == prefix and item["condition"] == terms[0], "同一时段的后续任务发生变化")
            item["versions"].append(version)
    require(len(periods) == 8 and rules[30070001]["kind"] == 3007 and rules[30070001]["value"] == 1,
            "时段任务的范围或替代条件变化")
    for key, item in periods.items():
        require(item["versions"] == list(snapshots)[:-1]
                and snapshots[BASELINE]["tasks"][key][3] == "30070001", "凌晨目标的检查版本变化")
        for offset, other in enumerate(item["prefix"]):
            tasks[other]["playback"].setdefault("time_paths", []).append(dict(start=key, offset=offset))
    return list(periods.values())


def _verify_path(index, quests, snapshots, steps, parent):
    for row in steps:
        key = row["step"]
        step = index.steps[key]
        require(step["parent"] == parent and all(row[k] == step["city_path"][k] == quests[key][k]
                                                  for k in ("previous", "next"))
                and all(step[k]["expression"] == row[k] for k in ("activation", "completion")),
                "独立任务路径与当前主城配置不同")
        for v, state in snapshots.items():
            if key not in state["catalog"]:
                require(v in ("1.1", "1.3") and parent == 13990021, "独立任务缺少版本登记")
                continue
            obj = state["catalog"][key]
            require(obj["parent"] == parent and digest(quests[key]["target"].strip()) == obj["target"]
                    and (v != BASELINE or obj["targets"] == step["city_targets"]), "独立任务与历史目标不同")


def _trial(index, quests, tasks, snapshots, checks, versions):
    tracks = checks["trial"]
    current = _versions(tracks, "独立晋升", versions)
    _verify_path(index, quests, snapshots, current["steps"], 13990021)
    history = []
    for group in tracks:
        if not group["data"]:
            require(group["versions"] == ["1.1", "1.2", "1.3"], "独立晋升任务的首次登记发生变化")
            continue
        opening, talk, battle = group["data"]["steps"]
        gates = opening["gates"]
        require(gates["30070030"] == [3007, "", 30, 2] and gates["1281490001"] == [3149, "", 2, 2]
                and talk["gates"]["1060149905"] == [3014, "ID:19900102|State:0", 1, 2]
                and battle["gates"]["1060149902"] == [3014, "ID:19900102|State:2", 1, 2],
                "独立晋升任务的等级或状态变化")
        history.append(dict(versions=group["versions"], activation=opening["activation"]))
    require([r["activation"] for r in history] == ["30070030&1181690002&1281490001&1040140025",
                                                   "30070030&1281490001&1040140025", "30070030&1281490001"]
            and [r["versions"][0] for r in history] == ["1.4", "2.0", "2.5"], "独立晋升任务前置条件变化")
    has_device = []
    for version, state in snapshots.items():
        old = version in ("1.1", "1.3")
        require(state["tasks"][10020307][5] == (19900102 if old else None)
                and state["tasks"][10020303][3:5] == [("1040140225" if old else "30070001"), [19900102]],
                "原幕间的同名面谈或试炼任务变化")
        if old:
            continue
        talk, end = (state["catalog"][k] for k in TRIAL[1:])
        require(talk["targets"] == [201001] and talk["mentioned"] == 19900102 and end["missions"] == [19900102]
                and end["targets"] in ([1002], []), "独立晋升任务没有同一面谈和委托登记")
        if end["targets"]:
            has_device.append(version)
    require(has_device == ["1.4", "1.7", "2.0"] and all(
        quests[a]["target"] == quests[b]["target"] and index.steps[a]["parent"] != index.steps[b]["parent"]
        for a, b in ((10020307, TRIAL[1]), (10020303, TRIAL[2]))
    ), "试炼目标不再同名或有相同父任务")
    tasks[10020307]["playback"]["other_trial"] = dict(
        steps=list(TRIAL), parent=13990021, mission=19900102, devices=has_device, history=history,
        meeting_object=201001, checks=[dict(group=90203, status=2), dict(state=0), dict(state=2)],
        trigger_verified=False,
    )


def _visit(index, quests, tasks, snapshots, checks, versions, outside, resources):
    current = _versions(checks["visit"], "安比邀约", versions)
    _verify_path(index, quests, snapshots, current["steps"], 10050062)
    visit = outside[4025207]["partner_visit"]
    memory = visit["memory"]
    require(visit["steps"] == list(VISIT) and visit["parent"] == 10050062 and visit["partner"] == 101011
            and memory["media"] == "perform:10040001" and memory["condition"]["step"] == VISIT[-1]
            and quests[4025208]["target"] == quests[VISIT[-1]]["target"] and not index.steps[4025208]["parent"]
            and all(s["tasks"][4025207][1] == [4025208, 4025209] for s in snapshots.values()),
            "安比邀约与两个同名步骤的归属不符")
    positions = []
    for key, tag in zip(VISIT, visit["objects"], strict=True):
        obj = snapshots[BASELINE]["actors"][tag]
        require(obj[0] == visit["npc"] == 100172041 and all(
            s["catalog"][key]["targets"] == [tag] and s["actors"][tag] == obj for s in snapshots.values()
        ), "安比在街边的任务对象变化")
        positions.append(dict(step=key, tag=tag, position=obj[1], pose=obj[2]))
    require(len({p["position"] for p in positions}) == 3, "安比的三个站位未能区分")
    for group in checks["contacts"]:
        entry = group["data"]["200014"]
        require(entry["references"] == entry["companion"] == [10050062]
                and entry["contact"] == group["data"]["1025002"]["contact"] == 10001,
                "安比两组私信的联系人或委托目标不一致")
    covered = [v for g in checks["visit"] if g["data"]["agent"] == 101011 for v in g["versions"]]
    parallel = [v for g in checks["visit"] if g["data"].get("alternative") for v in g["versions"]]
    require(covered == versions[versions.index("1.4"):] and parallel == versions[versions.index("2.5"):]
            and resources[memory["media"]]["matching_registration_and_text"] == list(snapshots),
            "安比邀约表、回忆或另一条入口的登记变化")
    tasks[4025207]["playback"]["visit"] = dict(
        steps=positions, parent=10050062, invitation=4025206, first_state=1, parent_state=3,
        event_agent=covered, parallel=parallel, memory=memory, separate=[4025208, 4025209], trigger_verified=False,
    )


def attach_progression(index, quests, tasks, source, outside, snapshots, rules, resources):
    source["time_controls"] = _time_controls(tasks, snapshots, rules)
    checks = source["state_checks"]
    versions = list(source["snapshots"])
    _trial(index, quests, tasks, snapshots, checks, versions)
    _visit(index, quests, tasks, snapshots, checks, versions, outside, resources)
    require(all(g["data"]["1012001"]["checks"] == [[1140140014, 10020204, 3]] for g in checks["replays"])
            and all(g["data"]["10020204"]["parent"] == 100301001 for g in checks["parents"]),
            "第二章开启或回放条件变化")
    for version, state in snapshots.items():
        step = state["tasks"][10021162]
        if version == BASELINE:
            require(not step[1] and step[3] == "30070001" and state["tasks"][10021186][1:4] ==
                    [[10021163], "", "30070001"] and state["descriptions"][10021162] == state["descriptions"][10021186],
                    "挑战室新旧私信任务的关系变化")
        else:
            require(step[1] == [10021163] and step[3] == "1040610028" and 10021186 not in state["tasks"],
                    "挑战室早期前置或私信组变化")
