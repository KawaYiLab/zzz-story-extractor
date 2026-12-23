"""Assemble checked reading sections. No changes to replay entries or trigger graphs."""

from __future__ import annotations

from collections import defaultdict
from itertools import chain

from zzz_story.playback.city_route import require
from zzz_story.playback.city_travel import _adjacent
from zzz_story.playback.epilogue_reading import attach_decision, routed_lines
from zzz_story.playback.field_reading import attach_field_reading
from zzz_story.playback.level_triggers import trigger_text
from zzz_story.playback.preview import View, letter_text
from zzz_story.playback.reading_sources import (
    level_sources,
    source_scene,
    transition_continuations,
    validate_positions,
)

from .reading_plan import Aside


def _token(key):
    return f"perform:{key}" if isinstance(key, int) else key


def _evidence(entries, records, tasks):
    facts = {}
    for entry in entries:
        pos = {
            k: entry[k]
            for k in (
                "episode",
                "position",
                "episode_name",
                "replay_gate",
                "entry",
                "unlock_interval",
            )
            if k in entry
        }
        token = entry["entry"]["media"]
        if token is None:
            kind = "battle" if entry["kind"] == "Battle" else "gap"
            require(entry["kind"] in ("Battle", "Unknown"), "无媒体回放的类型不明")
            key = f"{kind}:{entry['entry']['archive_id']}"
            require(key not in facts, "回放占位重复")
            facts[key] = {"replay" if kind == "battle" else "gap": pos}
        else:
            require(token not in facts, "同一演出有多个回放位置，需按位置逐项核对")
            facts[token] = dict(
                replay=pos,
                **{k: entry[k] for k in ("battle_link", "order_to_next") if k in entry},
            )
    for row in records:
        if row.get("route"):
            continue
        if row["record_type"] == "scene":
            if set(row["relations"]["task_steps"]).isdisjoint(tasks):
                continue
            facts.setdefault(row["media"], {})["city"] = dict(
                steps=row["relations"]["task_steps"],
                targets=row["target_matches"],
                sources=row["sources"],
                context_only=True,
            )
        elif row["step"] not in tasks:
            continue
        for comparison in row.get("comparisons", ()):
            for scene in comparison["scenes"]:
                facts.setdefault(scene["media"], {})["review"] = dict(
                    steps=comparison["steps"],
                    title=comparison["title"],
                    sources=scene["sources"],
                    context_only=True,
                    trigger_verified=False,
                    **{
                        k: scene[k]
                        for k in ("speech", "contact", "effects")
                        if scene.get(k)
                    },
                    **{
                        k: comparison[k]
                        for k in ("shared_visibility", "joins_at", "reference")
                        if k in comparison
                    },
                )
    for key, task in tasks.items():
        if message := task.get("message_review"):
            facts[f"message:{message['group']}"] = dict(
                message=dict(
                    step=key, **message, context_only=True, trigger_verified=False
                )
            )
        for script in task.get("city_scripts", ()):
            for call in script["calls"]:
                for token in call["calls"]:
                    facts.setdefault(token, {}).setdefault("city_calls", []).append(
                        dict(
                            step=key,
                            graph=script["graph"],
                            node=call["node"],
                            paths=call["paths"],
                        )
                    )
    return facts


def _between(entries):
    inserts = defaultdict(list)
    for entry in entries:
        for group in entry.get("between", ()):
            # Each group shares a pair of endpoints. No ordering across groups.
            data = {k: v for k, v in group.items() if k != "calls"}
            for cue in group["calls"]:
                for token in cue["tokens"]:
                    inserts[entry["entry"]["media"]].append(
                        (token, dict(between={**data, **cue}))
                    )
    return inserts


