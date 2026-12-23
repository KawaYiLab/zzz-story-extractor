"""Check linear city tracks, interleaved segments and independent state/scene evidence."""

from __future__ import annotations

from math import dist

from ..sources.city_npcs import scene_prefix
from ..sources.gal_staging import backdrop_area
from ..sources.season_tasks import _state
from .city_cast import _speaker
from .city_effects import actions_for
from .city_timeline import task_city
from .city_travel import _adjacent
from .dialogue_graph import control_graph, reverse_order
from .gal_city import _speech
from .legacy import direct, linked_battles
from .legacy_city import _reachable
from .plan import gate
from .voice import reading


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def required_stages(proof, side, stages):
    """Every path must visit exactly one member of each stage, in order.

    A line repeated on two mutually exclusive branches can be mandatory
    even when neither copy alone is guaranteed. Never combine unreachable
    nodes, or two occurrences that can both play on a single path.
    """
    _, edges = control_graph(proof["sections"], side)
    marks = {}
    for stage, points in enumerate(stages):
        require(points, "缺少核对位置")
        for point in points:
            require(point not in marks and point[0] >= 0, "重复或无效的对白核对位置")
            marks[point] = stage
    sequence = {}
    for at in reverse_order(edges):
        tails = {sequence[n] for n in edges[at]}
        require(len(tails) <= 1, "存在绕开核对节点的对白分支")
        sequence[at] = ((marks[at],) if at in marks else ()) + next(iter(tails), ())
    require(marks.keys() <= sequence.keys() and sequence[0, 0] == tuple(range(len(stages))),
            "关键台词和转场顺序不符")


def verify_scene(item, routes, picks):
    """Check speaker occurrences and every path through the quoted moments on both sides."""
    result = {}
    for side, lead in (("F", "铃"), ("M", "哲")):
        script = item["dialogue"][item["assets"][side]]
        lines = reading(item, routes[side], side)
        points = []
        for j, speaker, word in picks:
            require(-len(lines) <= j < len(lines), "核对对白缺行")
            row = lines[j]
            s, n = row["_address"]
            if speaker:
                match = _speaker(item, routes[side], side, n, section=s, allow_zero=True)
                expected = {"lead": lead, "sibling": "哲" if side == "F" else "铃"}.get(speaker, speaker)
                require(match and match["name"] == expected, "核对发言人不符")
            require(word in row["text"] and not row.get("_choice"), "核对对白内容不符")
            points.append([(s, n)])
        required_stages(script, side, points)
        result[side] = [lines[j]["line_id"] for j, *_ in picks]
    return result


def state(step, field, target):
    match = _state(step[field], 3)
    require(match and match[0] == target, "任务状态条件变更")
    return {"condition": match[1], "quest": target, "state": 3}


def track(index, start, end):
    keys = [start]
    while keys[-1] != end:
        after = _adjacent(index.steps, keys[-1])
        require(after and after not in keys, "双向任务链不完整或有分歧")
        keys.append(after)
    require(
        not index.steps[start]["city_path"]["previous"] and not index.steps[end]["city_path"]["next"],
        "任务链边界不符",
    )
    return keys


def runtime(index, members):
    graphs = []
    for row in index.diagnostics["city_objectives"]["graphs"]:
        key = row["task"]
        if key not in members:
            continue
        flows = [f for f in task_city(index, key) if f["graph"] == row["id"] and f["script"] == row["script"]]
        require(len(flows) == 1 and not row["override"], "主城运行图绑定不唯一")
        flow = flows[0]
        calls = [
            dict(
                node=c["node"],
                media=token,
                **({"exit": c["script_exit"]} if c.get("script_exit") else {}),
            )
            for c in flow["calls"]
            for token in c["calls"]
        ]
        graphs.append(
            {
                **row,
                "calls": calls,
                "precedes": flow["precedes"],
                "completion_matches": flow["completion_matches"],
            }
        )
    return graphs


