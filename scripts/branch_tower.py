"""Keep the board battle, direct level and alternate commissions in Chapter 03 distinct."""

from __future__ import annotations

from scripts.branch_assets import STAGE_CUES, token_for
from scripts.branch_history import BASELINE
from scripts.branch_level_checks import _hooks, _matches_area, _matches_battle
from zzz_story.playback.branch_levels import level_routes
from zzz_story.playback.city_route import require
from zzz_story.playback.field_order import BattleOrder
from zzz_story.playback.field_reading import battle_layers
from zzz_story.playback.legacy import groups


def _versions(index, levels, snapshots, source):
    missions, events, assets = levels
    board, = [r for r in source["board_checks"] if r["mission"] == 10010302]
    require(board["typed_links"] == [dict(event=10104001, hooks=[1030220])], "芭莱大厦棋盘战斗入口有变")
    variants = []
    for v, rows in missions.items():
        mission = rows[10010302]
        old = events[v][10104001]
        require(mission["map"] == 10302 and mission["floors"] == [dict(floor=1, entries=[1030201])]
                and old["level"] == 10104001 and old["before"] == [10300030] and old["after"] == [5030002, 10300040]
                and not _hooks(events[v][10104000]), "芭莱大厦棋盘地图或战前战后登记不同")
        if v in ("1.1", "1.2", "1.3"):
            require(not mission["group"] and not mission["stages"] and 5040301 not in events[v],
                    "早期芭莱大厦委托出现了战斗组")
            continue
        stage, = mission["stages"]
        battle = events[v][stage["event"]]
        paths = assets[v][battle["level"]]
        require(mission["group"] == 10010302 and stage["stage"] == 1 and stage["event"] == battle["level"] == 5040301
                and battle["before"] in ([5030001], [80000005, 5030001]) and battle["after"] == old["after"]
                and _matches_area(index, battle["level"], paths), "芭莱大厦关卡资源或演出列表有变")
        same = _matches_battle(index, stage["event"], battle, paths)
        require(same == (battle["before"][0] == 80000005), "当前关卡的战前列表或主图不同")
        config = dict(before=battle["before"], after=battle["after"], matches_current=same)
        if variants and variants[-1]["configuration"] == config:
            variants[-1]["versions"].append(v)
        else:
            variants.append(dict(versions=[v], configuration=config))
    require([g["versions"][0] for g in variants] == ["1.4", "2.0"], "芭莱大厦战前列表的版本变化不符")
    registration = {}
    for number in STAGE_CUES:
        token = token_for(number)
        item = index.media[token]
        fields = [item["type_id"], item["assets"]["M"], item["assets"]["F"]]
        samples = [v for v, s in snapshots.items() if number in s["scenes"]]
        require(not item["lines"] and BASELINE in samples
                and all(snapshots[v]["scenes"][number] == {"registration_only": fields} for v in samples),
                f"芭莱大厦无台词演出登记变化 {token}")
        registration[token] = dict(versions=samples, kind=item["kind"], assets=item["assets"])
    return dict(variants=variants, registration_only=registration, board=dict(
        event=10104001, before=[10300030], after=[5030002, 10300040], hooks=[1030220],
        typed_versions=board["typed_versions"], candidate_versions=board["versions"], trigger_verified=False,
    ))


def _checkpoint_writes(order, path):
    result = []
    for point in path[1:]:
        previous, witness = point["previous_area"], point["activation"]
        guard = order.guards[previous]
        write, activate = witness["write"], witness["path"][-1]
        edges = list(zip(witness["path"][:-1], witness["ports"], strict=True))
        require((write, "Out") in edges and activate not in guard.bypass(write, "Out"),
                "检查点存在不经过区域变量写入的入口")
        interactions = [n for n, port in edges if port == "OnInteract" and guard.graph.nodes[n]["kind"] == "LDAddInteract"
                        and write not in guard.bypass(n, port)]
        result.append(dict(previous_area=previous, area=point["area"], value=point["value"], write=write,
                           activate=activate, checkpoint=point["checkpoint"], required_interactions=interactions))
    require([(r["write"], r["activate"], r["required_interactions"]) for r in result]
            == [(54, 55, [50]), (163, 164, [91, 157])]
            and order.guards[504030102].after_finish(117, 163, "Finish"),
            "芭莱大厦的检查点写入、交互或最后一段演出发生变化")
    return result