def _placed(index, routes, keys, facts, inserts, bridges):
    blocks = []
    for item in keys:
        grouped = isinstance(item, Aside)
        ids = item.media if grouped else (item,)
        group = []
        for key in ids:
            token = _token(key)
            proof = facts[token]
            if "gap" in proof or token.startswith("battle:"):
                scene = dict(
                    media=None,
                    kind="Unknown" if "gap" in proof else "Battle",
                    routes={"F": [], "M": []},
                    facts=proof,
                )
            elif "message" in proof:
                scene = dict(
                    media=token,
                    kind="Message",
                    routes={
                        side: [line["config"] for line in thread["route"]]
                        for side, thread in proof["message"]["routes"].items()
                    },
                    facts=proof,
                )
            else:
                scene = source_scene(index, token, routes, proof)
                if token in bridges:
                    proof["continuation"] = bridges[token]
            group.append(scene)
        blocks.append(
            dict(
                kind=item.kind if grouped else "reading",
                folded=grouped and item.kind != "unordered",
                title=item.title if grouped else "",
                scenes=group,
            )
        )
        if len(group) == 1 and (extra := inserts.get(group[0]["media"])):
            blocks.append(
                dict(
                    kind="between",
                    folded=True,
                    title="此处的关卡对白",
                    scenes=[source_scene(index, k, routes, ev) for k, ev in extra],
                )
            )
    return blocks


def _destination(tasks, section, scene, city):
    """An exit names a destination, not the step which launched the chat."""
    token = scene["media"]
    require(len(city["steps"]) == 1, f"{token} 的转场目标不唯一")
    dest = city["steps"][0]
    exits = [
        a
        for c in tasks[dest]["context_evidence"]
        if c["media"] == token
        for a in c["actions"]
    ]
    require(
        len(exits) == 1 and exits[0]["action"] == "exit", f"{token} 缺少唯一的退出动作"
    )
    path = [section.steps[-1]]
    while path[-1] != dest:
        following = _adjacent(tasks, path[-1])
        require(
            following is not None and following not in path,
            f"{token} 的转场目标与主城任务链不符",
        )
        path.append(following)
    if len(path) > 2:
        # A non-adjacent destination needs both the exact transition and
        # an independently matched opening line within the current window.
        match = scene["facts"].get("continuation")
        require(
            match
            and match["transition"] == exits[0]["value"]
            and match["following"]
            in [_token(n) for n in section.sequence if not isinstance(n, Aside)]
            and all(
                match.get("routes", {}).get(s, {}).get("at")
                in exits[0]["nodes"].get(s, ())
                for s in ("F", "M")
            ),
            f"{token} 跨步骤转场缺少双视角的同场原文",
        )
    city["scope"] = (
        "next_step_destination" if len(path) == 2 else "later_step_destination"
    )
    city["destination_path"] = path


def _check_calls(window):
    ordered = [s["media"] for b in window["blocks"] for s in b["scenes"]]
    for task in window["tasks"]:
        for script in task.get("city_scripts", ()):
            calls = {c["node"]: c["calls"] for c in script["calls"]}
            for tokens in calls.values():
                require(set(tokens) <= set(ordered), "主城脚本调用不在所属任务段")
            for before, after in script["precedes"]:
                require(
                    all(
                        ordered.index(x) < ordered.index(y)
                        for x in calls[before]
                        for y in calls[after]
                    ),
                    "顺读与主城脚本先后不符",
                )


