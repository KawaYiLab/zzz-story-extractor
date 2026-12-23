"""Connect a level's dialogue result to its own retry, game or checkpoint."""

from __future__ import annotations


def _retry(graph, start, gate):
    # The return can also clear the camera or restore the interaction marker.
    if start == gate:
        return [gate]
    kind = graph.nodes[start]["kind"]
    edges = graph.edges[start]
    if kind == "Split":
        # A parallel camera / marker update is not a second story branch.
        if (len(dict(edges)) != len(edges) or sum(dest == gate for _, dest in edges) != 1
                or any(graph.nodes[dest]["kind"] not in {"via:LD_ClearChatCamera", "via:LDShowTargetAreaUINode"}
                       for _, dest in edges if dest != gate)):
            return None
        return [start, gate]
    port = {"LD_ClearInLevelChat": "out", "LD_Wait": "Done"}.get(kind)
    if port and edges == [(port, gate)]:
        return [start, gate]
    return None


def _game(guards, reached, calls, game, gate):
    graph = guards.graph
    number = graph.value(graph.nodes[game], "ChessboardID")
    tests = [k for k in reached if graph.nodes[k]["kind"] == "SwitchBool"
             and graph.nodes[k]["inputs"].get("Condition") == {"game_success": game}]
    if type(number) is not int or number <= 0 or len(tests) != 1:
        return None
    check, = tests
    edges = graph.edges[check]
    if (check in guards.bypass(game, "OnFinish") or len(edges) != 2
            or set(dict(edges)) != {"True", "False"}
            or not (retry := _retry(graph, dict(edges)["False"], gate))):
        return None
    result = dict(game=number, node=game, test=check, failure_retry=retry)
    # A succeeding call must depend on this exact game's success. A
    # downstream game on the same path is a separate decision.
    children = [c for c in calls.values() if len(c["ids"]) == 1 and any(
        t["kind"] == "LDShowUIHollowMiniGame" and t["node"] == game
        and t["switch"] == check and t["success"] for t in c.get("triggers", ())
    )]
    if len(children) == 1:
        child, = children
        result["on_success"] = {"node": child["node"], "media": f"perform:{child['ids'][0]}"}
    return result


def attach_choices(guards, reached, calls):
    """Require the interaction and close callback on every path to the result switch."""
    graph = guards.graph
    switches = {}
    for key in reached:
        node = graph.nodes[key]
        if node["kind"] != "SwitchInt":
            continue
        arg = node["inputs"].get("Index")
        if isinstance(arg, dict) and "result" in arg:
            switches.setdefault(arg["result"], []).append((key, arg))
    for source, tests in switches.items():
        cue = calls.get(source)
        if not cue or len(cue["ids"]) != 1 or len(tests) != 1:
            continue
        (switch, arg), = tests
        arms = graph.edges[switch]
        gates = [t["node"] for t in cue.get("triggers", ()) if t["kind"] == "LDAddInteract"]
        if (arg["key"] != "IsAccept" or len(gates) != 1
                or graph.nodes[arg["lookup"]]["kind"] != "ReflectedMethodNodeWrapper"
                or len(arms) != 2 or set(dict(arms)) != {"0", "1"}
                or not guards.after_finish(source, switch)):
            continue
        gate, = gates
        close = "Finish" if graph.nodes[source]["kind"] == "LDPerformNode" else "onChatUIClosed"
        path = reached[switch]
        suffix = path.path[path.path.index(source) + 1:-1]
        if suffix and (len(suffix) != 1 or graph.nodes[suffix[0]]["kind"] != "LD_ClearInLevelChat"
                       or path.ports[-1] != "out"):
            continue
        retry = _retry(graph, dict(arms)["0"], gate)
        if not retry:
            continue
        # Only the first game or checkpoint before another interaction
        # can belong to this question. Cutting the 1 arm must remove it.
        bypass = guards.bypass(switch, "1")
        ends = []
        for k, visit in reached.items():
            kind = graph.nodes[k]["kind"]
            if kind not in {"LDShowUIHollowMiniGame", "LDActiveCheckPoint"} or k in bypass:
                continue
            path = visit.path[visit.path.index(switch) + 1:-1]
            if not any(graph.nodes[p]["kind"] in {"LDAddInteract", "LDShowUIHollowMiniGame"} for p in path):
                ends.append(k)
        if len(ends) != 1:
            continue
        end, = ends
        proof = dict(key=arg["key"], callback=close, lookup=arg["lookup"], switch=switch, retry=retry)
        if graph.nodes[end]["kind"] == "LDShowUIHollowMiniGame":
            if result := _game(guards, reached, calls, end, gate):
                cue["choice"] = {**proof, **result}
        else:
            writes = [n for n in reached[end].path if n not in bypass
                      and graph.nodes[n]["kind"] == "LDPublicVariableSetInt"]
            if len(writes) == 1 and end not in guards.bypass(writes[0], "Out"):
                writer = graph.nodes[writes[0]]
                value = graph.value(writer, "Val")
                if graph.value(writer, "Key") == "AreaSelect" and type(value) is int:
                    cue["choice"] = dict(**proof, checkpoint=end, write=writes[0], value=value)


def attach_destinations(stages, routes):
    """Resolve public writes through the main script's actual checkpoint dispatch."""
    for stage in stages:
        for call in stage["calls"]:
            branch = call.get("choice", {})
            if "checkpoint" not in branch:
                continue
            following = [right for path in routes for left, right in zip(path, path[1:])
                         if left["area"] == stage["area"]]
            if (routes and len(following) == len(routes) and len({v["area"] for v in following}) == 1
                    and all(v["value"] == branch["value"] and v["activation"].get("write") == branch["write"]
                            and v["activation"]["path"][-1] == branch["checkpoint"] for v in following)):
                branch["next_area"] = following[0]["area"]