def commission(index, before, key):
    """A slot-19 reference, a Journey jump, and the actual mission completion are separate facts."""
    a, b = index.steps[before], index.steps[key]
    require(_adjacent(index.steps, before) == key, "委托前后步骤不相邻")
    links = [r for r in b.get("legacy", ()) if direct(r) and "mission" in r]
    require(len(links) == 1, "委托归属不唯一")
    ref = links[0]
    mission = ref["mission"]
    require(
        a.get("commission_refs") == [dict(mission=mission, step=key, slot=19)],
        "委托预告不符",
    )
    finish = state(b, "completion", mission)
    nodes = [
        j
        for j in index.journey.values()
        if j.get("milestone") == dict(step=key, mission=mission, condition=finish["condition"])
    ]
    require(
        len(nodes) == 1
        and nodes[0]["quests"] == [key]
        and ref["condition"] == finish["condition"]
        and state(nodes[0], "completion", mission) == finish,
        "旅程跳转和委托完成条件不符",
    )
    opened = state(nodes[0], "activation", before)
    battles = list(linked_battles(index, ref))
    require(len(battles) == 1 and battles[0].mission == mission, "委托关卡不唯一")
    return dict(
        step=key,
        journey=nodes[0]["id"],
        activation=opened,
        completion=finish,
        mission=mission,
        event=battles[0].event,
    )


def recording(index, episode, unlock, start, tokens):
    entries = index.episodes[episode]["entries"]
    require(
        gate(index.steps[episode]) == unlock
        and [r["media"] for r in entries[start : start + len(tokens)]] == tokens,
        "回放项目或开启条件变更",
    )
    return dict(episode=episode, unlock=unlock, position=start, media=tokens)


def sibling_targets(index, objects):
    profiles = index.diagnostics.get("legacy", {}).get("locations", {}).get("siblings", {})
    if len(objects) != 2 or set(profiles) != {"M", "F"}:
        return {}
    by_side = {
        s: o
        for s, p in profiles.items()
        for o in objects
        if (o.get("avatar"), o.get("avatar_key"), o.get("name")) == (p["id"], p["key"], p["name"])
    }
    if len({o["tag"] for o in by_side.values()}) != 2:
        return {}
    return by_side


def speech(item, rows, side, lines, obj, *, first=False):
    """Match the addressed line and a visible actor, including the actual route."""
    for row in lines[:1] if first else lines:
        if row.get("speaker") != obj["name"] or row.get("_depth") or row.get("_choice"):
            continue
        s, n = row["_address"]
        if item["kind"] == "Chat":
            actor = _speaker(item, rows, side, n, section=s)
            if not actor or actor["name_key"] != obj["avatar_key"] or actor["speaker"] != obj["avatar"]:
                continue
        else:
            hit = _speech(row, item["assets"][side])
            if not hit or hit["actor_id"] != obj["avatar"]:
                continue
        return dict(tag=obj["tag"], actor=obj["avatar"], at=[s, n], line=row["line_id"])
    raise ValueError("两条主角路线上的目标发言不符")


def scene(index, rows, token, *, speakers=None, first=False, areas=()):
    """Keep the reviewed placement separate from independently reproducible script observations."""
    item = index.media[token]
    proof = {}
    for side in ("F", "M"):
        lines = reading(item, rows, side)
        require(lines, "缺少对白原文")
        cue = {
            "first": lines[0]["line_id"],
            "last": lines[-1]["line_id"],
            "lines": len(lines),
        }
        if speakers:
            obj = speakers[side]
            cue["speech"] = speech(item, rows, side, lines, obj, first=first)
        if areas:
            stages = [r["_stage"] for r in lines if "_stage" in r]
            require(
                stages
                and stages[0]["city_time"]
                and tuple(backdrop_area(m["background"]) for m in stages) == areas
                and all(obj["avatar"] in {a["id"] for a in m["actors"]} for m in stages),
                "场景背景或出场角色不符",
            )
            cue["stages"] = [dict(at=m["at"], area=area) for m, area in zip(stages, areas)]
        if item.get("dialogue"):
            script = item["dialogue"][item["assets"][side]]
            if events := list(actions_for(item, side, rows)):
                cue["events"] = [{k: v for k, v in a.items() if k not in {"side", "asset"}} for a in events]
            if script.get("loading"):
                cue["loading"] = [
                    {k: a[k] for k in ("at", "transition", "source_key")} for a in script["loading"]
                ]
            if choices := [r for r in lines if r.get("_choice")]:
                cue["options"] = [r["line_id"] for r in choices]
        proof[side] = cue
    return dict(media=token, routes=proof)