def windows(
    chapter,
    plan,
    index,
    routes,
    records,
    tasks,
    entries,
    levels,
    continuations,
    *,
    external=None,
):
    facts = _evidence(entries, records, tasks)
    seq = [
        _token(k)
        for section in plan
        for item in section.sequence
        for k in (item.media if isinstance(item, Aside) else (item,))
    ]
    if set(seq) != set(facts) or len(seq) != len(set(seq)):
        return []
    for start, bridge in continuations.items():
        if start not in seq:
            continue
        dest = bridge["following"]
        if dest not in seq or seq.index(dest) < seq.index(start):
            return []
    inserts = _between(entries)
    result = []
    for number, section in enumerate(plan, 1):
        if not set(section.steps) <= tasks.keys():
            return []
        keys = (
            "step",
            "parent",
            "parent_name",
            "title",
            "city_path",
            "activation",
            "completion",
            "resume",
            "subtask_of",
            "handoff",
            "checkpoints",
            "clue_gates",
            "journey_milestones",
            "city_scripts",
            "count_objective",
            "encounters",
            "commissions",
            "photo",
            "guide_gates",
        )
        row = dict(
            chapter=chapter,
            position=number,
            step=section.steps[0] if section.steps else None,
            steps=list(section.steps),
            title=section.title,
            note=section.note,
            context_only=True,
            tasks=[
                {k: tasks[q][k] for k in keys if k in tasks[q]} for q in section.steps
            ],
            blocks=_placed(
                index, routes, section.sequence, facts, inserts, continuations
            ),
        )
        if section.joins_at:
            row["joins_at"] = section.joins_at
        if section.scene_break:
            start, label = section.scene_break
            require(start in section.sequence, "分场标题没有对应的正文")
            row["scene_break"] = dict(media=_token(start), label=label)
        if not section.steps:
            first = row["blocks"][0]["scenes"][0]["facts"]["replay"]
            row["anchor"] = f"episode-{first['episode']}-{first['position']}"
            row["scope"] = "archive_only"
        witnesses = [v for s in section.steps for v in levels.get(s, ())]
        if witnesses:
            row["level_calls"] = witnesses
        for block in row["blocks"]:
            for scene in block["scenes"]:
                evidence = scene["facts"]
                if evidence.get("battle_link", {}).get("scope") == "interlude":
                    battle = evidence["battle_link"]
                    if (
                        not external
                        or len(battle["tasks"]) != 1
                        or battle["tasks"][0] not in external
                    ):
                        return []
                    ref = external[battle["tasks"][0]]
                    evidence["external_task"] = {
                        k: ref[k]
                        for k in (
                            "step",
                            "chapter",
                            "title",
                            "parent",
                            "commissions",
                            "completion",
                        )
                    }
                if message := evidence.get("message"):
                    require(message["step"] in section.steps, "消息不在原核对区间")
                if review := evidence.get("review"):
                    require(
                        set(review["steps"]).intersection(section.steps),
                        "人工对照的任务区间不相交",
                    )
                if city := evidence.get("city"):
                    if set(city["steps"]).isdisjoint(section.steps):
                        _destination(tasks, section, scene, city)
        _check_calls(row)
        result.append(row)
    markers = index.diagnostics.get("city_objectives", {}).get("checkpoints", ())
    validate_positions(result, entries, tasks, markers)
    return result


def _heading(scene):
    facts = scene["facts"]
    if replay := facts.get("replay"):
        name = replay["entry"].get("name")
        return f"《{name}》" if name else ""
    if "gap" in facts:
        return "回放缺口"
    return ""


def _provenance(facts):
    if "level" in facts:
        return "level_interval" if len(facts["level"]["bounds"]) == 2 else "level_one_sided"
    if "gap" in facts:
        return "gap"
    if "city_calls" in facts:
        return "city_script"
    if "message" in facts:
        return "message_review"
    if "between" in facts:
        return "battle_interval"
    if "battle_link" in facts:
        return "battle"
    if "replay" in facts:
        return "battle_slot" if facts["replay"]["entry"]["media"] is None else "replay"
    if "city" in facts:
        return "city_context"
    return "manual_review"


def _anchor(row):
    return "route-" + str(row.get("anchor", row["step"]))


def _field_caption(block, pos, scene):
    cue = scene["facts"]["level"]
    label = []
    if cue.get("waits"):
        count = len(cue["waits"][0]["inputs"])
        label.append(f"{count} 路调查进度汇合后")
    elif cue.get("independent"):
        label.append("另一个交谈点，未接入汇合条件")
    elif cue.get("wait_input"):
        label.append("调查进度之一")
    if event := trigger_text(cue.get("triggers", ()), False):
        label.append(event)
    if any("game" in step for step in cue.get("after", ())):
        label.append("小游戏结束后")
    if cue.get("macro", {}).get("requires_interaction") and not any("交互" in t for t in label):
        label.append("与场景对象交互")
    if cue.get("other_calls"):
        label.append("多个入口共用这段对白")
    if not block["ordered"] and cue.get("predecessors") and not cue.get("waits"):
        local = [(v["area"], v["node"], v["media"]) for v in cue["predecessors"] if v["proof"]["kind"] in {"wait", "dispatch", "finish"}]
        parents = [
            i for i, s in enumerate(block["scenes"][:pos - 1], 1)
            if (s["facts"]["level"]["area"], s["facts"]["level"]["node"], s["media"]) in local
        ]
        if parents:
            label.append("承接片段 " + "、".join(map(str, parents)))
    if not label and (len(block["scenes"]) == 1 or block["ordered"]):
        return ""
    title = "行进对白" if scene["kind"] == "Ongoing" else "关卡对白"
    if len(block["scenes"]) > 1:
        title = f"片段 {pos}" if not block["ordered"] else title
    return f"**{title}**" + ("　*" + " · ".join(label) + "*" if label else "")