def _calls(index, order, route):
    # Read ALL occurrences first, including timelines with zero lines. Their
    # completion ports can be the only link between two visible exchanges.
    batch = {p: {"facts": {"level": {}}} for occurrences in order.points.values() for p in occurrences}
    layers = battle_layers(order, batch)
    require(layers and all(len(group) == 1 for group in layers), "芭莱大厦关卡演出不再能按单线排列")
    points = [group[0] for group in layers]
    scenes = [s for b in route["blocks"] for s in b["scenes"]]
    require([p.media for p in points if index.media[p.media]["lines"]] == [s["media"] for s in scenes],
            "芭莱大厦关卡顺序与顺读正文不符")
    calls = []
    for point in points:
        previous = batch[point]["facts"]["level"]["predecessors"]
        require([r["media"] for r in previous] == [r["media"] for r in calls[-1:]], "关卡播放顺序缺少直接依据")
        row = dict(**point.reference(), predecessors=previous, kind=index.media[point.media]["kind"],
                   has_text=bool(index.media[point.media]["lines"]))
        if point.phase == "during":
            cue = order.cues[point.area, point.node]
            macro = cue.get("macro", {})
            row.update(triggers=cue.get("triggers", []), macro_interaction=macro.get("requires_interaction", False),
                       current_call_verified=True)
            if macro:
                row["macro"] = macro["name"]
                require(all(bool(w["interact"]) == row["macro_interaction"] for w in macro["witnesses"]),
                        "关卡对白的交互与宏路径不同")
        calls.append(row)
    require([r["node"] for r in calls if r["phase"] == "during"] == [11, 18, 33, 61, 84, 110, 117, 40]
            and [r["node"] for r in calls if r.get("macro_interaction")] == [11]
            and [(r["node"], t["node"]) for r in calls for t in r.get("triggers", ()) if t["port"] == "OnInteract"]
            == [(110, 91)], "关卡对白调用、时间轴或交互节点不同")
    visible = [r for r in calls if r["phase"] == "during" and r["has_text"]]
    require([(r["node"], r["area"], r["media"]) for r in visible[:-1]]
            == [(r["node"], r["area"], r["media"]) for r in route["level_calls"]], "主线关卡对白的节点不符")
    replay = [s["facts"]["battle_link"] for s in scenes if "replay" in s["facts"]]
    require(all(r["battles"] == [5040301] and r["tasks"] == [10020305] and r["missions"] == [10010302] for r in replay)
            and [r["sides"] for r in replay] == [["before"], ["during"], ["after"], ["after"]]
            and all(visible[-1][k] == replay[1]["level_cue"][k] for k in ("area", "node", "triggers")),
            "《危楼初探》的战前、区域内或战后位置不符")
    return calls


def investigation(index, route, replay, levels, snapshots, source):
    rows = list(level_routes(index, 10020305))
    require(len(rows) == 1 and rows[0]["completion"] and rows[0]["completion"]["id"] == 1040140048
            and (rows[0]["mission"], rows[0]["event"], rows[0]["level"]) == (10010302, 5040301, 5040301),
            "调查委托的完成条件或唯一关卡入口有变")
    record = rows[0]
    battle, = groups(index.legacy, record["mission"])
    order = BattleOrder(index.legacy, battle)
    require(order.areas == [r["area"] for r in record["path"]] == [504030101, 504030102, 504030103]
            and record["separate"] == [504030104, 504030105, 504030106], "主路线混入了独立关卡区域")
    return dict(
        replay=replay, mission=record["mission"], level=record["level"], event=record["event"],
        variable=record["variable"], areas=order.areas, separate=record["separate"],
        writes=_checkpoint_writes(order, record["path"]), calls=_calls(index, order, route),
        **_versions(index, levels, snapshots, source),
        scope="level_only", order_verified=True, trigger_verified=False, historical_call_verified=False,
        runtime_status_write_verified=False,
    )
