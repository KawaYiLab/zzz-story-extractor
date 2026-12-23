"""Read old battle boundaries and the separately ordered recording in their own scopes."""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING

from .legacy import Battle, battle, cue_tokens, groups, linked_battles, procedure
from .legacy_order import Anchor, ordered_layers
from .level_dialogue import (
    battle_dialogue,
    in_level_reading,
    interaction_chat,
    macro_label,
    mark_performance,
)
from .level_triggers import cue_condition, trigger_text
from .presentation import media_label

if TYPE_CHECKING:
    from .preview import View


def _id(value: int, detail: bool) -> str:
    return f" `{value}`" if detail else ""


def _mission_name(view: View, number: int) -> str:
    return (view.quests[number].get("name") or view.title(number)) + _id(number, view.detail)


def _labels(view: View, tokens: tuple[str, ...]) -> str:
    return " → ".join(view.label(t) for t in tokens if _visible(view, t))


def _visible(view: View, token: str) -> bool:
    item = view.index.media[token]
    return (
        view.detail or bool(item["lines"]) or bool(item.get("title")) or item["kind"] not in ("Other", "Timeline")
    )


def _movie_alias(view: View, token: str, replay: set[str] | None) -> str | None:
    """Suppress appendix repetition only for the same two tracks and line sequences.

    Some old quest versions swap the two configured roles. Never change the
    separate quest or replay readings, or treat this as an identical trigger.
    """
    item = view.index.media[token]
    if not replay or not item.get("movie") or not item.get("lines"):
        return None

    def tracks(m: dict) -> list:
        return sorted((m["assets"][side], m["movie_lines"][side]) for side in ("M", "F"))

    matches = [
        t
        for t in replay
        if (peer := view.index.media[t]).get("movie")
        and item["movie"]["tracks"] == peer["movie"]["tracks"]
        and tracks(item) == tracks(peer)
    ]
    return matches[0] if len(matches) == 1 else None


def _visible_calls(view: View, stage: dict) -> list[dict]:
    return [cue for cue in stage["calls"] if any(_visible(view, t) for t in cue_tokens([cue]))]


def _in_level(view: View, stage: dict) -> str:
    if switch := stage.get("switch"):
        intro = _labels(view, tuple(f"perform:{n}" for n in switch["prefix"]))
        rest = _labels(view, cue_tokens([switch["alternate"]]))
        return " → ".join(filter(None, (f"（条件播放 {intro}）" if intro else "", rest)))
    groups = []
    for layer in ordered_layers(stage, _visible_calls(view, stage)):
        labels = [_labels(view, cue_tokens([c])) for c in layer]
        groups.append(labels[0] if len(labels) == 1 else "（分开触发，先后未定　" + " / ".join(labels) + "）")
    return " → ".join(groups)


