"""Link verified current calls and transition choices to historical configurations.

Only a current program may establish a call. A matching text key, target or
destination remains an independent comparison, even on a linear task path.
"""

from __future__ import annotations

from math import dist

from scripts.branch_assets import SIDES, transition_record
from scripts.branch_history import BASELINE
from scripts.branch_license import night_choice
from zzz_story.playback.city_effects import actions_for
from zzz_story.playback.city_route import require
from zzz_story.playback.city_timeline import task_city
from zzz_story.playback.dialogue_graph import control_graph, reverse_order

# The active paths and the negative branches are re-read from the script.
# Pin addresses to prevent a different call on the same transition ID from
# inheriting the interpretation.
_REDIRECTS = {
    3020001: (1004, (2, 1), "TalkChoosen"),
    3010070: (10162, (1, 3), "TimeGroup"),
    30100119: (1025, (4, 3), None),
    30100161: (1032, (1, 4), "TimeGroup"),
    3020063: (10210, (5, 4), None),
    30200025: (1020, (1, 1), "TimeGroup"),
    30200026: (10222, (1, 6), "TimeGroup"),
    30200027: (1020, (1, 1), "TimeGroup"),
    30200031: (1020, (1, 1), "TimeGroup"),
    30200032: (10142, (1, 1), "TimeGroup"),
    30200040: (10225, (1, 3), None),
    30200050: (10228, (3, 2), "FinishTask"),
    3019050: (10228, (2, 2), "FinishTask"),
    30205039: (10292, (2, 3), "TalkChoosen2"),
    30205092: (10323, (2, 8), "TalkChoosen"),
    30205095: (10325, (2, 3), None),
}
_ITEMS = {30200301: [0, 4], 30100312: [0, 5]}


def _to_exit(links, start, end):
    """Follow only forced successors, stopping at any unresolved choice."""
    path = []
    at = start
    while at not in path:
        path.append(at)
        if at == end:
            return [list(x) for x in path]
        if len(links[at]) != 1:
            break
        at = links[at][0]
    raise ValueError("局部变量写入后不能唯一到达转场节点")


def _outcomes(writes, variable, links, nodes):
    require(len(writes) == 2 and all(w["name"] == variable for w in writes)
            and {w["value"] for w in writes} == {0, 1}, "应有互斥的两条局部写入")
    zero, one = sorted(writes, key=lambda e: e["value"])
    if variable in ("TalkChoosen1", "TalkChoosen2"):
        require(one["at"] == [2, 1] and zero["at"] == [3, 0] and links[3, 0] == [(3, 1)]
                and nodes[3, 1] == {"say": []} and not links[3, 1]
                and nodes[1, 0] == {"confirm": [[2, 0], [3, 0]]}
                and one["paths"] == [[dict(at=[0, 3], branch=0), dict(at=[1, 0], branch=0)]]
                and zero["paths"] == [
                    [dict(at=[0, 3], branch=0), dict(at=[1, 0], branch=1)], [dict(at=[0, 3], branch=1)],
                ], "去分署的确认分支不符")
    else:
        require(not links[tuple(zero["at"])], "离开后仍有操作")
    return one, zero


def _redirect(number, proof, side, effects):
    writes = [e for e in effects if e["kind"] == "write"]
    nodes, links = control_graph(proof["sections"], side)
    exits = [e for e in effects if e["kind"] == "exit"]
    if number == 30205002:
        one, zero = _outcomes(writes, "TalkChoosen1", links, nodes)
        require(not exits and links[2, 1] == [(2, 2)] and nodes[2, 2] == {"say": []} and not links[2, 2],
                "当天出发不应请求过夜转场")
        return dict(kind="choice", local_variable="TalkChoosen1", confirmation=[[1, 0]],
                    when=one["when"], otherwise=zero["when"], quest_write_verified=False,
                    branches=[{k: w[k] for k in ("at", "value", "paths", "when")} for w in (one, zero)])
    expected, address, variable = _REDIRECTS[number]
    require(len(exits) == 1 and exits[0]["transition"] == expected and exits[0]["at"] == list(address),
            "对照场景的转场调用发生变化")
    event = exits[0]
    require(address in reverse_order(links), "转场节点不可达")
    if number == 30205092:
        require(links[address] == [(2, 9)] and nodes[2, 9] == {"sync": 1025002}
                and not links[2, 9], "睡醒后的私信同步位置改变")
    else:
        require(not links[address], "转场节点后出现未核对的操作")
    result = dict(kind="transition", transition=expected, at=event["at"], conditional=event["conditional"])
    if not variable:
        require(not writes and event["conditional"] is False, "转场前出现新分支")
        return result
    one, zero = _outcomes(writes, variable, links, nodes)
    require(event["conditional"] is True and event["paths"] == one["paths"]
            and event["otherwise"] == zero["when"] and event["when"] == one["when"], "退出选项与继续选项没有分开")
    path = _to_exit(links, tuple(one["at"]), address)
    result.update(
        when=event["when"], otherwise=event["otherwise"], local_variable=variable,
        branches=[{k: w[k] for k in ("at", "value", "paths", "when")} for w in (one, zero)],
        write_to_exit=path, quest_write_verified=False,
    )
    if number == 30205039:
        result["confirmation"] = [[1, 0]]
    if number == 3020001:
        require(nodes[1, 0] == {"confirm": [[2, 0], [3, 0]]}
                and one["at"] == [2, 0] and zero["at"] == [3, 0]
                and one["paths"] == [[dict(at=[0, 3], branch=0), dict(at=[1, 0], branch=0)]]
                and zero["paths"] == [
                    [dict(at=[0, 3], branch=0), dict(at=[1, 0], branch=1)], [dict(at=[0, 3], branch=1)],
                ], "跨章交谈的确认与取消路径不符")
        result["confirmation"] = [[1, 0]]
    if variable == "FinishTask":
        confirm = [list(a) for a in reverse_order(links) if "confirm" in nodes[a]]
        require(confirm == ([[2, 0]] if number == 30200050 else []), "进货的二次确认发生变化")
        result["confirmation"] = confirm
    if number == 30205092:
        messages = [e for e in effects if e["kind"] == "message"]
        require(len(messages) == 1 and messages[0]["group"] == 1025002 and messages[0]["at"] in path,
                "夜间私信不在继续分支")
        result["message"] = dict(group=messages[0]["group"], at=messages[0]["at"], sync=[2, 9])
    return result


