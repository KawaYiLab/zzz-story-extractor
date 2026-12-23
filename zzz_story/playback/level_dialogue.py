"""Keep interruptible in-level exchanges attached to their own battle and area."""

from __future__ import annotations

from graphlib import CycleError, TopologicalSorter
from itertools import groupby

from .legacy import Battle, battle, cue_tokens, direct, groups, linked_battles
from .level_triggers import trigger_text


def _by_depth(stage: dict, cues: list):
    conditional = {node: group for group in stage.get("thresholds", ()) for node in group["nodes"]}
    # Wait groups are a presentation boundary. They never add callbacks to
    # the evidence or imply an order between the independent interactions.
    depth = {c["node"]: len(c["after"]) for c in cues}
    parents = {}
    for cue in cues:
        waited = {v["after"]["node"] for g in cue.get("waits", ()) for v in g["inputs"]}
        parents[cue["node"]] = depth.keys() & (set(cue["after"]) | waited)
    try:
        ordered = list(TopologicalSorter(parents).static_order())
    except CycleError:
        # A repeated visit in a cyclic area cannot be linearized by a wait.
        ordered = []
    for node in ordered:
        if parents[node]:
            depth[node] = max(depth[node], 1 + max(depth[k] for k in parents[node]))
    # Keep immediate calls at a given depth together, followed by
    # independently armed thresholds on each individually verified entity.
    for _, group in groupby(
        sorted(cues, key=lambda c: depth[c["node"]]),
        key=lambda c: depth[c["node"]],
    ):
        grouped = {}
        for cue in group:
            if bundle := conditional.get(cue["node"]):
                grouped.setdefault(tuple(bundle["nodes"]), {})[cue["node"]] = cue
            else:
                yield cue, None
        for order, members in grouped.items():
            for n in order:
                yield members[n], conditional[n]


def _reading_order(stage: dict, cues: list, followups: set[int]):
    """Read a dependent response with its interaction, without moving any prerequisites."""
    ordered = list(_by_depth(stage, cues))
    predecessors = {v["node"]: pos for pos, (v, _) in enumerate(ordered)}
    for next_cue, pair in list(ordered):
        if next_cue["node"] not in followups or not next_cue.get("after") or next_cue.get("waits"):
            continue
        prior = next_cue["after"][-1]
        if prior not in predecessors or predecessors[prior] >= predecessors[next_cue["node"]]:
            continue
        left = predecessors[prior]
        if not ordered[left][0].get("macro") or any(predecessors.get(n, -1) > left for n in next_cue["after"]):
            continue
        # Never choose between several responses off the same interaction.
        if (
            sum(bool(v.get("after")) and v["after"][-1] == prior and v["node"] in followups for v, _ in ordered)
            != 1
        ):
            continue
        ordered.insert(left + 1, ordered.pop(predecessors[next_cue["node"]]))
        predecessors = {v["node"]: pos for pos, (v, _) in enumerate(ordered)}
    return ordered


def interaction_chat(cue: dict) -> bool:
    """An ordinary chat displayed alongside its in-level interaction."""
    return bool(cue.get("followup") or cue.get("prerequisite"))


def battle_dialogue(index, battle: Battle):
    for stage in battle.trace(index.legacy).get("stages", ()):
        cues = [*stage.get("ongoing", ()), *stage.get("interactions", ())]
        if not cues:
            continue
        calls = [*stage["calls"], *cues]
        if switch := stage.get("switch"):
            calls.append(switch["alternate"])
        nodes = {v["node"]: v for v in calls}
        # Read a normal chat together with the interaction gating it. A lone
        # prerequisite can also move here without splitting a longer sequence.
        followups = set()
        prerequisites = set()
        if stage.get("interactions") and "switch" not in stage:
            required = {node for call in stage["interactions"] for node in call["after"]}
            for cue in stage["calls"]:
                prior = not cue.get("after") and len(battle.tokens) == 1 and cue["node"] in required
                if not (prior or cue.get("after")) or len(cue["ids"]) != 1:
                    continue
                token = cue_tokens([cue])[0]
                item = index.media[token]
                if item.get("kind") != "Chat" or "dialogue" not in item or battle.tokens.count(token) != 1:
                    continue
                if any(e["media"] == token for r in index.episodes.values() for e in r["entries"]):
                    continue
                if prior:
                    prerequisites.add(cue["node"])
                    cues.append({**cue, "after": []})
                else:
                    followups.add(cue["node"])
                    cues.append(cue)
        # The path is only one witness. Only the callbacks that cannot
        # be bypassed constrain the partial order.
        for cue, thresholds in _reading_order(stage, cues, followups):
            extra = {}
            if macro := cue.get("macro"):
                level = index.legacy[f"level:{battle.level}"]
                script = next(s for s in level["scripts"] if s["area"] == stage["area"])
                template = script["graph"]["templates"][str(macro["ref"])]
                extra = {"macro": macro, "asset": script["asset"], "source": template["source"]}
            if cue["node"] in followups:
                extra["followup"] = True
            if cue["node"] in prerequisites:
                extra["prerequisite"] = True
            if cue.get("waits"):
                extra["waits"] = cue["waits"]
            after = []
            for source in cue["after"]:
                previous = nodes[source]
                out = cue["ports"][cue["path"].index(source)]
                record = {"node": source, "callback": out, "tokens": list(cue_tokens([previous]))}
                if "macro" in previous:
                    record["macro_output"] = previous["macro"]["completed"][out]
                    test = previous["macro"].get("choice")
                    if test and test["finish"] == out:
                        record["game"] = test["game"]
                after.append(record)
            yield {
                "mission": battle.mission,
                "event": battle.event,
                "level": battle.level,
                "area": stage["area"],
                "media": cue_tokens([cue])[0],
                "node": cue["node"],
                "path": cue["path"],
                "ports": cue["ports"],
                "after": after,
                "triggers": cue.get("triggers", []),
                **extra,
                **({"threshold_group": thresholds} if thresholds else {}),
            }


