"""Trace local Boolean writes to parallel WaitUntil inputs of a level merge."""

from __future__ import annotations

from collections import defaultdict

_COLLECT = {
    "LDRemoveInteract": "Out", "LD_SwitchSceneFindWayDisplay": "Out", "LDDestroyTargetAreaUI": " ",
    "LDEnableBlackCurtainLate": "Finish", "LD_Wait": "Done", "LDWaveMonster": "Finish",
    "LDTransferEntityNode": " ", "LDDisableBlackCurtain": " ", "LDDestroyEntity": "out",
    "LD_InLevelChat": "onChatUIClosed", "LD_ClearInLevelChat": "out",
}


def _pickup(graph, incoming, path, required, calls):
    """A silent pickup can set its own flag. A dialogue on another arm cannot substitute for it."""
    gates = [n for n, port in zip(path.path, path.ports)
             if graph.nodes[n]["kind"] == "LDAddInteract" and port == "OnInteract"]
    if len(gates) != 1 or path.node in required.bypass(gates[0], "OnInteract"):
        return None
    start = path.path.index(gates[0])
    after = {"node": gates[0], "port": "OnInteract", "ids": []}
    for n, port in list(zip(path.path, path.ports))[start + 1:]:
        kind = graph.nodes[n]["kind"]
        if _COLLECT.get(kind) != port or len(incoming[n]) != 1:
            return None
        if kind == "LD_InLevelChat":
            if after["ids"] or n not in calls or not required.after_finish(n, path.node, port):
                return None
            after = {"node": n, "port": port, "ids": calls[n]["ids"]}
    return {"after": after, "interact": gates[0]}


def _test(graph, wait, writers):
    value = wait["inputs"].get("Condition")
    if not isinstance(value, dict) or not (reader := graph.nodes.get(value.get("bool_get"))):
        return None
    if reader["kind"] != "GetBool" or not (uid := reader.get("variable")) or reader.get("initial"):
        return None
    if len(writers[uid]) != 1:
        return None
    setter = writers[uid][0]
    if setter["inputs"].get("Value") is not True or setter.get("initial") or setter["name"] != reader["name"]:
        return None
    return {
        "wait": wait["id"],
        "read": reader["id"],
        "variable": uid,
        "name": reader["name"],
        "write": setter["id"],
    }


def _group(merge, incoming, graph, writers, reached, required, calls):
    """Record the inputs, never infer a player order from the port numbers."""
    if len(incoming[merge]) < 2:
        return None
    inputs = []
    split = None
    for key, out, socket in incoming[merge]:
        wait = graph.nodes[key]
        if out != "Done" or wait["kind"] != "WaitUntil" or len(incoming[key]) != 1:
            return None
        parent, branch, port = incoming[key][0]
        if graph.nodes[parent]["kind"] != "Split" or port != "In" or split not in (None, parent):
            return None
        split = parent
        if not (test := _test(graph, wait, writers)) or test["write"] not in reached:
            return None
        # A conditional writer does not make the associated dialogue mandatory.
        # Keep only the latest completion that cannot be bypassed on its way.
        path = reached[test["write"]]
        if graph.nodes[merge].get("slots") == len(incoming[merge]) and len(incoming[path.node]) == 1:
            if pick := _pickup(graph, incoming, path, required, calls):
                inputs.append({**test, "slot": socket, "branch": branch, **pick, **path.witness()})
                continue
        callback = None
        for n, p in zip(path.path, path.ports):
            if n in calls and required.after_finish(n, test["write"], p):
                callback = {"node": n, "port": p, "ids": calls[n]["ids"]}
        if not callback:
            return None
        suffix = path.path[path.path.index(callback["node"]) + 1 :]
        if any(
            graph.nodes[n]["kind"] != "SetBool"
            or graph.nodes[n]["inputs"].get("Value") is not True
            or len(incoming[n]) != 1
            for n in suffix
        ):
            return None
        inputs.append({**test, "slot": socket, "branch": branch, "after": callback, **path.witness()})
    for field in ("variable", "write", "slot", "branch"):
        if len({v[field] for v in inputs}) != len(inputs):
            return None
    if any("interact" in v for v in inputs) and (
        not all("interact" in v for v in inputs)
        or len({v["interact"] for v in inputs}) != len(inputs)
        or {v["slot"] for v in inputs} != set(map(str, range(len(inputs))))
    ):
        return None
    return {"merge": merge, "split": split, "inputs": inputs}


def attach_waits(graph, required, reached, calls: dict, interactions: list):
    """A common output must be unavoidable and later than the last known predecessor."""
    merges = [k for k in reached if graph.nodes[k]["kind"] == "MergeBoth"]
    if not merges:
        return
    incoming = defaultdict(list)
    for src, out, dest, slot in graph.wires:
        incoming[dest].append((src, out, slot))
    writers = defaultdict(list)
    for node in graph.nodes.values():
        if node["kind"] == "SetBool" and node.get("variable"):
            writers[node["variable"]].append(node)
    targets = {**calls, **{r["node"]: r for r in interactions}}
    for merge in merges:
        group = _group(merge, incoming, graph, writers, reached, required, targets)
        if not group:
            continue
        for key, cue in targets.items():
            if merge not in cue["path"] or key in required.bypass(merge, "Out"):
                continue
            pos = cue["path"].index(merge)
            if cue["ports"][pos] != "Out" or any(n in targets for n in cue["path"][pos + 1 : -1]):
                continue
            cue.setdefault("waits", []).append(group)
