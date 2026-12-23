"""Required callbacks on the enabled graph of one level area."""

from __future__ import annotations

from collections import defaultdict

from .level_graph import LevelGraph

# The reader checks full type names for these nodes. Never match a via:
# fallback by suffix. Such a fallback can belong to a different namespace.
_PORTS = {
    "LDAddInteract": ("OnInteract", None, "与场景对象交互后"),
    "LDListenJointTriggerCount": ("TriggerEnter", "SpawnPoint", "进入触发区域"),
    "LDMonsterLeftCheckNode": ("ConditionReached", "LeftCount", "剩余敌人数满足条件"),
    "LDListenMonsterHpChangeNode": ("OnLowToValue", "LowToValuePercent", "敌人生命值降到设定阈值"),
    "LDListenGameEventNode": ("ConditionReached", "Event", "收到指定的关卡事件"),
    "LDWaveMonster": ("Finish", None, "敌人波次脚本发出完成信号"),
    "LD_InLevelChat": ("onChatCameraBlendedOut", None, "对话镜头淡出"),
}


def _parameter(graph: LevelGraph, node: dict, field: str | None):
    if not field:
        return None
    value = graph.value(node, field)
    if field == "LeftCount" and type(value) is int and value >= 0:
        return value
    if field == "LowToValuePercent" and type(value) in (float, int) and 0 < value <= 1:
        return value
    if (
        field == "SpawnPoint"
        and isinstance(value, list)
        and value
        and all(isinstance(s, str) and s for s in value)
    ):
        return value
    if field == "Event" and isinstance(value, str) and value.strip():
        return value
    return None


class RequiredPorts:
    """Test a required output by cutting all its enabled wires, across all roots."""

    def __init__(self, graph: LevelGraph, roots: list[int]):
        self.graph = graph
        self.roots = roots
        self._bypasses = {}

    def bypass(self, node: int, port: str) -> set[int]:
        if (node, port) not in self._bypasses:
            self._bypasses[node, port] = set(self.graph.walk(self.roots, without_port=(node, port)))
        return self._bypasses[node, port]

    def after_finish(self, node: int, target: int, output: str | None = None) -> bool:
        if node in self.graph.macros:
            ports = self.graph.macros[node]["macro"]["completed"]
            return output in ports and target not in self.bypass(node, output)
        kind = self.graph.nodes[node]["kind"]
        port = "onChatUIClosed" if kind in ("LD_InLevelChat", "LD_InLevelMultiChat") else "Finish"
        return target not in self.bypass(node, port)

    def annotate(self, cue: dict, candidates: set[int]) -> None:
        after, events = [], []
        target = cue["node"]
        for source, port in zip(cue["path"][:-1], cue["ports"], strict=True):
            if source in candidates and self.after_finish(source, target, port):
                after.append(source)
                # Earlier events belong to the preceding exchange. Retain
                # only triggers since the last required completion.
                events.clear()
                continue
            node = self.graph.nodes[source]
            kind = node["kind"]
            if kind == "SwitchBool" and port in ("True", "False"):
                if event := self.game_result(cue, source, port):
                    events.append(event)
                continue
            if kind not in _PORTS or _PORTS[kind][0] != port or target in self.bypass(source, port):
                continue
            field = _PORTS[kind][1]
            event = {"node": source, "kind": kind, "port": port}
            if (value := _parameter(self.graph, node, field)) is not None:
                event["value"] = value
            events.append(event)
        if "group" in cue or "macro" in cue or any(n in self.graph.macros for n in after):
            cue["after"] = after
        if events:
            cue["triggers"] = events

    def game_result(self, cue: dict, switch: int, port: str) -> dict | None:
        binding = self.graph.nodes[switch]["inputs"].get("Condition")
        if not isinstance(binding, dict) or (key := binding.get("game_success")) not in cue["path"]:
            return None
        node = self.graph.nodes[key]
        position = cue["path"].index(key)
        if (
            node["kind"] != "LDShowUIHollowMiniGame"
            or position >= cue["path"].index(switch)
            or cue["ports"][position] != "OnFinish"
            or switch in self.bypass(key, "OnFinish")
            or cue["node"] in self.bypass(switch, port)
        ):
            return None
        game = self.graph.value(node, "ChessboardID")
        if type(game) is int and game > 0:
            return {
                "node": key,
                "kind": "LDShowUIHollowMiniGame",
                "port": "OnFinish",
                "value": game,
                "switch": switch,
                "success": port == "True",
            }
        return None


