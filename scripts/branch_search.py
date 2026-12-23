"""Disambiguate the shared Serena exchange using each script's own incoming and outgoing wires."""

from __future__ import annotations

from scripts.branch_city_tables import SEARCH, TIPS
from scripts.branch_history import digest
from zzz_story.playback.city_route import require
from zzz_story.playback.city_timeline import task_city
from zzz_story.playback.epilogue_search import search_paths
from zzz_story.playback.line_context import city_predecessors
from zzz_story.playback.voice import reading

SHARED = "ongoing:110701018"


def _lines(index, routes, proof):
    samples = {}
    for n in TIPS:
        token = f"ongoing:{n}"
        item = index.media[token]
        positions = [(p, key) for p, _, key, _ in proof["tips"][str(n)]]
        require(list(zip(item["tip_positions"], item["source_keys"], strict=True)) == positions,
                "寻找对白的配置顺序或原文键变化")
        for side in ("F", "M"):
            lines = reading(item, routes[side], side)
            require([r["source_key"] for r in lines] == item["source_keys"], "寻找对白的实际行序变化")
            values = [{k: r[k] for k in ("line_id", "speaker", "text")} for r in lines]
            require(samples.setdefault(token, values) == values, "寻找对白两种视角的原文不同")
    require(digest([[r["speaker"], r["text"]] for rows in samples.values() for r in rows]) == proof["tip_text"],
            "寻找对白的角色或内容不符")
    return samples


def _program(index, step, targets, expected, samples):
    call, = task_city(index, step)
    graph, condition = SEARCH[step]
    calls = call["calls"]
    nodes = [c["node"] for c in calls]
    require(call["graph"] == call["hall"] == graph and call["condition"] == condition
            and call["script"] == f"Chapter070_{step}" and call["completion_matches"]
            and call["order"] == "linear" and call["precedes"] == [[a, b] for a, b in zip(nodes, nodes[1:])]
            and [c["calls"] for c in calls] == [[f"ongoing:{i}"] for i in expected]
            and all(b["after"] == dict(node=a["node"], port="OnFinish", calls=a["calls"])
                    for a, b in zip(calls, calls[1:])), "寻找塞蕾娜的脚本顺序或回调变化")
    pos = expected.index(110701018)
    previous = calls[pos - 1]["calls"][0]
    following = calls[pos + 1]["calls"][0] if pos + 1 < len(calls) else None
    exit_node = 80 if step == 4070205 else 22
    require(calls[-1]["script_exit"] == dict(node=exit_node, port="OnFinish"), "寻找脚本出口变化")
    return dict(step=step, graph=graph, condition=condition, targets=targets,
                script=call["script"], nodes=nodes, order=[c["calls"][0] for c in calls],
                node=nodes[pos], previous=previous, preceding_line=samples[previous][-1],
                following=following, following_line=samples[following][0] if following else None,
                on_finish_exit=[nodes[-1], exit_node])


def search_comparison(index, quests, routes, proof, program):
    paths = search_paths(index)
    main, other = paths["stops"], paths["separate"]
    require([quests[k]["previous"] for k in SEARCH] == [[4070204], []]
            and [quests[k]["next"] for k in SEARCH] == [[4070207], []]
            and other["shared"] == SHARED and other["threshold"] == program["gate"]["tests"][0]
            and other["threshold"]["radius"] == 4 and other["target"] == main[-1]["tag"]
            and other["parallel"]["point"] == main[-1]["parallel"]["point"], "两条寻找路线的连接、地点或门槛变化")
    samples = _lines(index, routes, proof)
    primary = _program(index, 4070205, [s["tag"] for s in main], TIPS[:6], samples)
    separate = _program(index, 4070206, [other["target"]], (110701044, 110701018), samples)
    owners = city_predecessors(index, SHARED)
    require(len(owners) == 2 and all(o.routes == ("F", "M") for o in owners)
            and {(o.step, o.graph, o.node, o.previous) for o in owners} ==
            {(p["step"], p["graph"], p["node"], p["previous"]) for p in (primary, separate)}
            and separate["graph"] == program["graph"] and separate["on_finish_exit"] == program["on_finish_exit"],
            "共用对白的前一句、任务或视角不符")
    primary.update(approaches=main[-1]["approaches"], next_step=4070207)
    separate.update(threshold=other["threshold"], camera=other["camera"], next_step=None)
    return dict(shared=SHARED, first_line=samples[SHARED][0], last_line=samples[SHARED][-1],
                target=other["target"], move_to=other["parallel"]["point"], main=primary, separate=separate,
                current_call_verified=True, historical_call_verified=False, trigger_verified=False)