def effects_for(number, item, routes):
    if number not in _REDIRECTS and number not in _ITEMS and number not in (30205002, 30300047):
        return {}
    result = {}
    for side in SIDES:
        proof = item["dialogue"][item["assets"][side]]
        effects = list(actions_for(item, side, routes[side]))
        if number == 30300047:
            result[side] = night_choice(proof, side, effects)
        elif number in _ITEMS:
            items = [e for e in effects if e["kind"] == "item"]
            require(len(items) == 1 and items[0]["item"] == 4000009 and items[0]["at"] == _ITEMS[number]
                    and items[0]["conditional"] is False and items[0]["attachment"]["title"] == "染着花香的卡片",
                    "卡片的展示位置或物品不符")
            result[side] = dict(kind="item", item=4000009, title=items[0]["attachment"]["title"], at=items[0]["at"])
        else:
            result[side] = _redirect(number, proof, side, effects)
    return result


def _point(index, key):
    items = index.steps[key]["city_objective"]["objects"]
    require(len(items) == 2 and items[0]["position"] == items[1]["position"]
            and items[0]["location"] == items[1]["location"], "双视角的商议站位不同")
    return items[0]


def _distances(index, landing):
    require(landing["enabled"] and landing["position"] == "Workshop_PlayerPos_ChapterTGS_04",
            "次日落点没有启用")
    point = landing["location"]
    result = []
    for key in (10020250, 10020253):
        obj = _point(index, key)
        other = obj["location"]
        require(all(point[f] == other[f] for f in ("area", "section")), "不同场景的坐标不可比较")
        result.append(dict(step=key, position=obj["position"], distance=round(dist(point["xyz"], other["xyz"]), 3)))
    require(result[0]["distance"] > 4 and result[1]["distance"] < 1, "商议站位与次日落点的相对距离变化")
    return result


def transition_facts(index, snapshots):
    """A named but disabled spawn provides no movement evidence."""
    settings = index.diagnostics.get("city_objectives", {}).get("transitions")
    if not settings:
        return {}
    current = {r["id"]: r for r in settings}
    require(len(current) == len(settings), "转场编号重复")
    result = {}
    for number, expected in snapshots[BASELINE]["transitions"].items():
        if number not in current:
            # Earlier projections only missed requests found exclusively in catalog chats.
            callers = [item for item in index.media.values() if item.get("kind") == "Chat"
                       and any(mark[2:] == ["exit", number] for script in item.get("dialogue", {}).values()
                               for mark in script.get("city_marks", ()))]
            require(expected == [False, ""] and callers and all(c.get("catalog_chapter") and not c.get("scenes")
                                                               for c in callers), f"当前语料缺少转场 {number}")
            continue
        row = current[number]
        tip = row.get("loading", {})
        signature = transition_record(row["enabled"], row["position"], tip.get("tip"),
                                      tip.get("source_key"), tip.get("text"))
        require(signature == expected, f"转场与历史基线不符 {number}")
        groups = []
        for version, state in snapshots.items():
            if number not in state["transitions"]:
                continue
            enabled, position, *page = state["transitions"][number]
            fields = dict(enabled=enabled, position=position)
            if page:
                fields.update(tip=page[0], source_key=page[1], text_sha256=page[2])
            if groups and groups[-1]["configuration"] == fields:
                groups[-1]["versions"].append(version)
            else:
                groups.append(dict(versions=[version], configuration=fields))
        result[number] = dict(current=row, variants=groups, trigger_verified=False)
        if number == 10228:
            result[number]["current_positions"] = _distances(index, row)
    return result