def _witnesses(level: dict, trace: dict) -> list[str]:
    paths = [" → ".join(str(p["value"]) for p in route) for route in trace["routes"] if route]
    result = ["检查点路径　" + "　或　".join(paths), ""] if paths else []
    by_area = {s["area"]: s for s in level["scripts"]}
    for stage in trace["stages"]:
        if not stage["calls"] and not stage.get("ongoing") and not stage.get("interactions"):
            continue
        script = by_area[stage["area"]]
        nodes = {n["id"]: n for n in script["graph"]["nodes"]}
        area = f"区域 `{stage['area']}`" if stage["area"] else "关卡入口"
        result.extend([f"- {area}　`{script['asset']}`", ""])
        if switch := stage.get("switch"):
            result.extend(
                [
                    f"  全局变量 `{switch['variable']}` 为 {switch['when']} 时先播前段，"
                    f"结束后写入 {switch['then']}。为 {switch['then']} 时直接进入共同部分。",
                    "",
                ]
            )
        for cue in stage["calls"]:
            root = nodes[cue["path"][0]]["event"]
            path = " → ".join(map(str, cue["path"]))
            calls = " → ".join(map(str, cue["ids"]))
            result.extend([f"  `{root}`　节点 `{path}`　演出 `{calls}`", ""])
            if trigger := cue_condition(cue, True):
                result.extend([f"  关卡条件　{trigger}", ""])
        for cue in stage.get("interactions", ()):
            root = nodes[cue["path"][0]]["event"]
            path = " → ".join(map(str, cue["path"]))
            result.extend(
                [f"  `{root}`　节点 `{path}`　{macro_label(cue['macro'], True)} → 演出 `{cue['ids'][0]}`", ""]
            )
        for cue in stage.get("ongoing", ()):
            root = nodes[cue["path"][0]]["event"]
            path = " → ".join(map(str, cue["path"]))
            prior = "、".join(f"`{n} / {cue['ports'][cue['path'].index(n)]}`" for n in cue["after"])
            condition = f"　须经过 {prior}" if prior else ""
            result.extend([f"  `{root}`　节点 `{path}`　行进对白 `{cue['group']}`{condition}", ""])
            if trigger := trigger_text(cue.get("triggers", []), True):
                result.extend([f"  关卡条件　{trigger}", ""])
    return result


