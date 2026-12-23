"""Look up one call or text scene without confusing a replay unlock with a task trigger."""

from __future__ import annotations

from collections.abc import Callable

from ..story.model import SceneKey
from .branch_staging import stage_notes
from .city_cue_view import cue_text, opening_text
from .city_repairs import repair_pairs
from .city_timeline import city_cues, mode_evidence
from .city_view import position_text
from .evidence import Evidence
from .legacy_view import reverse_legacy
from .partner_visit_view import memory_sources
from .plan import Event, events
from .presentation import event_label, media_label, path_text
from .rescue_city import rescue_note
from .script_notes import explanation
from .special_comparisons import comparison_note
from .special_progress import progress, reference


def scene_media(index: Evidence, scene: SceneKey) -> list[str]:
    identity = scene._asdict()
    tokens, registered = [], []
    for token, item in index.media.items():
        if identity in item["scenes"] or identity in item.get("legacy_scenes", ()):
            target = registered if item.get("registry_only") else tokens
            target.append(token)
    # Preserve within-event order if all complete occurrences of the scene
    # agree. The lexical token order has no narrative meaning.
    if len(tokens) > 1:
        orders = set()
        wanted = set(tokens)
        for flow in index.flows.values():
            if not wanted.issubset(t for node in flow["nodes"] for t in node.get("calls", ())):
                continue
            for number, path in enumerate(flow["paths"]):
                event = Event("nearby", flow, path, number)
                sequence = tuple(dict.fromkeys(t for t in event.calls if t in wanted))
                if len(sequence) == len(tokens):
                    orders.add(sequence)
        if len(orders) == 1:
            tokens = list(orders.pop())
    return tokens + registered