def city_call(index, key, recorded, snapshots, rules):
    """Require the task, game mode and compiled program to agree independently."""
    flows = task_city(index, key)
    require(len(flows) == len(recorded) == 1, "旧版主城任务有多张运行图")
    call = flows[0]
    for name in ("flow", "graph", "hall", "script", "condition", "completion_matches", "order", "precedes"):
        require(recorded[0][name] == call[name], "主城调用摘要与运行图不符")
    graph = call["graph"]
    rule = rules[call["condition"]]
    require(key == 4070206 and graph == call["hall"] == 407024 and call["completion_matches"]
            and rule["kind"] == 3311 and rule["arguments"] == f"hall_game_id:{graph}"
            and call["precedes"] == [[38, 18]] and call["order"] == "linear", "寻找塞蕾娜的玩法或完成条件不符")
    samples = []
    for version, state in snapshots.items():
        if key not in state["tasks"]:
            continue
        require(state["graphs"].get(graph) == ["", "", [key], [106], call["script"]]
                and state["modes"].get(graph) == [[106], [graph]]
                and state["tasks"][key][3] == str(rule["id"]), "历史主城运行图、区域或玩法不符")
        samples.append(version)
    flow = index.flows[call["flow"]]
    path = next(p for p in flow["paths"] if p["nodes"] == [21, 26, 3, 38, 30, 13, 11, 18] and not p["opaque"])
    gate = next(n["navigation"]["gate"] for n in flow["nodes"] if n["id"] == 30)
    program = {row[0]: row for row in flow["city_navigation"]["program"]["nodes"]}
    require(
        samples and [edge[1] for edge in path["edges"]][1:5] == ["OnEntityReady", "FlowOut", "OnFinish", "OnTrigger"]
        and gate == dict(type="distance", op="lt", tests=[dict(
            node=36, point="Main_Chapter070_Port_NPCPos_600702005", radius=4.0, axis="XZDistance",
        )])
        and [1851, "OnFinish", 2201] in program[18][3] and program[22][1] == "ExitNode"
        and [(c["node"], c["calls"]) for c in call["calls"]] == [
            (38, ["ongoing:110701044"]), (18, ["ongoing:110701018"]),
        ]
        and [(c["node"], c["media"]) for c in recorded[0]["calls"]]
        == [(c["node"], c["calls"]) for c in call["calls"]]
        and call["calls"][0]["staging"] == [dict(node=26, kind="CreateMainCityNpc", port="OnEntityReady", npc=600702005)],
        "当前主城图的出场、距离或结束回调不符",
    )
    return dict(
        flow=call["flow"], graph=graph, mode=call["hall"], script=call["script"], condition=rule["id"],
        script_source=flow["script_source"], path=path, gate=gate, on_finish_exit=[18, 22],
        staging=call["calls"][0]["staging"], matching_configuration=samples,
        current_call_verified=True, historical_call_verified=False, trigger_verified=False,
    )


def battle_calls(key, battle, snapshots, rules):
    mission = battle["mission"]
    term = rules[battle["condition"]]
    require(term["kind"] == 3010 and term["arguments"] == f"ID:{mission}|State:3" and battle["ordered"],
            "搜救委托的完成检查或关卡内顺序变化")
    samples = []
    for version, state in snapshots.items():
        if key not in state["tasks"]:
            continue
        row = state["tasks"][key]
        if row[3] == str(term["id"]) and row[4] == [mission]:
            samples.append(version)
    require(samples, "找不到历史任务中相同的委托完成检查")
    calls = []
    for scene in battle["scenes"]:
        level = scene["facts"]["level"]
        require(level["step"] == key and level["condition"] == term["id"] and level["mission"] == mission
                and level["event"] == battle["event"] and level["media"] == scene["media"], "关卡绑定不符")
        # RequiredPorts only retains unavoidable triggers since the last
        # exchange. A macro may independently require a second interaction.
        gates = [t for t in level["triggers"] if t["kind"] == "LDAddInteract"]
        edges = set(zip(level["path"][:-1], level["ports"], strict=True))
        require(all(t["port"] == "OnInteract" and (t["node"], t["port"]) in edges for t in gates),
                "交互回调不在演出的控制路径上")
        macro = bool(level.get("macro", {}).get("requires_interaction"))
        before = level["predecessors"]
        require([p["media"] for p in before] == [c["media"] for c in calls[-1:]],
                "搜救对白与前一段的顺序依据不符")
        calls.append(dict(area=level["area"], node=level["node"], media=scene["media"],
                          interaction=macro or bool(gates), macro_interaction=macro,
                          interaction_gates=gates, predecessors=before))
    return dict(mission=mission, event=battle["event"], condition=term["id"], state=3, calls=calls,
                matching_city_condition=samples, current_call_verified=True,
                historical_call_verified=False, trigger_verified=False)