def boundaries(
    view: View,
    item: Battle,
    *,
    emit: bool = True,
    exclude: set[str] | None = None,
    earlier: set[str] | None = None,
) -> list[str]:
    label = "战斗" if not item.stage else f"第 {item.stage} 段战斗"
    label += _id(item.event, view.detail)
    level = view.index.legacy.get(f"level:{item.level}")
    trace = item.trace(view.index.legacy)
    stages = [s for s in trace.get("stages", ()) if s["calls"]]
    seq = []
    if before := _labels(view, item.before):
        seq.append(before)
    inside = [name for s in stages if (name := _in_level(view, s))]
    if inside:
        label += "中　" + " → ".join(inside)
    seq.append(label)
    if after := _labels(view, item.after):
        seq.append(after)
    result = [" → ".join(seq), ""]
    if view.detail:
        source = f"战斗配置 `{item.event}`，关卡 `{item.level}`"
        if item.group:
            source = f"战斗组 `{item.group}`，" + source
        if item.hooks:
            source = "棋盘事件 " + "、".join(f"`{k}`" for k in item.hooks) + "，" + source
        asset = view.index.legacy[f"battle:{item.event}"]["asset"]
        result.extend([f"{source}，资源 `{asset}`。", ""])
        if level:
            if item.mission and level.get("variants"):
                result.extend([f"按当前委托 `{item.mission}` 判断关卡内的任务条件。", ""])
            result.extend(_witnesses(level, trace))
    if inside and not view.replay:
        result.extend(["*战斗中列出可触发的演出，实际播放取决于交互和关卡条件。*", ""])
    sections = [("战前", item.before)]
    checks = {
        token: dict(area=stage["area"], tokens=[token], **cue)
        for stage in stages if "switch" not in stage for cue in stage["calls"] if cue.get("choice")
        for token in cue_tokens([cue]) if item.tokens.count(token) == 1
    }
    conditions = {
        token: cue_condition(cue, view.detail)
        for stage in stages
        if "switch" not in stage
        for cue in stage["calls"]
        if cue.get("triggers") or cue.get("transfer")
        for token in cue_tokens([cue])
        if item.tokens.count(token) == 1
    }
    for stage in stages:
        heading = "战斗中" + (_id(stage["area"], view.detail) if stage["area"] else "")
        if switch := stage.get("switch"):
            sections.append((heading + " · 条件播放", tuple(f"perform:{n}" for n in switch["prefix"])))
            sections.append((heading, cue_tokens([switch["alternate"]])))
        else:
            layers = ordered_layers(stage, _visible_calls(view, stage))
            if all(len(layer) == 1 for layer in layers):
                sections.append((heading, cue_tokens([layer[0] for layer in layers])))
                continue
            for group, layer in enumerate(layers, 1):
                title = f"{heading} · 第 {group} 组" if len(layers) > 1 else heading
                if len(layer) == 1:
                    sections.append((title, cue_tokens(layer)))
                else:
                    for i, cue in enumerate(layer, 1):
                        sections.append((f"{title} · 触发点 {i}（组内先后未定）", cue_tokens([cue])))
    end_of_level = len(sections)
    sections.append(("战后", item.after))
    if view.context and item.context:
        for stage in trace["stages"] + trace["separate"]:
            side = stage in trace["separate"]
            for cue in (
                stage["calls"] + stage.get("ongoing", []) + stage.get("interactions", []) if side else []
            ) + stage["bubbles"]:
                kind = "独立区域，位置待核实" if side else "战斗环境对白"
                heading = kind + _id(stage["area"] or item.level, view.detail)
                if trigger := trigger_text(cue.get("triggers", []), view.detail):
                    heading += " · " + trigger
                ids = cue_tokens([cue])
                if not emit or view.lines is None:
                    result.extend([f"- {heading}　{_labels(view, ids)}", ""])
                sections.append((heading, ids))
    local = []
    if not view.chapter_scope and emit:
        local = (
            list(battle_dialogue(view.index, item))
            if view.context
            else view.local_cues.get((item.mission, item.event), [])
        )
    grouped = {row["media"] for row in local if interaction_chat(row)}
    if emit and view.lines is not None:
        for pos, (heading, calls) in enumerate(sections):
            # Keep the verified area sequence before post-battle and unplaced material.
            if pos == end_of_level:
                result.extend(in_level_reading(view, local, chapter=False, earlier=earlier))
            visible = []
            for token in calls:
                if view.anchors and (dest := view.cross_chapter.get((item.event, token))):
                    result.extend([f"同一场战斗的原文见下一章回放 [{view.label(token)}]({dest})。", ""])
                    continue
                if (
                    (exclude and token in exclude)
                    or (item.event, token) in view.inserted
                    or (item.event, token) in view.grouped_chats
                    or token in grouped
                    or not _visible(view, token)
                ):
                    continue
                if peer := _movie_alias(view, token, exclude):
                    result.extend(
                        [f"*{view.label(token)}与回放{view.label(peer)}共用两条字幕轨，此处省略重复内容。*", ""]
                    )
                    if (
                        view.detail
                        and view.index.media[token]["movie_lines"] != view.index.media[peer]["movie_lines"]
                    ):
                        result.extend(["两个演出配置的主角轨对应关系不同，本章按录像带配置展示。", ""])
                    continue
                visible.append(token)
            if not visible:
                continue
            result.extend([f"*{heading}*", ""])
            for token in visible:
                result.extend(mark_performance(view, item.event, token))
                if (trigger := conditions.get(token)) and heading.startswith("战斗中"):
                    result.extend([f"*关卡条件 · {trigger}*", ""])
                result.extend(view.dialogue(token, label=view.label(token), cue=checks.get(token)))
    else:
        result.extend(in_level_reading(view, local, chapter=False))
    return result


def mission_view(view: View, mission: int, *, emit: bool = True, exclude: set[str] | None = None) -> list[str]:
    record = view.index.legacy[f"mission:{mission}"]
    result = []
    if view.detail and record.get("client"):
        result.extend([f"空洞配置 `{record['client']}`。", ""])
    battles = list(groups(view.index.legacy, mission))
    for item in battles:
        result.extend(boundaries(view, item, emit=emit, exclude=exclude))
    if not any(b.visible(view.context) or any(battle_dialogue(view.index, b)) for b in battles):
        result.extend(["*未找到已绑定的战斗演出。*", ""])
    elif (
        not view.chapter_scope
        and not view.context
        and any(
            (b.mission, b.event) not in view.local_cues and any(battle_dialogue(view.index, b)) for b in battles
        )
    ):
        result.extend(["*此处还有战斗中的对白与交互，开启上下文可查看。*", ""])
    if view.context and record["board"]:
        result.extend(["**走格子相关战斗**", "", "以下按配置列出，进入条件与相互顺序待核查。", ""])
        # A distinct board event can reuse the same dialogue. Preserve both
        # sets of trigger conditions and avoid printing an identical body twice.
        earlier = set()
        if emit and not view.chapter_scope and view.lines is not None:
            earlier = {
                c["media"]
                for b in battles
                for c in battle_dialogue(view.index, b)
                if view.index.media[c["media"]]["lines"]
            }
        for item in groups(view.index.legacy, mission, board=True):
            result.extend(boundaries(view, item, emit=emit, exclude=exclude, earlier=earlier))
    return result


