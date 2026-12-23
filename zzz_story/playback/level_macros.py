"""Trace a dialogue inside a referenced FlowCanvas macro, outside replay ordering."""

from __future__ import annotations

from collections import defaultdict, deque


def _paths(program: dict, flags: dict, *, cut_interaction=False, skip=None, blocked=(), start=None):
    """One witness per node. An unset Boolean is allowed to vary, but not contradict itself."""
    root = program["root"] if start is None else start
    checks = {v["node"]: v for v in program["switches"]}
    actions = set(program["interactions"])
    edges = defaultdict(list)
    for src, port, dest in program["edges"]:
        if src == skip or (src, port) in blocked or (cut_interaction and src in actions and port == "OnInteract"):
            continue
        if src in checks:
            test = checks[src]
            if port not in ("True", "False") or (test["port"] in flags and str(flags[test["port"]]) != port):
                continue
        edges[src].append((port, dest))
    result = {}
    visited = set()
    queue = deque([(root, (), (), {})])
    while queue:
        n, path, ports, assumed = queue.popleft()
        key = n, tuple(sorted(assumed.items()))
        if key in visited or n in path:
            continue
        if len(visited) >= 4096:
            return None
        visited.add(key)
        path = (*path, n)
        result.setdefault(n, (path, ports))
        for port, dest in edges[n]:
            choices = assumed
            if n in checks:
                uid = checks[n]["port"]
                if uid not in flags:
                    if uid in assumed and assumed[uid] != port:
                        continue
                    choices = {**assumed, uid: port}
            queue.append((dest, path, (*ports, port), choices))
    return result


def _completion_ports(program: dict, flags: dict, paths: dict, witnesses: list) -> dict:
    """An output's label is insufficient. Cut the inner dialogue callbacks and retry."""
    closed = {(w["call"], "Finish" if w["kind"] == "LDPerformNode" else "onChatUIClosed") for w in witnesses}
    alternate = _paths(program, flags, blocked=closed)
    if alternate is None:
        return {}
    complete = {}
    bypass = set()
    for node, port, uid, name in program.get("returns", ()):
        if node not in paths:
            continue
        if node in alternate and (node, port) not in closed:
            bypass.add(uid)
        else:
            complete[uid] = name
    return {uid: label for uid, label in complete.items() if uid not in bypass}


def _choice(program, binding, paths, proof, assigned):
    """Trace the selected chat's own output, including the option to leave and interact again."""
    values = binding.get("choice")
    if not values or len(proof["witnesses"]) != 1 or not (data := program.get("choice")):
        return None
    witness, = proof["witnesses"]
    tests = [v for v in data["tests"] if v["call"] == witness["call"]]
    games = [g for g in data["games"] if g["node"] in paths]
    if (values.get("key") != "IsAccept" or type(values.get("game")) is not int or values["game"] <= 0
            or len(tests) != 1 or not games or not all(assigned(g) for g in games)):
        return None
    test, = tests
    source, switch = test["call"], test["switch"]
    if switch not in paths or not assigned({**test["key"], "node": switch}):
        return None
    flags = binding["flags"]
    checks = {v["name"]: v for v in program["switches"] if v["node"] in paths[switch][0]}
    if not all((arg := checks.get(k)) and assigned(arg) and flags.get(arg["port"]) is True
               for k in ("SpecialOptions", "IsMiniGame", "IsPerformChat", "PlayPerform")):
        return None
    branches = [(p, v) for n, p, v in program["edges"] if n == switch]
    if len(branches) != 2 or set(dict(branches)) != {"0", "1"}:
        return None
    # A return to the same interaction must be possible without going
    # through the game. Finishing must require a positive answer *and* a
    # game completion. An unset game mode does not prove a success test.
    retry = _paths(program, flags, start=dict(branches)["0"], cut_interaction=True)
    closed = _paths(program, flags, blocked={(source, "onChatUIClosed")})
    accepted = _paths(program, flags, blocked={(switch, "1")})
    ends = {g["node"] for g in games}
    finished = _paths(program, flags, blocked={(k, "OnFinish") for k in ends})
    if (not retry or not closed or not accepted or not finished or switch in closed
            or ends.intersection(accepted) or ends.intersection(retry)):
        return None
    again = next((retry[k][0] for k in witness["interact"] if k in retry), None)
    outputs = [(n, uid) for n, _, uid, _ in program["returns"]
               if n in paths and proof["completed"].get(uid) == "Finish"]
    if not again or len(outputs) != 1:
        return None
    end, uid = outputs[0]
    if end in accepted or end in finished or end in retry:
        return None
    return dict(**values, call=source, lookup=test["lookup"], switch=switch, retry=list(again),
                game_nodes=sorted(ends), finish=uid)