def references(
    index: Evidence,
    token: str,
    title: Callable[[int], str],
    side: str | None,
    detail: bool,
    shown: set[tuple[int, str, int]],
    *,
    prior_dialogue: dict | None = None,
    reading_window: dict | None = None,
    assignment: list[str] | None = None,
    replay_note: Callable[[int, str], list[str]] | None = None,
) -> list[str]:
    """Show every path role explicitly. Unassigned hooks need not have a quest."""
    item = index.media[token]
    result = [f"## {media_label(item)} `{token}`", ""]
    note = item.get("script_note", {})
    if note.get("kind") == "unregistered":
        result.extend([f"*{explanation(note)}*", ""])
        if detail:
            (path,) = note["scripts"]
            result.extend([f"未登记资源　`{path}`", ""])
    if prior_dialogue and len(prior_dialogue) > 1:
        result.extend(["*这段对白有多个入口。各处前情分别列出，排列顺序不代表播放顺序。*", ""])
    if item.get("registry_only"):
        if assignment:
            result.extend(assignment)
        tid = item.get("special_tape")
        if item.get("rescue_context"):
            result.extend(rescue_note(index, token, title, detail))
        elif item.get("rescue_dialogue") or item.get("rescue_excerpt"):
            result.extend(["*旧版搜救片段。两个视角共用这段原文，任务触发点和播放位置待核实。*", ""])
        elif notes := list(stage_notes(index, token, title, detail)):
            result.extend(notes)
        elif tid:
            name = next(e["tape"]["name"] for e in index.episodes.values() if e.get("tape_id") == tid)
            result.extend([f"*独家视界《{name}》补读，触发时间待核实。*", ""])
            if match := item.get("special_comparison"):
                step = match["step"]
                result.extend(
                    [
                        f"- 任务对照　{title(step)} `{step}`（触发未确认）",
                        "",
                        comparison_note(match, detail=detail),
                        "",
                    ]
                )
                if note := reference(index, progress(index, tid).get(step, {}), detail=detail):
                    result.extend([note + "。", ""])
        else:
            if assignment:
                result.extend(["*按对白内容对照，任务触发方式待核实。*", ""])
            elif not reading_window:
                result.extend(["*仅匹配演出配置。尚未确认调用它的任务或回放。*", ""])
            if any(p.get("city_marks") for p in item.get("dialogue", {}).values()):
                for origin, pair in repair_pairs(index.media).items():
                    if token not in (origin, pair["media"]):
                        continue
                    reply = pair["media"]
                    result.extend(
                        [
                            f"- 修复对照　`{origin}` 的小游戏完成后显示的对象，与 `{reply}` 开头的视线对象一致。"
                            "未确认会自动接话。",
                            "",
                        ]
                    )
                    if detail:
                        tags = "、".join(str(t) for t in pair["shown"])
                        result.extend([f"  小游戏 `{pair['game']}`，显示对象 `{tags}`。", ""])
        for key, step in index.steps.items():
            for clue in step.get("city_clues", ()):
                if clue["media"] != token:
                    continue
                result.extend([f"- 主城场景线索　{title(key)} `{key}`（触发未确认）", ""])
                if tid and (note := reference(index, progress(index, tid).get(key, {}), detail=detail)):
                    result.extend([f"  {note}。", ""])
                if detail:
                    for pos in dict.fromkeys(position_text(mark, side) for mark in clue["actions"]):
                        result.extend([f"  站位 {pos}", ""])
        if detail:
            assets = item.get("assets", {})
            sources = item.get("source_keys") or ([assets[side]] if side in assets else assets.values())
            for source in dict.fromkeys(sources):
                if source:
                    result.extend([f"- `{source}`", ""])
        return result
    for episode in index.episodes.values():
        for pos, entry in enumerate(episode["entries"], 1):
            if entry["media"] == token:
                result.extend([f"回放《{episode['name'] or '未命名回放'}》第 {pos} 项 · `{episode['id']}`", ""])
                if replay_note:
                    result.extend(replay_note(episode["id"], token))
                if detail:
                    neighbors = episode["entries"][max(pos - 2, 0) : pos + 1]
                    labels = []
                    for neighbor in neighbors:
                        label = neighbor.get("name") or (
                            "战斗" if not neighbor.get("media") else media_label(index.media[neighbor["media"]])
                        )
                        labels.append(f"**{label}**" if neighbor is entry else label)
                    result.extend(["本节位置　" + " → ".join(labels), ""])
                    if synopsis := entry.get("description"):
                        result.extend([f"> 回放简介 `{entry['description_key']}`　{synopsis}", ""])
    old = reverse_legacy(index, token, title, detail)
    old.extend(memory_sources(index, token, title, detail))
    result.extend(old)
    uses = set()
    city_seen = set()
    found = False
    for key in index.steps:
        for event in events(index, key):
            if side and event.path.get("route") not in (None, side):
                continue
            if token not in event.calls and token not in event.conditional_calls:
                continue
            found = True
            uses.add((event.flow["id"], event.number))
            signature = key, event.flow["id"], event.number
            if signature in shown:
                continue
            shown.add(signature)
            label = title(key)
            parent = index.steps[key]["parent_name"]
            if parent:
                label = f"{parent} / {label}"
            if event.role == "city":
                hits = city_cues(event.flow)
                for k in event.path["nodes"]:
                    cue = hits.get(k, {})
                    side_call = cue.get("interaction", {}).get("opening", {})
                    if token not in cue.get("calls", ()) and token not in side_call.get("calls", ()):
                        continue
                    identifier = key, event.flow["id"], k
                    if identifier in city_seen:
                        continue
                    city_seen.add(identifier)
                    result.extend([f"- **主城任务**　{label} `{key}`", ""])
                    if prior_dialogue and (context := prior_dialogue.get((key, event.flow["city"]["id"], k))):
                        result.extend("  " + line if line else "" for line in context)
                    if token in side_call.get("calls", ()):
                        result.extend([f"  {opening_text(side_call, detail)}。未确认交谈前一定会播完。", ""])
                    else:
                        result.extend(line for note in cue_text(cue, detail) for line in [f"  {note}", ""])
                    if detail:
                        proof = mode_evidence(index.steps[key], event.flow["city"]["id"])
                        result.extend([f"  {proof}　`{event.flow['script']}` 节点 `{k}`", ""])
                if detail:
                    result.extend([f"  `{path_text(event)}`", ""])
                continue
            result.extend([f"- **{event_label(event)}**　{label} `{key}`", ""])
            sequence = [media_label(index.media[t], detail) for t in event.calls]
            if len(sequence) > 1:
                result.extend(["  " + " → ".join(sequence), ""])
            if detail:
                result.extend([f"  `{event.flow['script']}`　`{path_text(event)}`", ""])
    if not found and not old and not reading_window:
        result.extend(["*尚未找到与任务步骤相连的事件路径。*", ""])
    for fid, flow in index.flows.items():
        if not any(token in n.get("calls", ()) for n in flow["nodes"]):
            continue
        for number, path in enumerate(flow["paths"]):
            if (fid, number) in uses or (side and path.get("route") not in (None, side)):
                continue
            event = Event("nearby", flow, path, number)
            if token not in event.calls:
                continue
            result.extend([f"- 独立事件　`{flow['script']}` · {event.entry['kind']}", ""])
            if detail:
                result.extend([f"  `{path_text(event)}`", ""])
    for flow in index.flows.values():
        members = {}
        for ref in flow["member_bindings"]:
            if ref["media"] != token:
                continue
            for hook in dict.fromkeys(p["event"] for p in ref["paths"]):
                members.setdefault((ref["member"], hook), []).append(ref)
        for (member, hook), calls in members.items():
            result.extend([f"- 场景交互　组 {flow['group']} · 状态 {flow['suite']} · 成员 {member} · {hook}", ""])
            if detail:
                for ref in calls:
                    result.extend(
                        [
                            f"  `{ref['script']}` 节点 `{ref['node']}`　`{ref['variable']}` → `{ref['call']}.{ref['argument']}`",
                            "",
                        ]
                    )
        if detail:
            for node in flow["unplaced"]:
                if token in node.get("calls", ()):
                    result.extend([f"- 未连到入口　`{flow['script']}` 节点 {node['id']}", ""])
    return result