def _supplement(view, row):
    """Keep wider intervals outside the sequence, even with a known lower limit."""
    titles = {s["media"]: _heading(s) for b in row["blocks"] for s in b["scenes"]}
    for block in row.get("level_supplements", ()):
        yield f"<details><summary>{block['title']}</summary>"
        yield ""
        yield "*以下片段独立补读，显示位置不代表在本段末尾播放。*"
        yield ""
        for pos, scene in enumerate(block["scenes"], 1):
            level = scene["facts"]["level"]
            marks = [
                titles[b["media"]] + ("之后" if k == "lower" else "之前")
                for k, b in level["bounds"].items() if titles.get(b["media"])
            ]
            if marks:
                yield "*" + "，".join(marks) + "*"
                yield ""
            if caption := _field_caption(block, pos, scene):
                yield caption
                yield ""
            yield from view.dialogue(scene["media"], label=None)
        yield "</details>"
        yield ""


def _interval_notes(scenes):
    """Scope uncertainty to one group of peers. Never sort by area ID or node ID."""
    cues = [s["facts"]["between"] for s in scenes]
    places = {(c["event"], c["area"]) for c in cues}
    positions = [c.get("area_order") for c in cues]
    notes = {}
    if len(places) > 1:
        if len({c["event"] for c in cues}) == 1 and all(positions) and positions == sorted(positions):
            for i in range(1, len(cues)):
                if positions[i] != positions[i - 1]:
                    notes[i] = ["**进入后续区域**"]
        else:
            notes[0] = ["*这些片段属于同一回放区间，区域之间的先后尚未核实。*"]
    seen = set()
    for i, cue in enumerate(cues):
        if not cue["ordered"]:
            key = cue["event"], cue["area"], frozenset([cue["node"], *cue.get("peers", ())])
            if key not in seen and cue.get("peers"):
                notes.setdefault(i, []).append(f"*以下 {len(key[-1])} 处交互的先后未定。*")
                seen.add(key)
            elif "peers" not in cue and (cue["event"], cue["area"]) not in seen:
                notes.setdefault(i, []).append("*同一区域内的交互先后未定。*")
                seen.add((cue["event"], cue["area"]))
    return notes