def macro_call(program: dict, binding: dict) -> dict | None:
    """Prove a live path into an explicit ChatID or PerformID argument.

    This does not prove that the player took the interaction. Only outputs
    that cannot bypass a dialogue's completion may order later events.
    """
    tests = {v["node"]: v for v in program["switches"]}
    flags = binding["flags"]
    if not (
        type(binding["value"]) is int
        and binding["value"] > 0
        and all(type(v) is bool for v in flags.values())
        and flags.keys() <= {v["port"] for v in tests.values()}
    ):
        raise ValueError("关卡交互的静态参数无效")
    if program["name"] == "MC_InteractEmptySceneMonster" and not any(
        test["name"] == "PlayPerform" and flags.get(test["port"]) is True for test in tests.values()
    ):
        return None
    paths = _paths(program, flags)
    bypass = _paths(program, flags, cut_interaction=True)
    if not paths or not bypass:
        return None
    witnesses = []
    cuts = {}

    def assigned(arg):
        if not arg["via"]:
            return True
        writer, reader = arg["via"]
        if writer not in cuts:
            cuts[writer] = _paths(program, {}, skip=writer)
        return cuts[writer] is not None and arg["node"] not in cuts[writer] and reader != writer

    for target in program["targets"]:
        key = target["node"]
        if key not in paths or target["port"] != binding["port"] or not assigned(target):
            continue
        path, ports = paths[key]
        if program["requires_interaction"] and key in bypass:
            continue
        controls = [(tests[n], out) for n, out in zip(path, ports) if n in tests]
        if not all(assigned(test) for test, _ in controls):
            continue
        if program["name"] == "MC_InteractEmptySceneMonster" and not any(
            test["name"] == "PlayPerform" and out == "True" and flags.get(test["port"]) is True
            for test, out in controls
        ):
            continue
        guards = [
            {"node": test["node"], "name": test["name"], "value": out == "True", "literal": test["port"] in flags}
            for test, out in controls
        ]
        hits = [n for n, out in zip(path, ports) if n in program["interactions"] and out == "OnInteract"]
        witnesses.append(
            {
                "call": key,
                "kind": target["kind"],
                "field": target["field"],
                "via": target["via"],
                "path": list(path),
                "ports": list(ports),
                "guards": guards,
                "interact": hits,
            }
        )
    if not witnesses:
        return None
    proof = {
        "name": program["name"],
        "ref": binding["ref"],
        "port": binding["port"],
        "requires_interaction": program["requires_interaction"],
        "completed": _completion_ports(program, flags, paths, witnesses),
        "witnesses": witnesses,
    }
    if choice := _choice(program, binding, paths, proof, assigned):
        proof["choice"] = choice
    return proof


def macro_cues(data: dict) -> dict:
    """Keep a wrapper's possible dialogue separate from its outer control ports."""
    programs = data.get("templates", {})
    result = {}
    for node in data["nodes"]:
        if "macro" not in node:
            continue
        binding = node["macro"]
        ref = binding["ref"]
        key = node["id"]
        if type(ref) is not int or ref < 0 or node["kind"] != "via:MacroNodeWrapper" or str(ref) not in programs:
            raise ValueError("无效的关卡交互脚本引用")
        program = programs[str(ref)]
        incoming = {target for _, _, dst, target in data["edges"] if dst == key}
        if incoming != {program["entry"]} or any(t["port"] != binding["port"] for t in program["targets"]):
            raise ValueError("关卡交互的入口或参数端口不符")
        if proof := macro_call(program, binding):
            result[key] = {"ids": [binding["value"]], "macro": proof}
    return result