def decisions(cue, variable, *, confirm, transition=None):
    for route in cue["routes"].values():
        events = route.get("events", ())
        writes = [a for a in events if a["kind"] == "write"]
        exits = [a for a in events if a["kind"] == "exit"]
        require(
            len(events) == 2 + bool(transition)
            and len(exits) == bool(transition)
            and [(a["name"], a["value"]) for a in writes] == [(variable, 1), (variable, 0)]
            and all(a.get("conditional") is True and a.get("paths") and a.get("when") for a in events)
            and all(type(a["value"]) is int for a in writes),
            "分支写值或转场变更",
        )
        yes, no = writes
        path = yes["paths"][0]
        require(
            len(yes["paths"]) == 1
            and len(path) == 1 + int(confirm)
            and all(p["branch"] == 0 for p in path)
            and no["paths"]
            == [[*path[:i], {"at": path[i]["at"], "branch": 1}] for i in reversed(range(len(path)))],
            "确认、取消或稍后再谈的路径不符",
        )
        if transition:
            require(
                exits[0]["transition"] == transition
                and exits[0]["paths"] == yes["paths"]
                and exits[0]["at"] == [yes["at"][0], yes["at"][1] + 1],
                "退出转场没有受确认路径约束",
            )


def all_paths(index, token, action, value):
    item = index.media[token]
    addresses = {}
    for side in ("F", "M"):
        script = item["dialogue"][item["assets"][side]]
        nodes, common = _reachable(script, side)
        require(
            (action, value) in common and len(nodes[action, value]) == 1,
            "场景操作并非所有路径共有",
        )
        addresses[side] = nodes[action, value][0]
    return addresses


def placement(index, key, obj, token):
    """Compare like-for-like targets. Distance is descriptive and never a trigger radius."""
    item = index.media[token]
    points = index.diagnostics["city_objectives"]["points"]
    names = {
        v
        for proof in item["dialogue"].values()
        for _, _, op, v in proof.get("city_marks", ())
        if op == "position"
    }
    require(len(names) == 1, "玩家落点不唯一")
    name = names.pop()
    loc = points[name]
    prefix = scene_prefix(obj["position"], obj["tag"])
    require(prefix and name.startswith(prefix + "_PlayerPos_"), "场景不同")
    candidates = {}
    for step in index.steps.values():
        for other in step.get("city_objective", {}).get("objects", ()):
            same_npc = other.get("npc") == obj["npc"]
            same_group = step["id"] == key and other.get("subjects") and obj.get("subjects")
            if not (same_npc or same_group) or scene_prefix(other["position"], other["tag"]) != prefix:
                continue
            point = other["location"]
            if (point["section"], point["area"]) == (loc["section"], loc["area"]):
                candidates[other["tag"]] = round(dist(point["xyz"], loc["xyz"]), 3)
    distances = sorted((d, k) for k, d in candidates.items())
    require(
        len(distances) > 1 and distances[0][1] == obj["tag"] and distances[0][0] < distances[1][0],
        "同场景目标无法通过落点区分",
    )
    return dict(
        player=name,
        nodes=all_paths(index, token, "position", name),
        tag=obj["tag"],
        comparisons=[dict(tag=t, distance=d) for d, t in distances],
    )