def _task_battles(index, keys):
    for key in dict.fromkeys(keys):
        for link in index.steps[key].get("legacy", ()):
            if not direct(link) or "mission" not in link:
                continue
            for encounter in linked_battles(index, link):
                yield key, link["condition"], encounter


def task_dialogue(index, keys):
    """Exclude board alternatives, unplaced areas and ambiguously shared missions."""
    for key, condition, encounter in _task_battles(index, keys):
        for cue in battle_dialogue(index, encounter):
            yield {"step": key, "condition": condition, **cue}


def requested_dialogue(index, keys, *, event=None, mission=None):
    """Only a requested event, mission or directly linked task gets the area dialogue by default."""
    if event is not None:
        events = [battle(index.legacy, event)]
    elif mission is not None:
        events = groups(index.legacy, mission)
    else:
        events = (item for _, _, item in _task_battles(index, keys))
    return {(b.mission, b.event): list(battle_dialogue(index, b)) for b in events}


def anchor(cue: dict) -> str:
    return f"battle-{cue['step']}-{cue['event']}"


def related_battles(view, cues: list[dict]) -> dict:
    """Jump from a replay to the same battle, never to an inferred instant within it."""
    by_event = {(r["step"], r["event"]): r for r in cues}
    view.interaction_links = {key: anchor(cue) for key, cue in by_event.items()}
    links = {}
    battles = {
        key: battle(view.index.legacy, row["event"], mission=row["mission"]) for key, row in by_event.items()
    }
    for row in cues:
        if not row["after"]:
            continue
        token = row["after"][-1]["tokens"][-1]
        owner = battles[row["step"], row["event"]]
        if owner.tokens.count(token) == 1 and token in owner.during:
            view.battle_targets[row["event"], token] = []
    for (episode, pos), hits in view.matches.items():
        for hit in hits:
            if hit.scope != "condition" or not (cue := by_event.get((hit.task, hit.battle.event))):
                continue
            name = view.quests[cue["mission"]].get("name") or view.title(hit.task)
            links.setdefault(episode, {})[anchor(cue)] = name
            token = view.index.episodes[episode]["entries"][pos]["media"]
            key = hit.battle.event, token
            if hit.when == "during" and key in view.battle_targets:
                view.battle_targets[key].append(f"entry-{episode}-{pos}")
    return {eid: [f"[{name}](#{a})" for a, name in refs.items()] for eid, refs in links.items()}


def mark_performance(view, event: int, token: str) -> list[str]:
    """Point to the actual chapter rendering, including an inserted on-site exchange."""
    if not view.anchors or (event, token) not in view.battle_targets:
        return []
    references = view.battle_targets[event, token]
    target = f"level-{event}-{token.replace(':', '-')}-{len(references)}"
    references.append(target)
    return [f'<a id="{target}"></a>', ""]


def _point(row, node):
    return f"{anchor(row)}-{row['area']}-{node}"


def threshold_anchor(row: dict) -> str:
    return (
        f"{anchor(row)}-{row['area']}-health-{row['threshold_group']['split']}-{row['threshold_group']['writer']}"
    )


def _dependency(view, row: dict, labels: dict) -> str:
    if not row["after"]:
        return ""
    # All predecessors are retained in the index. The nearest forced
    # callback is enough for a readable caption.
    prev = row["after"][-1]
    if not view.detail and row.get("macro"):
        prev = next(
            (
                p
                for p in reversed(row["after"])
                if p["node"] in labels or view.index.media[p["tokens"][-1]].get("lines")
            ),
            None,
        )
        if prev is None:
            return ""
    targets = []
    if prev["node"] in labels:
        name = "本区域的片段 " + labels[prev["node"]]
        if view.anchors and "step" in row:
            targets = [_point(row, prev["node"])]
    else:
        token = prev["tokens"][-1]
        name = view.label(token)
        targets = view.battle_targets.get((row["event"], token), ())
        if view.anchors and not targets and (dest := view.cross_chapter.get((row["event"], token))):
            name = f"[{name}]({dest})"
    if len(targets) == 1:
        name = f"[{name}](#{targets[0]})"
    return f"　*要等{name}结束后才可能触发*"