def _shared_intro(view: View, links: list[dict]) -> list[str]:
    """Two independent missions may read and set the same intro switch."""
    if len(links) < 2:
        return []
    switches = []
    sources = []
    for link in links:
        battles = list(linked_battles(view.index, link))
        if len(battles) != 1:
            return []
        starts = [s["switch"] for s in battles[0].trace(view.index.legacy).get("stages", ()) if "switch" in s]
        if len(starts) != 1:
            return []
        switches.append(starts[0])
        sources.append(battles[0])
    first = switches[0]
    if not all(a[k] == first[k] for a in switches[1:] for k in ("variable", "when", "then", "prefix")):
        return []
    tokens = tuple(f"perform:{n}" for n in first["prefix"])
    title = _labels(view, tokens)
    if not title:
        return []
    note = f"这些委托共用开场{title}。若已播放并保留了完成标记，进入另一项时会跳过这段开场。"
    if view.detail:
        note += f" `{first['variable']}` 为 {first['when']} 时播放，结束后写入 {first['then']}。"
    result = [f"*{note}*", ""]
    if not view.chapter_scope and view.lines is not None:
        for token in tokens:
            if all(b.tokens.count(token) == 1 for b in sources):
                body = view.dialogue(token, label=view.label(token))
                if body:
                    result.extend(body)
                    view.inserted.update((b.event, token) for b in sources)
    return result