def cue_condition(cue: dict, detail: bool) -> str:
    label = trigger_text(cue.get("triggers", []), detail)
    if switch := cue.get("transfer"):
        change = "从当前区域切换场景时播放"
        if detail:
            change += (
                f"（`InvokeSignal {cue['node']}` 写入 `SwitchType=2` 和 `PerformList`，"
                f"检查点 `{switch['checkpoint']}` 指向区域 `{switch['target']}`。"
                f"接收宏 `{switch['handler']}` 的 `LDPerformNode {switch['play'][-1]}` "
                f"结束后请求换场 `{switch['finish'][-1]}`）"
            )
        label = " → ".join(filter(None, [label, change]))
    return label


def trigger_text(events: list, detail: bool) -> str:
    if not events:
        return ""
    labels = []
    for event in events if detail else events[-1:]:
        kind, value = event["kind"], event.get("value")
        if kind == "LDShowUIHollowMiniGame":
            field = "ChessboardID"
            label = "小游戏成功后" if event["success"] else "小游戏未通过后"
        else:
            _, field, label = _PORTS[kind]
        if kind == "LDListenMonsterHpChangeNode" and value is not None:
            label = f"敌人生命值降至 {value * 100:g}%"
        if detail:
            argument = f" · {field}={value}" if value is not None else ""
            label += f" `{event['node']} / {kind}.{event['port']}{argument}`"
        labels.append(label)
    return " → ".join(labels)


def threshold_groups(graph: LevelGraph, cues: dict) -> list[dict]:
    """A conditional reading order, never a new control edge or a guaranteed line.

    Require sibling listeners to be armed from the same Split, read the
    same local entity variable and have a unique writer tied to a single
    spawn. A percentage alone carries no identity or ordering information.
    """
    if len(cues) < 2:
        return []
    incoming = defaultdict(list)
    for source, edges in graph.edges.items():
        for port, dest in edges:
            incoming[dest].append((source, port))
    matches = defaultdict(list)
    for cue in cues.values():
        path, ports = cue["path"], cue["ports"]
        events = cue.get("triggers", [])
        if len(path) < 3 or not events:
            continue
        split, listener, target = path[-3:]
        last = events[-1]
        if (
            graph.nodes[split]["kind"] != "Split"
            or not ports[-2].isdecimal()
            or last["kind"] != "LDListenMonsterHpChangeNode"
            or last["node"] != listener
            or "value" not in last
            or incoming[listener] != [(split, ports[-2])]
            or incoming[target] != [(listener, "OnLowToValue")]
        ):
            continue
        source = graph.nodes[listener]["inputs"].get("Entity")
        read = graph.nodes.get(source.get("entity_get")) if isinstance(source, dict) else None
        if not read or read["kind"] != "GetEntity" or not (variable := read.get("variable")):
            continue
        writers = [n for n in graph.nodes.values() if n["kind"] == "SetEntity" and n.get("variable") == variable]
        if len(writers) != 1:
            continue
        writer = writers[0]
        origin = writer["inputs"].get("Value")
        wave = graph.nodes.get(origin.get("wave")) if isinstance(origin, dict) else None
        if not wave or wave["kind"] != "LDWaveMonster" or incoming[writer["id"]] != [(wave["id"], "Do")]:
            continue
        created = wave["inputs"].get("CreateList")
        if not isinstance(created, dict) or type(created.get("one")) is not int or created["one"] <= 0:
            continue
        if not any(v["node"] == wave["id"] and v["port"] == "Finish" for v in events):
            continue
        key = split, wave["id"], writer["id"], variable, tuple(cue["after"])
        matches[key].append((last["value"], target, ports[-2]))
    groups = []
    for (split, wave, writer, variable, _), members in matches.items():
        if (
            len(members) < 2
            or len({m[0] for m in members}) != len(members)
            or len({m[2] for m in members}) != len(members)
        ):
            continue
        groups.append(
            {
                "split": split,
                "wave": wave,
                "writer": writer,
                "variable": variable,
                "nodes": [m[1] for m in sorted(members, reverse=True)],
            }
        )
    return groups