def _wait_labels(view, row, labels):
    for group in row.get("waits", ()):
        points = []
        for flag in group["inputs"]:
            source = flag["after"]["node"]
            if source not in labels:
                continue
            point = "片段 " + labels[source]
            if view.anchors and "step" in row:
                point = f"[{point}](#{_point(row, source)})"
            if view.detail:
                point += f" `{flag['name']}`（写入 {flag['write']}，等待 {flag['wait']}）"
            points.append(point)
        if len(points) == len(group["inputs"]):
            yield f"**调查进度汇合**　{'、'.join(points)} 分别关联这里的 {len(points)} 路等待，调查点之间的顺序未确定。"
            yield ""


def macro_label(macro: dict, detail: bool) -> str:
    text = "与场景对象交互后" if macro["requires_interaction"] else "关卡脚本调用"
    if detail:
        witnesses = []
        for w in macro["witnesses"]:
            calls = " → ".join(f"`{key}.OnInteract`" for key in w["interact"])
            end = f"`{w['call']} / {w['kind']}.{w['field']}`"
            witnesses.append(calls + " → " + end if calls else end)
        text += f"　`{macro['name']}`　" + " 或 ".join(witnesses)
    return text


def in_level_reading(view, cues: list[dict], *, chapter: bool, earlier: set[str] | None = None) -> list[str]:
    if not cues:
        return []
    heading = "战斗中的行进对白与关卡交互" if any(c.get("macro") for c in cues) else "战斗中的行进对白"
    header = "## " + heading if chapter else f"**{heading}**"
    result = [
        header,
        "",
        "按关卡入口和检查点分区。每组内部按配置次序阅读。片段编号只供对照，实际触发取决于战斗进度和玩家行动。",
        "",
    ]
    for (step, event), batch in groupby(cues, key=lambda r: (r.get("step"), r["event"])):
        batch = list(batch)
        if chapter:
            if view.anchors:
                result.extend([f'<a id="{anchor(batch[0])}"></a>', ""])
            name = view.quests[batch[0]["mission"]].get("name") or view.title(step)
            result.extend([f"### {name} · {view.resume_label(step)}", ""])
        for ordinal, (area, group) in enumerate(groupby(batch, key=lambda r: r["area"]), 1):
            group = list(group)
            title = f"区域 {ordinal}" if area else "关卡入口"
            if view.detail:
                title += f"　战斗 {event} · 关卡 {group[0]['level']} · 区域 {area}"
            result.extend([f"**{title}**", ""])
            labels = {cue["node"]: str(n) for n, cue in enumerate(group, 1)}
            first = {}
            for cue in group:
                result.extend(_wait_labels(view, cue, labels))
                if (thresholds := cue.get("threshold_group")) and thresholds["nodes"][0] == cue["node"]:
                    if chapter and view.anchors:
                        result.extend([f'<a id="{threshold_anchor(cue)}"></a>', ""])
                    result.extend(
                        [
                            f"*以下 {len(thresholds['nodes'])} 段监听同一目标，按生命值逐步下降时的阈值排列。"
                            "一次跨过多个阈值时，实际播放顺序待核实。*",
                            "",
                        ]
                    )
                if chapter and view.anchors:
                    result.extend([f'<a id="{_point(cue, cue["node"])}"></a>', ""])
                caption = "片段 " + labels[cue["node"]]
                if view.detail:
                    caption += "　" + view.label(cue["media"])
                hint = _dependency(view, cue, labels)
                if any("game" in v for v in cue["after"]):
                    hint += "　*小游戏结束后*"
                if macro := cue.get("macro"):
                    hint += f"　*{macro_label(macro, view.detail)}*"
                if view.detail and cue.get("after"):
                    hint += "　须经过 " + "、".join(
                        f"`{p['node']} / {p.get('macro_output', p['callback'])}`" for p in cue["after"]
                    )
                if needed := trigger_text(cue["triggers"], view.detail):
                    hint += f"　*关卡条件 · {needed}*"
                identity = event, area, cue["node"], cue["media"]
                if earlier and cue["media"] in earlier:
                    result.extend([f"**{caption}**{hint}　与上方委托战斗共用同一段原文。", ""])
                    continue
                if view.anchors and (dest := view.inline_nodes.get(identity) or view.cross_chapter.get(identity)):
                    result.extend([f"**{caption}**{hint}　[回到两段回放之间的原文]({dest})。", ""])
                    continue
                if cue["media"] in first:
                    other = first[cue["media"]]
                    label = "本区域的片段 " + labels[other]
                    if chapter and view.anchors:
                        label = f"[{label}](#{_point(cue, other)})"
                    result.extend([f"**{caption}**{hint}　另一触发点，原文同{label}。", ""])
                    continue
                first[cue["media"]] = cue["node"]
                if view.lines is not None:
                    context = cue if cue.get("macro", {}).get("choice") else None
                    body = view.dialogue(cue["media"], label=caption, cue=context)
                    if body:
                        body[0] += hint
                    result.extend(body)
                else:
                    result.extend([caption + hint, ""])
    return result