def task_view(view: View, key: int) -> list[str]:
    step = view.index.steps[key]
    links = step.get("legacy", ())
    result = []
    children = {s["id"] for s in step.get("subquests", ())}
    if (
        links
        and children
        and all(
            len(ref.get("completed_by", ())) == 1
            and ref["completed_by"][0] in children
            and any(
                child.get("listed_by") == key and child.get("mission") == ref["mission"]
                for child in view.index.steps[ref["completed_by"][0]].get("legacy", ())
            )
            for ref in links
        )
    ):
        # The children below carry the actual conditions and battle text.
        return _shared_intro(view, links)
    if len(links) > 1:
        logic = step["completion"]["logic"]
        if all("condition" in ref for ref in links) and logic in ("any", "all"):
            label = "完成其中一项即可" if logic == "any" else "都需完成，先后未确定"
        else:
            label = "完成条件和先后需另行核实"
        result.extend([f"*以下关联项目并列展示，{label}。*", ""])
    for ref in links:
        if eid := ref.get("recording"):
            relation = "完成条件关联的回放" if step["completion"]["logic"] == "any" else "需完成回放"
            result.extend([f"**{relation}《{view.index.episodes[eid]['name']}》**" + _id(eid, view.detail), ""])
            battles = list(linked_battles(view.index, ref))
            for item in battles:
                if sum(b.archive == item.archive for b in battles) > 1:
                    result.extend(["*同一场回放战斗的可选版本，分别展示。*", ""])
                result.extend(boundaries(view, item, exclude=view.replay))
            continue
        mid = ref["mission"]
        if owner := ref.get("listed_by"):
            result.extend([f"所属任务　{view.resume_label(owner)}", ""])
            if view.anchors:
                episodes = {
                    episode
                    for (episode, _), hits in view.matches.items()
                    if any(hit.task == key and hit.scope == "condition" and hit.mission == mid for hit in hits)
                }
                if len(episodes) == 1:
                    eid = episodes.pop()
                    name = view.index.episodes[eid]["name"]
                    result.extend([f"[查看回放《{name}》](#episode-{eid})", ""])
            if view.detail:
                result.extend(
                    [
                        f"父步骤 `{owner}` 列出委托 `{mid}`，本子任务的条件 `{ref['condition']}` 检查该委托已完成。",
                        "",
                    ]
                )
        else:
            label = "完成条件关联的委托" if "condition" in ref else "主城配置关联的委托"
            result.extend([f"**{label}**　{_mission_name(view, mid)}", ""])
        for item in linked_battles(view.index, ref) if view.anchors else ():
            if dest := view.interaction_links.get((key, item.event)):
                stage = f"第 {item.stage} 段" if len(view.index.legacy[f"mission:{mid}"]["groups"]) > 1 else ""
                result.extend([f"[查看{stage}战斗中的对白与交互](#{dest})", ""])
        if view.detail and ref.get("condition_kind") == 3010:
            result.extend(
                [
                    f"条件 `{ref['condition']}`（类型 `3010`）检查该委托的状态 `3`，编号与本步的主城委托列表一致。",
                    "",
                ]
            )
        if ref.get("matched_group"):
            episode = view.index.episodes[ref["matched_episode"]]
            result.extend([f"*回放《{episode['name']}》的解锁条件和演出指向这一段，具体触发仍待核实。*", ""])
            for item in linked_battles(view.index, ref):
                result.extend(boundaries(view, item, exclude=view.replay))
            continue
        if ref.get("other_steps"):
            result.extend(["*这项委托跨多个步骤，尚未确定每一步对应哪场战斗。*", ""])
        if ref.get("completed_by") and not ref.get("other_steps"):
            titles = "、".join(view.title(i) + _id(i, view.detail) for i in ref["completed_by"])
            result.extend([f"委托的完成条件见「{titles}」。", ""])
            continue
        if ref.get("other_steps") and view.replay:
            continue
        result.extend(mission_view(view, mid, exclude=view.replay))
    return result


def opening_view(view: View, episodes: list[int], *, intro_only: bool = False) -> list[str]:
    result = (
        ["## 开场", ""]
        if intro_only
        else ["# 开场流程", "", "按开场配置的后继关系排列。含战斗的段落由对应的回放条目补足原文。", ""]
    )
    it = iter(episodes)
    for pos, row in enumerate(procedure(view.index.legacy), 1):
        value = row["value"]
        if row["kind"] == 1:
            if intro_only:
                break
            eid = next(it)
            if view.detail:
                result.extend([f"流程 `{row['id'].split(':')[1]}` → 回放战斗 `{value}` → 回放 `{eid}`", ""])
            result.extend(view.episode(eid))
        elif row["kind"] == 2 and "perform:" + value in view.index.media:
            token = "perform:" + value
            item = view.index.media[token]
            asset = item.get("assets", {}).get(view.side or "M", "")
            result.extend([f"### {pos} · 开场动画" + _id(int(value), view.detail), ""])
            if view.detail:
                result.extend([f"`{asset}`", ""])
            if item["lines"]:
                result.extend(view.dialogue(token))
        elif row["kind"] == 4 and value.endswith(".mp4"):
            result.extend([f"### {pos} · 开场视频", ""])
            if view.lines is not None:
                result.extend(["*此段没有可核验的中文字幕。*", ""])
            if view.detail:
                result.extend([f"`{value}`", ""])
        else:
            result.extend([f"### {pos} · 未解析的开场条目", ""])
    return result


