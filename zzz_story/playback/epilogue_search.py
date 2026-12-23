"""Trace the two independent Serena search programs, including non-dialogue arms."""

from __future__ import annotations

from .city_navigation import check_navigation
from .city_route import require
from .city_timeline import task_city
from .wiring import Pins


def _search_graph(index, step):
    paths = {v["flow"] for v in index.steps[step]["city_events"]}
    (name,) = paths
    flow = index.flows[name]
    check_navigation(flow)
    program = flow["city_navigation"]["program"]
    require(not program["extended"] and not flow["cycles"] and not flow["truncated"], "寻找脚本存在未跟踪路径")
    (details,) = task_city(index, step)
    return Pins(program), {c["node"]: c for c in details["calls"]}


def _spawn(p, node, actors):
    tag = p.value(node, "NpcTag")
    actor = actors[tag]
    transform = p.source(node, "BornPos", "GetNpcTransform", "Position")
    require(
        p.kinds[node] == "CreateMainCityNpc"
        and transform is not None
        and transform == p.source(node, "BornFaceAngle", "GetNpcTransform", "FaceAngle")
        and p.value(transform, "NpcTransformKey") == actor["position"],
        "寻找时的生成对象与位置不符",
    )
    return tag


def _movement(p, node):
    transform = p.source(node, "TargetPos", "GetNpcTransform", "Position")
    point = p.value(transform, "NpcTransformKey")
    require(
        p.kinds[node] == "MoveTo"
        and p.source(node, "Entity", "GetLocalAvatar", "Entity") is not None
        and transform is not None
        and transform == p.source(node, "TargetFaceAngle", "GetNpcTransform", "FaceAngle")
        and point,
        "移动目标或朝向不符",
    )
    return point


def _fork(p, node, speech, move):
    require(
        p.kinds[node] == "SequenceNode"
        and len(p.outgoing[node]) == 2
        and p.target(node, "Then_0") == speech
        and p.target(node, "Then_1") == move
        and p.kinds[speech] == "ShowOngoing",
        "寻找对白和移动未分开启动",
    )
    return dict(node=node, speech=speech, move=move, point=_movement(p, move))


def _marker(p, node, actor):
    require(
        p.kinds[node] == "SetOverrideTrackQuest"
        and p.literal(node, "Active") is True
        and p.value(node, "NpcTag") == actor["tag"]
        and p.value(node, "NpcTransformKey") == actor["position"],
        "寻找标记没有指向生成对象",
    )


def _primary(index, actors):
    p, cues = _search_graph(index, 4070205)
    result = []
    for spawn, marker, prior, fork, speech, move, follow in (
        (15, 20, 19, 33, 35, 30, 59),
        (96, 60, 59, 78, 73, 71, 70),
    ):
        tag = _spawn(p, spawn, actors)
        _marker(p, marker, actors[tag])
        parallel = _fork(p, fork, speech, move)
        fast, walking = cues[speech]["approaches"]
        distance, height = walking[-1]["tests"]
        require(
            p.target(prior, "OnFinish") == marker
            and len(fast) == len(walking) == 2
            and fast[0]["node"] == walking[0]["node"]
            and fast[0]["port"] == "OnTrue"
            and walking[0]["port"] == "OnFalse"
            and fast[0]["op"] == "lt"
            and fast[1]["port"] == "OnSetFinish"
            and walking[-1]["port"] == "OnTrigger"
            and walking[-1]["op"] == "lt"
            and distance["axis"] == "XZDistance"
            and distance["point"] == actors[tag]["position"]
            and height["axis"] == "HeightDistance"
            and height["point"] == parallel["point"]
            and cues[follow]["after"]["node"] == speech
            and cues[follow]["after"]["port"] == "OnFinish",
            "寻找目标的两条路径或接话条件不符",
        )
        result.append(
            dict(
                tag=tag,
                marker=marker,
                parallel=parallel,
                approaches=[fast, walking],
                first=cues[speech]["calls"][0],
                reply=cues[follow]["calls"][0],
            )
        )
    require(
        [r["tag"] for r in result] == [600702004, 600702005]
        and cues[70].get("script_exit", {}).get("port") == "OnFinish",
        "两处寻找目标或末句出口不符",
    )
    return result


def _other(index, actors, second):
    p, cues = _search_graph(index, 4070206)
    tag = _spawn(p, 26, actors)
    _marker(p, 3, actors[tag])
    parallel = _fork(p, 11, 18, 17)
    source = p.source(40, "Condition", "CheckCameraFocusEntity", "Result")
    find = p.source(source, "Entity", "FindEntityByTag", "Entity")
    ghost = _spawn(p, 41, actors)
    actual = {k: p.literal(source, k) for k in ("CheckDis", "CheckCameraAngle", "CheckEntityForwardAngle")}
    (test,) = cues[18]["approaches"][0][0]["tests"]
    require(
        tag == second["tag"]
        and test["point"] == actors[tag]["position"]
        and test["axis"] == "XZDistance"
        and parallel["point"] == second["parallel"]["point"]
        and cues[18]["calls"] == [second["first"]]
        and p.value(find, "NpcTag") == tag
        and actual == dict(CheckDis=20.0, CheckCameraAngle=45.0, CheckEntityForwardAngle=45.0)
        and ghost == 600702015
        and actors[ghost]["name"] == "塞蕾娜",
        "独立寻找条件或塞蕾娜对象变化",
    )
    # The end of the dialogue can exit the program. The other arm does not
    # have to reach its camera check first. No unconditional spawn is inferred.
    wires = (
        (21, "FlowOut", 26),
        (26, "OnEntityReady", 3),
        (3, "FlowOut", 38),
        (38, "OnFinish", 30),
        (30, "OnTrigger", 13),
        (13, "FlowOut", 11),
        (18, "OnFinish", 22),
        (17, "OnFinish", 40),
        (40, "OnTrigger", 41),
    )
    require(
        all(p.target(a, label) == b and len(p.outgoing[a]) == 1 for a, label, b in wires)
        and p.kinds[21] == "OnStartNode"
        and p.kinds[22] == "ExitNode"
        and p.kinds[40] == "ConditionTrigger"
        and sum(v == "OnStartNode" for v in p.kinds.values()) == 1,
        "寻找脚本的镜头分支或对话出口不符",
    )
    return dict(
        step=4070206,
        target=tag,
        shared=second["first"],
        marker=3,
        threshold=test,
        parallel=parallel,
        exit=22,
        camera=dict(node=source, check=40, target=tag, parameters=actual, spawn=41, actor=ghost),
    )


def search_paths(index):
    actors = {v["tag"]: v for v in index.diagnostics["city_objectives"]["graph_actors"]}
    main = _primary(index, actors)
    return dict(step=4070205, stops=main, separate=_other(index, actors, main[1]))