def _render(view, title, chapter, rows, *, sections=None):
    side = view.side
    peer = "M" if side == "F" else "F"
    label = "铃" if side == "F" else "哲"
    link = f"{chapter}-route-{side}.md"
    nav = (
        f"[总目录](README.md) · [切换主角]({chapter}-route-{peer}.md) · "
        f"[任务与触发核对]({chapter}-review.md) · [原始回放]({chapter}-{side}.md) · "
        f"[其他原文]({chapter}-unplaced-{side}.md)"
    )
    lines = [
        f"# {title} · {label}视角",
        "",
        nav,
        "",
        "按剧情对读任务、回放和现场对白。分段和未定位对白的位置经过人工核对，实际播放还取决于玩家选择。"
        "折叠处保留其他入口和关卡分支，缩进表示选项或条件。",
        "",
        "　·　".join(f"[{w['title']}](#{_anchor(w)})" for w in rows),
        "",
    ]
    output = []
    for row in rows:
        anchor = _anchor(row)
        lines.extend(
            [
                f'<a id="{anchor}"></a>',
                "",
                f"## {row['position']:02}　{row['title']}",
                "",
            ]
        )
        start = len(lines)
        if sections is not None:
            view.explained_choices = False
        if row["note"]:
            lines.extend([f"*{row['note']}*", ""])
        external = {}
        for b, block in enumerate(row["blocks"], 1):
            if block["folded"]:
                lines.extend([f"<details><summary>{block['title']}</summary>", ""])
            elif block["kind"] == "unordered":
                lines.extend([f"**{block['title']}**　*交谈先后未定*", ""])
            if block["kind"] == "level" and not block["ordered"]:
                lines.extend(["*片段编号方便对照。没有标明依赖的同区域交谈，先后取决于现场操作。*", ""])
            notes = _interval_notes(block["scenes"]) if block["kind"] == "between" else {}
            for pos, scene in enumerate(block["scenes"], 1):
                token = scene["media"]
                heading = _heading(scene)
                facts = scene["facts"]
                cue = facts.get("level") or facts.get("between")
                for note in notes.get(pos - 1, ()):
                    lines.extend([note, ""])
                if game := facts.get("game_result"):
                    lines.extend([f"*{trigger_text(game['tests'], False)}*", ""])
                divider = row.get("scene_break")
                if divider and divider["media"] == token:
                    lines.extend([f"**{divider['label']}**", ""])
                if pickup := facts.get("collection"):
                    count = len(pickup["inputs"])
                    if all(v["name"].startswith("EnergyTank_") for v in pickup["inputs"]):
                        lines.extend(["**集齐以太燃料后，回到发电机旁**", ""])
                    else:
                        lines.extend([f"*完成 {count} 处收集后继续，收集先后未定。*", ""])
                if "level" in facts and (caption := _field_caption(block, pos, scene)):
                    lines.extend([caption, ""])
                if ref := facts.get("external_task"):
                    external[ref["step"]] = ref["chapter"]
                if scene["kind"] == "Battle":
                    body = []
                    lines.extend([f"**战斗　{heading}**", ""])
                elif message := facts.get("message"):
                    body = message["routes"][side]["route"]
                    lines.extend(["**私信**", "", *letter_text(body), ""])
                    if any(line.get("open_to") for line in body):
                        lines.extend(["*回信所指的后续内容未收录。*", ""])
                elif token is None:
                    body = []
                    lines.extend(["*原回放在此保留了一个未解析的位置。*", ""])
                else:
                    if heading:
                        lines.extend([f"**{heading}**", ""])
                    if scene["kind"] == "Video" and not scene["routes"][side]:
                        lines.extend(["*这段动画暂无可核验的中文字幕。*", ""])
                    else:
                        lines.extend(view.dialogue(token, label=None, cue=cue))
                    body = routed_lines(view, scene)
                evidence = _provenance(facts)
                item = dict(
                    chapter=chapter,
                    route=side,
                    context_only=True,
                    section=row["position"],
                    title=row["title"],
                    steps=row["steps"],
                    parents=list(
                        dict.fromkeys(t["parent"] for t in row["tasks"] if t["parent"])
                    ),
                    link=f"{link}#{anchor}",
                    block=b,
                    position=pos,
                    media=token,
                    kind=scene["kind"],
                    evidence=list(facts),
                    placement=evidence,
                    lines=body,
                )
                attach_decision(view, item, cue)
                if game:
                    item["game_result"] = game
                if between := facts.get("between"):
                    item["between"] = {k: between[k] for k in ("event", "area", "area_order", "node", "peers")
                                       if k in between}
                if pickup:
                    item["collection"] = {**pickup, "inputs": [
                        {k: v for k, v in flag.items() if k not in {"path", "ports"}} for flag in pickup["inputs"]
                    ]}
                if divider and divider["media"] == token:
                    item["scene_break"] = divider["label"]
                if (bridge := facts.get("continuation")) and (decision := item.get("decision")):
                    route = bridge["routes"][side]
                    require(any(e["kind"] == "exit" and e["at"] == route["at"]
                                and e["transition"] == bridge["transition"] for e in decision["selected"]),
                            "转场与选择路径不符")
                    decision["continuation"] = dict(media=bridge["following"], narration=route["narration"],
                                                    first=route["first"])
                if block.get("title"):
                    item["group"] = block["title"]
                    item["folded"] = block["folded"]
                    item["group_kind"] = block["kind"]
                if row.get("joins_at"):
                    item["joins_at"] = row["joins_at"]
                if "external_task" in facts:
                    item["external_task"] = facts["external_task"]
                if row.get("scope"):
                    item["scope"] = row["scope"]
                if heading:
                    item["scene"] = heading
                if row["position"] > 1:
                    item["previous_section"] = row["position"] - 1
                if row["position"] < len(rows):
                    item["next_section"] = row["position"] + 1
                if facts.get("replay") or facts.get("gap"):
                    ref = facts.get("replay") or facts["gap"]
                    item["archive"] = {
                        k: ref[k]
                        for k in ("episode", "position", "replay_gate")
                        if k in ref
                    }
                    item["archive"]["archive_id"] = ref["entry"]["archive_id"]
                if evidence == "city_script":
                    item["direct_calls"] = facts["city_calls"]
                if "level" in facts:
                    item["level"] = {
                        k: v for k, v in facts["level"].items() if k not in {"path", "ports", "macro", "choice"}
                    }
                    item["conditional"] = True
                if not body and scene["kind"] != "Battle":
                    item["missing"] = (
                        "unresolved_archive" if token is None else "no_verified_text"
                    )
                output.append(item)
            if block["folded"]:
                lines.extend(["</details>", ""])
        lines.extend(_supplement(view, row))
        if sections is not None:
            sections.append(lines[start:])
            continue
        if row.get("level_calls"):
            anchors = list(dict.fromkeys(v["anchor"] for v in row["level_calls"]))
            links = " · ".join(
                f"[战斗 {i}]({chapter}-{side}.md#{a})" for i, a in enumerate(anchors, 1)
            )
            lines.extend(["**关卡内的交谈和可选交互**　" + links, ""])
        if not row["steps"] and not external:
            continue
        references = (" 或 " if row.get("joins_at") else " · ").join(
            f"[{view.title(k)}]({external.get(k, chapter)}-{side}.md#step-{k})"
            for k in [*row["steps"], *external]
        )
        lines.extend(
            [
                "<details><summary>对应任务</summary>",
                "",
                references,
                "",
                "</details>",
                "",
            ]
        )
    lines.extend([nav, ""])
    return "\n".join(lines), output