def episode_notes(view: View, eid: int, hits: dict[tuple[int, int], list[Anchor]]) -> list[str]:
    """Explain the association once per battle. Keep the replay body in archive order."""
    result = []
    bucket = defaultdict(list)
    for pos, entry in enumerate(view.index.episodes[eid]["entries"]):
        for ref in hits.get((eid, pos), ()):
            stamp = ref.battle.archive or ref.battle.event
            bucket[stamp].append((pos, ref, entry))
    for stamp, items in bucket.items():
        strongest = next((ref for _, ref, _ in items if ref.scope == "condition"), items[0][1])
        if strongest.scope == "opening":
            name = "开场流程"
        elif strongest.scope == "board":
            name = "走格子版本的关联战斗（是否经过取决于路线）"
        elif strongest.scope == "interlude":
            name = "跨章节的旅程委托"
            if strongest.task:
                name = view.index.steps[strongest.task].get("parent_name") or name
        elif strongest.scope == "archive":
            name = "回放战斗"
        elif strongest.scope in {"condition", "aligned"} and strongest.task:
            name = f"任务「{view.title(strongest.task)}」" + _id(strongest.task, view.detail)
            if strongest.scope == "aligned":
                name += "（按回放条件推定）"
        else:
            name = "委托配置"
        if strongest.mission:
            name += f" · {_mission_name(view, strongest.mission)}"
        if view.detail:
            if strongest.battle.archive:
                name += f" · 回放战斗 `{stamp}`"
            else:
                name += f" · 战斗 `{stamp}`"
        parts = []
        for side, when in (("before", "战前"), ("during", "战斗中"), ("after", "战后")):
            titles = {
                pos: entry.get("name") or media_label(view.index.media[entry["media"]])
                for pos, ref, entry in items
                if ref.when == side
            }
            if titles:
                parts.append(when + " " + "、".join(f"《{t.strip('《》')}》" for t in titles.values()))
        result.extend(["*" + name + "　" + "，".join(parts) + "*", ""])
    return result


def reverse_legacy(index, token: str, title, detail: bool) -> list[str]:
    result = []
    attached = defaultdict(set)
    for key, step in index.steps.items():
        for ref in step.get("legacy", ()):
            for item in linked_battles(index, ref):
                if token in item.visible(True):
                    attached[item.event].add(key)
    for tag in index.legacy:
        if not tag.startswith("battle:"):
            continue
        event = battle(index.legacy, int(tag.split(":")[1]))
        if token not in event.visible(True):
            continue
        trace = event.trace(index.legacy)
        interaction = any(token in cue_tokens(s.get("interactions", [])) for s in trace.get("stages", ()))
        ctx = "关卡交互" if interaction else "行进对白" if token.startswith("ongoing:") else "环境或独立区域"
        kinds = "、".join(
            label
            for seq, label in (
                (event.before, "战前"),
                (event.during, "战斗中"),
                (event.after, "战后"),
                (event.context, ctx),
            )
            if token in seq
        )
        label = f"- 战斗 `{event.event}` · {kinds}"
        if attached[event.event]:
            label += "　关联步骤 " + "、".join(f"{title(k)} `{k}`" for k in sorted(attached[event.event]))
        if detail:
            label += f" · 关卡 `{event.level}`"
        if token in event.during or token in event.context:
            for stage in trace["stages"] + trace["separate"]:
                for cue in (
                    stage["calls"] + stage["bubbles"] + stage.get("ongoing", []) + stage.get("interactions", [])
                ):
                    if token in cue_tokens([cue]):
                        if macro := cue.get("macro"):
                            label += " · " + macro_label(macro, detail)
                        if detail:
                            area = f"区域 `{stage['area']}`" if stage["area"] else "关卡入口"
                            label += f" · {area} 节点 `{cue['node']}`"
                            for prior in cue.get("after", ()):
                                label += f" · 须经过 `{prior} / {cue['ports'][cue['path'].index(prior)]}`"
                        if trigger := cue_condition(cue, detail):
                            label += f" · 关卡条件 {trigger}"
        result.extend([label, ""])
    return result
