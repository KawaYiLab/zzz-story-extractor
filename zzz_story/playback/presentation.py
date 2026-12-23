"""Read events without joining branches, duplicating shared call nodes or hiding callbacks."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from itertools import groupby

from .evidence import Evidence
from .flow import member_routes
from .plan import Event, events

_ROLES = {
    "entry": "进入场景",
    "upstream": "上游状态",
    "city": "主城任务",
    "completion": "推进任务",
    "phase": "任务阶段变化",
    "nearby": "同场独立触发",
}
_KINDS = {
    "GalGame": "剧情对话",
    "Chat": "现场对话",
    "ChatPlus": "演出对话",
    "Timeline": "即时演出",
    "Comic": "漫画",
    "Ongoing": "行进对白",
    "Bubble": "环境对白",
    "Video": "过场动画",
    "Other": "其他演出",
    "Unknown": "未解析资源",
}


def media_label(item: dict, detail: bool = False) -> str:
    kind = _KINDS.get(item["kind"], "演出")
    title = item.get("title")
    if title:
        if title.startswith("「") and title.endswith("」"):
            title = title[1:-1]
        name = f"《{title}》"
    else:
        name = kind
    if detail:
        name += f" `{item['id'].split(':')[1]}`"
    return name


def _root(event: Event) -> str:
    node = event.entry
    fields = node.get("inputs", {})
    kind = node["kind"]
    if kind == "OnEventCallBack":
        key = fields.get("EventName")
        return {
            "InteractEnd": "交互结束", "InteractStart": "开始交互",
            "Event.CommonEvent.EnterQuestShowArea": "进入任务区域",
            "UniqueEvent.OnVoTriggerEnter": "靠近场景对象",
        }.get(str(key), "收到事件")
    if kind in {"CustomEventNode", "CommonEventNode"}:
        return "对话结束" if fields.get("EventName") == "ChatEnd" else "脚本事件"
    return {
        "OnStartNode": "脚本开始",
        "GraphNodeStart": "脚本开始",
        "OnSuiteReady": "状态就绪",
        "OnGroupReady": "场景组就绪",
        "ParallelGraphInput": "场景组就绪时启动并行脚本",
        "OnGroupStateChange": "场景状态变化",
        "Group_OnTriggerEnter": "进入触发区",
        "Group_OnTriggerExit": "离开触发区",
        "OnQuestPhaseChange": "任务阶段变化",
        "OnTimeline_Event": "演出事件",
        "OnGroupAbilityEvent": "场景事件",
        "OnControllableObjectEnter": "进入可控物件",
        "OnGoing_OnFinish": "行进对白结束",
        "Chat_OnUIClosed": "关闭对话框",
    }.get(kind, kind)


def event_label(event: Event) -> str:
    root = _root(event)
    label = _ROLES[event.role]
    if label != root:
        label += " · " + root
    if event.from_previous is not None:
        label += " · " + ("承接上一步" if event.from_previous else "其他入口")
    nodes = {n["id"]: n for n in event.flow["nodes"]}
    for key, edge in zip(event.path["nodes"], event.path["edges"]):
        node = nodes[key]
        if node["kind"] != "IfNode":
            continue
        expr = node.get("inputs", {}).get("Condition")
        if isinstance(expr, dict) and expr.get("variable") in {"IsFirstChat", "FirstInteraction"}:
            if edge[1] in {"OnTrue", "OnFalse"}:
                label += " · " + ("首次交互" if edge[1] == "OnTrue" else "再次交互")
    if event.path["opaque"]:
        if "city_graph" in event.flow:
            waiting = any(nodes[key]["kind"] == "WaitAll" for key in event.path["opaque"])
            label += " · 等待并行操作完成" if waiting else " · 并行事件"
        else:
            label += " · 含并行或子图"
    if route := event.path.get("route"):
        label += " · " + {"M": "哲", "F": "铃"}[route]
    return label


def _pin_text(value) -> str:
    if isinstance(value, dict):
        if "parameter" in value:
            return f"{value['variable']}={value['parameter']}"
        if "variable" in value:
            default = value.get("default")
            return value["variable"] + (f"（默认 {default}）" if default is not None else "")
        return f"引脚 {value.get('from_pin', '?')}"
    return str(value)


def path_text(event: Event) -> str:
    """Retain actual callback names, especially OnStartFadeOut versus OnFinish."""
    nodes = {n["id"]: n for n in event.flow["nodes"]}
    result = []
    for pos, key in enumerate(event.path["nodes"]):
        node = nodes[key]
        part = f"{key} {node['kind']}"
        if nested := node.get("nested"):
            part += f"[{nested['script']}]"
            if "parallel_target" in nested:
                part += f" → {nested['switch']['kind']}({nested['parallel_target']})"
        args = node.get("inputs", {})
        if not pos and args:
            part += "(" + ", ".join(f"{k}={_pin_text(v)}" for k, v in args.items()) + ")"
            if member := node.get("local_member"):
                part += f" · 本状态对象 {member['value']}"
        elif "calls" in node:
            part += "(" + ", ".join(t.split(":")[1] for t in node["calls"]) + ")"
            if "variable" in node:
                part += f"[&{node['variable']}]"
        elif "local_suite" in node:
            part += f"({node['local_suite']['variable']}={node['to_suite']}，图内只读初值)"
        elif "to_suite" in node:
            part += f"({node['to_suite']})"
        elif "to_variable" in node:
            part += f"(Quest_DefaultVar={node['to_variable']})"
        elif node["kind"] == "MonsterLeftCheck" and args.get("TargetList"):
            part += f"({_pin_text(args['TargetList'])})"
        elif node["kind"] == "SendEntityAbilityCustomEvent" and args.get("EventName"):
            part += f"({_pin_text(args['EventName'])})"
        elif proof := node.get("dialogue_result"):
            test = proof["operations"][-1]
            comparison = f" == {test['equals']}" if "equals" in test else ""
            part += f"({proof['source']}.Specials[{proof['key']}]{comparison})"
        elif "QuestID" in args:
            part += f"({_pin_text(args['QuestID'])})"
        if pos < len(event.path["edges"]):
            _, port, _, field = event.path["edges"][pos]
            part += "." + port
            if "city_graph" in event.flow and field != "in":
                part += f" → {field}"
        result.append(part)
    text = " → ".join(result)
    if parent := event.flow.get("parallel"):
        launch = f"{parent['caller']['name']} · {parent['node']} StartParallelGraph"
        if event.entry["kind"] == "Group_OnTriggerEnter":
            launch += f" · {event.flow['listener']} 监听 {event.flow['trigger_keys'][0]}，进入该区域后"
        text = f"{launch} · {text}"
    if activation := event.flow.get("member_activation"):
        enabled = member_routes(nodes, event.flow["group"], activation)
        if side := enabled.get(event.entry["id"]):
            source = next(p for p in activation["paths"] if p["route"] == side)
            member = event.entry["inputs"]["ConfigIDIn"]
            label = "哲" if side == "M" else "铃"
            gate = " → ".join(str(k) for k in source["nodes"])
            text = f"状态就绪 {gate}（{label}视角激活对象 {member}） · {text}"
    return text


@dataclass(slots=True)
class Passage:
    events: list[Event]
    nodes: list[dict]

    @property
    def first(self) -> Event:
        return self.events[0]


@dataclass(frozen=True, slots=True)
class SharedEnding:
    paths: int
    first_node: int
    last_passage: int


def shared_endings(sections: list[Passage]) -> dict[int, SharedEnding]:
    """Delay a common suffix until the last alternative. Require identical pins to the exit."""
    result = {}
    for (flow, role), group in groupby(
        enumerate(sections), lambda pair: (pair[1].first.flow["id"], pair[1].first.role)
    ):
        alternatives = list(group)
        if role != "completion" or len(alternatives) < 2:
            continue
        last, _ = alternatives[-1]
        paths = [event.path for _, part in alternatives for event in part.events]
        suffix = None
        for nodes in zip(*(reversed(part.nodes) for _, part in alternatives)):
            nid = nodes[0]["id"]
            if any(node["id"] != nid for node in nodes):
                break
            # Two identical resource IDs can be genuinely separate calls.
            # Even a shared node may have different completion callbacks.
            endings = set()
            for path in paths:
                pos = path["nodes"].index(nid)
                endings.add((tuple(path["nodes"][pos:]), tuple(map(tuple, path["edges"][pos:]))))
            if len(endings) != 1:
                break
            suffix = nid
        if suffix is not None:
            shared = SharedEnding(len(alternatives), suffix, last)
            for pos, _ in alternatives:
                result[pos] = shared
    return result


def passages(
    index: Evidence, key: int, context: bool, side: str | None = None, *, replay: set[str] | None = None
) -> list[Passage]:
    """Coalesce display-equivalent paths only. Do not deduplicate by performance ID."""
    all_events = events(index, key)
    grouped = defaultdict(list)
    for event in all_events:
        if side and event.path.get("route") not in (None, side):
            continue
        if event.role == "nearby" and not context and not (replay and replay.intersection(event.calls)):
            continue
        nodes = {n["id"]: n for n in event.flow["nodes"]}
        calls = tuple(k for k in event.path["nodes"] if "calls" in nodes[k])
        if not calls and event.role in {"nearby", "entry"}:
            continue
        signature = (event.role, event.flow["id"], event.entry["id"], calls, event.path.get("route"))
        grouped[signature].append(event)

    result = []
    for (role, fid, entry, calls, route), variants in grouped.items():
        if role in {"entry", "nearby"} and any(
            other_fid == fid
            and other_entry == entry
            and other_route == route
            and other_calls[: len(calls)] == calls
            and (len(other_calls) > len(calls) or other_role in {"completion", "upstream"})
            for other_role, other_fid, other_entry, other_calls, other_route in grouped
        ):
            # The same node can have both a completion callback and a side
            # exit. Keep its text only on the path that continues.
            continue
        nodes = {n["id"]: n for n in variants[0].flow["nodes"]}
        result.append(Passage(variants, [nodes[n] for n in calls]))
    result = _combine_city(result)
    return sorted(
        result, key=lambda p: (p.first.stage, p.first.from_previous is False, tuple(_ROLES).index(p.first.role))
    )


def _combine_city(passages: list[Passage]) -> list[Passage]:
    """Keep all proof paths through a parallel join but print shared calls once."""
    result = []
    grouped = defaultdict(list)
    for part in passages:
        if "city_graph" not in part.first.flow and "city_navigation" not in part.first.flow:
            result.append(part)
        else:
            event = part.first
            grouped[event.flow["id"], event.role, event.entry["id"], event.path.get("route")].append(part)
    for siblings in grouped.values():
        complete = {}
        for part in sorted(siblings, key=lambda p: -len(p.nodes)):
            calls = tuple(n["id"] for n in part.nodes)
            shared = next(
                (
                    other
                    for seq, other in complete.items()
                    if any(seq[pos : pos + len(calls)] == calls for pos in range(len(seq) - len(calls) + 1))
                ),
                None,
            )
            if shared:
                shared.events.extend(part.events)
            else:
                complete[calls] = part
                result.append(part)
    return result