def chapter_reading(
    chapter,
    title,
    spec,
    records,
    task_rows,
    documents,
    data,
    *,
    index,
    routes,
    names,
    threads,
    entries,
    levels,
    tips,
    narrative,
    effects,
    search=None,
):
    tasks = {
        r["step"]: r
        for r in records
        if r["record_type"] == "task" and not r.get("route")
    }
    if getattr(spec, "TRACKS_ONLY", False):
        tasks = {
            k: v
            for k, v in tasks.items()
            if v.get("track")
            or k in spec.EXTRA_STEPS
            or (getattr(spec, "INCLUDE_SUPPLEMENTS", False) and v.get("supplement"))
        }
    if chapter == "Chapter03":
        # The first replay opens on the preceding interlude, outside the two main chains.
        tasks.update(
            {
                r["step"]: r
                for r in task_rows
                if r["chapter"] == chapter and r["step"] == 10020304
            }
        )
    captures = {
        r["media"]: r
        for r in records
        if r["record_type"] == "scene" and not r.get("route")
    }
    for note in chain.from_iterable(t.get("comparisons", ()) for t in tasks.values()):
        captures.update({s["media"]: s for s in note["scenes"]})
    bridges = {
        v["media"]: v
        for v in transition_continuations(tips, captures, narrative, effects)
    }
    selected = [e for e in entries if e["chapter"] == chapter]
    blocks = windows(
        chapter,
        spec.SECTIONS,
        index,
        routes,
        records,
        tasks,
        selected,
        level_sources(chapter, tasks, levels),
        bridges,
        external={r["step"]: r for r in task_rows if r["chapter"] != chapter},
    )
    if not blocks:
        return []
    attach_field_reading(index, routes, blocks, levels)
    for token, bridge in bridges.items():
        captures[token]["continuation"] = bridge
    data[chapter + "-route"] = blocks
    segments = []
    for side in ("F", "M"):
        view = View(
            index,
            names,
            side,
            False,
            True,
            routes[side],
            threads=threads,
            story_reading=True,
        )
        sections = search.setdefault((chapter, side), []) if search is not None else None
        body, pieces = _render(view, title, chapter, blocks, sections=sections)
        documents[chapter + f"-route-{side}.md"] = body
        segments.extend(pieces)
        key = f"{chapter}-{side}.md"
        nav = f"[按剧情顺读]({chapter}-route-{side}.md)"
        documents[key] = documents[key].replace(
            "[返回目录](README.md)", "[返回目录](README.md) · " + nav
        )
    data[chapter + "-reading"] = segments
    return [
        f"**{title}顺读**　[铃]({chapter}-route-F.md) · [哲]({chapter}-route-M.md) · "
        f"[逐段依据]({chapter}-route.jsonl) · [双视角原文]({chapter}-reading.jsonl)　共 {len(blocks)} 段。",
        "",
    ]
