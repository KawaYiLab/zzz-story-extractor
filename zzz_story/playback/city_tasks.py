"""Build an index by quest objective. Keep independently evidenced relations in separate fields."""

from __future__ import annotations

import json
from collections import defaultdict
from html import escape
from itertools import groupby

from .city_encounters import comparison_anchor
from .city_goals import goal_note, window_comparison
from .city_letters import step_letters
from .city_timeline import task_city
from .city_view import ACTION_LABELS
from .epilogue_route import related_scenes
from .legacy import direct, linked_battles
from .partner_visit_view import visit_alternatives
from .plan import gate
from .reading_links import city_anchor, task_anchor
from .tutorials import available_guides, training_requirement, tutorial_counts
from .voice import reading


def _edge_node(kind: str, value: int | str) -> dict:
    """Use typed nodes so task IDs cannot be confused with media IDs."""
    return {"kind": kind, "id": value}


_READERS = {
    "step": "task", "journey": "journey", "NewbieGroup": "guide_group",
    "MessageGroupConfig": "message_group", "InterknotConfig": "post", "TimeEvent": "time_event",
    "Achievement": "achievement", "HollowFairyConfig": "fairy_tip", "LockTipConfig": "unlock_tip",
    "NewAccessArrayConfig": "access", "PopupWindowConfig": "popup", "TeleportConfig": "teleport",
}


def trigger_edges(rows: list[dict]) -> list[dict]:
    """Return explicit task, script-call, and in-script ordering evidence.

    A task path is a configuration relation.  A script call is a direct
    control-flow observation.  The two are intentionally emitted as separate
    relation types so consumers do not mistake a task's configured successor
    for a proven runtime playback callback. Only proven callback constraints
    create media-to-media order edges. Parallel calls remain unordered.
    """
    steps = {row["step"]: row for row in rows}
    journey_ids = {m["journey"] for row in rows for m in row.get("journey_milestones", ())}
    result: list[dict] = []
    seen: set[tuple] = set()

    def add(source: dict, target: dict, relation: str, evidence: dict, confidence: str | None = None) -> None:
        key = (
            source["kind"],
            source["id"],
            target["kind"],
            target["id"],
            relation,
            json.dumps(evidence, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        )
        if key in seen:
            return
        seen.add(key)
        result.append(
            {
                "from": source,
                "to": target,
                "relation": relation,
                "confidence": confidence or ("config" if relation in {"task_path", "task_target"} else "direct"),
                "evidence": evidence,
            }
        )

    for row in rows:
        step = row["step"]
        task = _edge_node("task", step)
        for obj in row.get("city_objective", {}).get("objects", ()):
            source = _edge_node("city_object", obj["tag"])
            for option in obj.get("interactions", ()):
                add(source, _edge_node("interaction", option["id"]), "object_interaction",
                    {"field": "MainCityObject[41]", "name_key": option["key"], "name": option["name"]}, "config")
            for photo in obj.get("subjects", ()):
                add(source, _edge_node("photo_group", photo["group"]), "photo_subject",
                    {"field": "PhotoData[3,13]", "record": photo["record"], "point": photo["point"]}, "config")
        case = row.get("city_reading", {})
        for cue in related_scenes(case):
            evidence = {k: cue[k] for k in ("role", "subject", "visibility", "placement", "state_hint") if k in cue}
            evidence["chapter"] = row["chapter"]
            evidence["optional"] = cue in case.get("optional", ())
            add(task, _edge_node("media", cue["media"]), "review_scene", evidence, "context")
            media = _edge_node("media", cue["media"])
            for side, info in cue["routes"].items():
                for event in info.get("events", ()):
                    if event["kind"] == "write":
                        add(media, _edge_node("chat_variable", event["name"]), "chat_write",
                            {"side": side, **event})
            if "show" in cue:
                for tag in [cue["show"], *cue["hide"]]:
                    add(media, _edge_node("city_object", tag), "object_visibility",
                        {"visible": tag == cue["show"], "subject": cue["subject"]})
        if level := case.get("level"):
            calls = {v["node"]: v for v in level["calls"]}
            for a, b in level["precedes"]:
                add(_edge_node("media", calls[a]["media"]), _edge_node("media", calls[b]["media"]),
                    "level_order", {"event": case["commission"]["event"], "from_node": a, "to_node": b,
                                    "callback": "onChatUIClosed", "trigger": calls[b]["trigger"], "port": calls[b]["port"]})
        for point in row.get("journey_milestones", ()):
            node = _edge_node("journey", point["journey"])
            if start := point["activation"]:
                kind = "task" if start["scope"] == "step" else "mission"
                add(_edge_node(kind, start["quest"]), node, "journey_activation", start, "config")
            # The arrow leads to the configured jump. The tested quest is in the
            # evidence and can instead be a mission, or a child of that parent.
            jump = point["jump"]
            detail = {**point["completion"], "mission": point["mission"], "step": step, "jump": jump}
            if match := row.get("journey_commission"):
                detail["event"] = match["event"]
            kind = "task" if jump["scope"] == "step" else "parent"
            add(node, _edge_node(kind, jump["id"]), "journey_completion", detail, "config")
        # A manual comparison may be attached to the preceding step. Use it
        # only when the same Journey node is absent throughout the export.
        gate_row = row.get("journey_commission") or case.get("commission")
        if gate_row and gate_row["journey"] not in journey_ids:
            node = _edge_node("journey", gate_row["journey"])
            add(_edge_node("task", gate_row["activation"]["quest"]), node, "journey_activation",
                gate_row["activation"], "config")
            add(node, _edge_node("task", gate_row["step"]), "journey_completion",
                {**gate_row["completion"], "event": gate_row["event"]}, "config")
        for target in row.get("city_targets", ()):
            add(
                task,
                _edge_node("city_object", target),
                "task_target",
                {"chapter": row["chapter"], "field": "MainCityQuest.targets"},
            )
        branch = row.get("outside_route", {})
        for obj in branch.get("default_objects", ()):
            node = _edge_node("city_object", obj["tag"])
            for check in obj["checks"]:
                terms = check["rule"]["terms"]
                for pos, term in enumerate(terms):
                    if term.get("quest") == step and term["kind"] == 3014:
                        read = dict(source="MainCityDefaultObject", reader=obj["tag"], step=step, ordinal=pos,
                                    id=term["id"], kind=term["kind"], state=term["state"],
                                    mixed=check["rule"]["logic"] == "mixed", trigger_verified=False, **check)
                        add(task, node, "state_read", read, "config")
            for option in obj["actions"]:
                add(node, _edge_node("interaction", option["id"]), "object_interaction",
                    {"field": "MainCityDefaultObject[7]", "name_key": option["key"], "name": option["name"]}, "config")
        for field in ("state_readers", "interface_checks", "access_checks", "time_checks"):
            for read in branch.get(field, ()):
                add(task, _edge_node(_READERS[read["source"]], read["reader"]), "state_read", read, "config")
        for level in branch.get("level_routes", ()):
            for point in level["path"][1:]:
                add(
                    _edge_node("level_area", point["previous_area"]), _edge_node("level_area", point["area"]),
                    "level_checkpoint", {**point, "variable": level["variable"], "mission": level["mission"],
                                         "level": level["level"], "event": level["event"]}, confidence="script",
                )
        additions = branch.get("scenes", ())
        for media in (*row.get("context_only", ()), *(c["media"] for c in additions)):
            add(
                task,
                _edge_node("media", media),
                "scene_clue",
                {"chapter": row["chapter"], "field": "city_context"},
                confidence="context",
            )
        for context in (*row.get("context_evidence", ()), *additions):
            values = context.get("target_values", ())
            if not set(values).intersection(row.get("city_targets", ())):
                continue
            evidence = {
                "chapter": row["chapter"],
                "field": "city_context",
                "media": context["media"],
                "actions": context.get("actions", ()),
                "matched_targets": sorted(set(values).intersection(row.get("city_targets", ()))),
            }
            add(
                task,
                _edge_node("media", context["media"]),
                "target_scene_match",
                evidence,
                confidence="context",
            )
            gates = [
                action
                for action in context.get("actions", ())
                if action.get("action") in {"game", "journey"} or action.get("departure")
            ]
            if gates:
                add(
                    task,
                    _edge_node("media", context["media"]),
                    "interaction_gate",
                    {**evidence, "gates": gates},
                    confidence="context",
                )
        path = row.get("city_path", {})
        for next_step in path.get("next", ()):
            if next_step not in steps:
                continue
            add(
                task,
                _edge_node("task", next_step),
                "task_path",
                {"chapter": row["chapter"], "field": "city_path.next"},
            )

        for flow in row.get("city_scripts", ()):
            calls = flow.get("calls", ())
            by_node = {cue["node"]: cue for cue in calls if "node" in cue}
            flow_evidence = {
                "chapter": row["chapter"],
                "graph": flow.get("graph"),
                "script": flow.get("script"),
            }
            for cue in calls:
                for token in cue.get("calls", ()):
                    evidence = {**flow_evidence, "node": cue.get("node")}
                    if "paths" in cue:
                        evidence["paths"] = cue["paths"]
                    add(
                        task,
                        _edge_node("media", token),
                        "script_call",
                        evidence,
                    )
            for before, after in flow.get("precedes", ()):
                left, right = by_node.get(before), by_node.get(after)
                if not left or not right:
                    continue
                evidence = {**flow_evidence, "from_node": before, "to_node": after}
                paths = sorted(set(left.get("paths", ())) & set(right.get("paths", ())))
                if paths:
                    evidence["paths"] = paths
                for source in left.get("calls", ()):
                    for target in right.get("calls", ()):
                        add(
                            _edge_node("media", source),
                            _edge_node("media", target),
                            "script_order",
                            evidence,
                        )

    return result


def target_scene_page(rows: list[dict], edges: list[dict], labels: dict[str, str]) -> str:
    """Readable review page for scene evidence that matches a task target."""
    titles = {row["step"]: row for row in rows}
    matches = [edge for edge in edges if edge["relation"] == "target_scene_match"]
    chapters = defaultdict(list)
    for edge in matches:
        chapters[edge["evidence"]["chapter"]].append(edge)
    result = [
        "# 第一季 · 任务目标与场景对白对照",
        "",
        "[返回目录](README.md) · [按任务查演出](city-tasks.md) · [机器可读触发边](city-trigger-edges.jsonl)",
        "",
        f"共 {len(matches)} 条记录。任务目标对象与场景对白中的站位、交谈、登场或界面动作能够相互核对。",
        "这类记录能确认对白对应的任务情境，不能单独证明客户端从任务节点直接调用了这段对白。",
        "",
    ]
    for chapter, items in chapters.items():
        result.extend([f"## {labels.get(chapter, chapter)}", "", "| 任务 | 演出 | 命中的目标 | 场景动作 |", "| --- | --- | --- | --- |"])
        for edge in items:
            step = edge["from"]["id"]
            row = titles[step]
            evidence = edge["evidence"]
            actions = evidence.get("actions", ())
            descriptions = []
            for action in actions:
                kind = action.get("action", "场景动作")
                value = action.get("value")
                if isinstance(value, dict):
                    value = ", ".join(f"{k}={v}" for k, v in value.items())
                action_text = ACTION_LABELS.get(kind, kind)
                descriptions.append(f"{action_text} `{value}`" if value is not None else action_text)
                if action.get("departure"):
                    descriptions.append("含出发选项")
                if action.get("candidates"):
                    descriptions.append("存在多个候选任务")
            task_links = " · ".join(
                f"[{side}]({chapter}-{suffix}.md#{task_anchor(step)})"
                for side, suffix in (("铃", "F"), ("哲", "M"))
            )
            result.append(
                f"| `{step}` {row['title']}　{task_links} | `{edge['to']['id']}` | "
                f"{', '.join(f'`{v}`' for v in evidence.get('matched_targets', ())) } | "
                f"{'　'.join(dict.fromkeys(descriptions)) or '已匹配场景'} |"
            )
        result.append("")
    return "\n".join(result).rstrip() + "\n"


def unresolved_target_page(rows: list[dict], edges: list[dict], labels: dict[str, str], *, order=()) -> str:
    """List target-bearing tasks that still lack a direct or scene match."""
    matched = {edge["from"]["id"] for edge in edges if edge["relation"] == "target_scene_match"}
    pending = [
        row
        for row in rows
        if row.get("city_targets")
        and not any(flow.get("calls") for flow in row.get("city_scripts", ()))
        and row["step"] not in matched
    ]
    reviewed = [row for row in pending if row.get("city_reading")]
    positions = {key: i for i, key in enumerate(order)}
    reviewed.sort(key=lambda row: positions.get(row["step"], len(positions)))
    groups = defaultdict(list)
    for row in pending:
        if not row.get("city_reading"):
            groups[row["chapter"]].append(row)
    result = [
        "# 第一季 · 主城目标待核查",
        "",
        "[返回目录](README.md) · [按任务查演出](city-tasks.md) · [目标与场景对白对照](target-scene-matches.md)",
        "",
        f"共 {len(pending)} 个任务步骤有主城目标，但目前没有直接脚本调用，也没有与场景对白动作精确匹配。",
        "任务相邻不代表对白会自动连播。以下对照均保留在未确认发起调用的总数中。",
        "",
    ]
    if reviewed:
        result.extend([
            f"## 已有顺读对照，发起调用仍待核查（{len(reviewed)} 步）",
            "",
            "尾音下与后续插曲的主城交互、任务状态和对白已分开核对。"
            "可查看[铃视角](Chapter070-route-F.md)、[哲视角](Chapter070-route-M.md)或[逐步依据](Chapter070-route.jsonl)。",
            "",
            "、".join(f"[{r['step']}](Chapter070-route-F.md#route-{r['step']})" for r in reviewed),
            "",
            f"以下 {len(pending)-len(reviewed)} 步尚无此类顺读对照。",
            "",
        ])
    for chapter, items in groups.items():
        result.extend([f"## {labels.get(chapter, chapter)}", "", "| 任务 | 目标对象 | 前一步 | 后一步 |", "| --- | --- | --- | --- |"])
        for row in items:
            link = " · ".join(
                f"[{side}]({chapter}-{suffix}.md#{task_anchor(row['step'])})"
                for side, suffix in (("铃", "F"), ("哲", "M"))
            )
            previous = row.get("previous") or "未确定"
            following = row.get("next") or "未确定"
            result.append(
                f"| `{row['step']}` {row['title']}　{link} | "
                f"{', '.join(f'`{v}`' for v in row['city_targets'])} | `{previous}` | `{following}` |"
            )
        result.append("")
    return "\n".join(result).rstrip() + "\n"


def _tasks(plan, index):
    """Never splice optional tasks or siblings into a chapter's linear track."""
    handoffs = {(x["previous"], x["next"]): x for x in plan.handoffs}
    groups = [("track", n, track) for n, track in enumerate(plan.tracks, 1)]
    groups.extend(("branch", n, track) for n, track in enumerate(plan.branches, 1))
    groups.extend(("resume_segment", n, track) for n, track in enumerate(plan.resumed, 1))
    groups.extend(("supplement", n, track) for n, track in enumerate(plan.supplements, 1))
    for kind, number, track in groups:
        links = defaultdict(dict)
        for a, b in zip(track, track[1:]):
            before, after = index.steps[a], index.steps[b]
            if before["chain"] == after["chain"] and before["offset"] + 1 == after["offset"]:
                links[a]["next"] = b
                links[b]["previous"] = a
            elif edge := handoffs.get((a, b)):
                links[a]["next"] = b
                links[b].update(previous=a, handoff=edge)
        for key in track:
            yield key, {kind: number, **links[key]}
    for key in plan.independent:
        yield key, {"independent": True}


def _object_tags(action):
    """Game IDs, Journey nodes, exits and position labels are not city objects."""
    kind = action.get("action")
    if kind in {"game", "journey"}:
        values = [action.get("npc" if kind == "game" else "target")]
    elif kind in {"exit", "position"}:
        return []
    else:
        value = action.get("value")
        values = value.values() if isinstance(value, dict) else [value]
    return [v for v in values if type(v) is int and v > 0]


def task_rows(view, chapter, plan, chats, routes):
    index = view.index
    replay = defaultdict(list)
    for eid in plan.episodes:
        if eid in index.steps and (step := gate(index.steps[eid])):
            replay[step].append({"episode": eid, "name": index.episodes[eid]["name"]})
    commissions = {
        c["step"]: c for c in getattr(index,"diagnostics",{}).get("epilogue_sequence",{}).get("support",{}).get("commissions",())
    }
    context = defaultdict(list)
    context_evidence = defaultdict(list)
    for chat in chats:
        for source in chat["sources"]:
            context[source["step"]].append(chat["media"])
            actions = source.get("actions", ())
            values = [tag for action in actions for tag in _object_tags(action)]
            context_evidence[source["step"]].append(
                {"media": chat["media"], "actions": actions, "target_values": sorted(set(values))}
            )
    for main, info in _tasks(plan, index):
        children = [(s["id"], {"subtask_of": main}) for s in index.steps[main]["subquests"]]
        for key, place in [(main, info), *children]:
            step = index.steps[key]
            missions = []
            for link in step.get("legacy", ()):
                battles = list(dict.fromkeys(b.event for b in linked_battles(index, link)))
                missions.append({**link, "by_completion": direct(link), "battles": battles})
            flows = task_city(index, key)
            training = training_requirement(step, view.quests)
            overlap = window_comparison(index, view.quests, key) if step.get("city_window") else None
            tokens = {}
            for flow in flows:
                for cue in flow["calls"]:
                    optional = cue.get("interaction", {}).get("opening", {}).get("calls", [])
                    for token in (*cue["calls"], *optional):
                        tokens[token] = {
                            side: [r["line_id"] for r in reading(index.media[token], rows, side)]
                            for side, rows in routes.items()
                        }
            visit = step.get("partner_visit")
            if visit:
                item = index.media[visit["memory"]["media"]]
                visit = {
                    **visit,
                    "alternative_checks": visit_alternatives(index, visit),
                    "targets": [view.title(k) for k in visit["steps"]],
                    "routes": {
                        side: [r["line_id"] for r in reading(item, rows, side)]
                        for side, rows in routes.items()
                        if item.get("dialogue")
                    },
                }
            yield {
                "chapter": chapter,
                "step": key,
                "title": view.title(key),
                "parent": step["parent"],
                "parent_name": step["parent_name"],
                "chain": step["chain"],
                "offset": step["offset"],
                **place,
                **({"city_path": step["city_path"]} if "city_path" in step else {}),
                **({"window": step["city_window"]} if "city_window" in step else {}),
                **({"text_overlap": overlap} if overlap and overlap["episode"] in plan.episodes else {}),
                **({"city_targets": step["city_targets"]} if "city_targets" in step else {}),
                **{field: step[field] for field in ("city_objective", "city_reading") if field in step},
                **({"journey_commission": commissions[key]} if key in commissions else {}),
                **({"guide": step["city_guide"]} if step.get("city_guide") else {}),
                **({"tutorial": step["city_tutorial"]} if "city_tutorial" in step else {}),
                **({"guide_gates": step["city_guide_gates"]} if "city_guide_gates" in step else {}),
                **({"photo": step["city_photo"]} if "city_photo" in step else {}),
                **({"training": training} if training else {}),
                **({"reward": step["city_reward"]} if step.get("city_reward") else {}),
                **({"partner_visit": visit} if visit else {}),
                "letters": [
                    {**link, "routes": view.letters.get((key, link["group"]), {})} for link in step_letters(step)
                ],
                "activation": step["activation"],
                "completion": step["completion"],
                "city_scripts": flows,
                **({"resume": step["city_resume"]} if "city_resume" in step else {}),
                "script_lines": tokens,
                "context_only": context[key],
                "context_evidence": context_evidence[key],
                "commissions": missions,
                "mentions": step.get("commission_refs", []),
                **({"departure": step["city_departure"]} if "city_departure" in step else {}),
                "unlocks": replay[key],
            }


def _links(row: dict, anchor: str) -> str:
    return " · ".join(
        f"[{label}]({row['chapter']}-{side}.md#{anchor})" for side, label in (("F", "铃"), ("M", "哲"))
    )


def reward_names(reward: dict) -> str:
    prefixes = {"agent": "代理人·", "photo": "照片·"}
    return "、".join(prefixes.get(m["kind"], "") + m["name"] for m in reward["markers"])


def _summary(row: dict) -> str:
    notes = []
    if branch := row.get("outside_route"):
        notes.append("正文外路线　" + " · ".join(
            f"[{name}](season-branches-{side}.md#{branch['anchor']})" for side, name in (("F", "铃"), ("M", "哲"))
        ))
        if history := branch.get("historical"):
            notes.append("旧版任务与演出　" + " · ".join(
                f"[{name}]({history['links'][side]})" for side, name in (("F", "铃"), ("M", "哲"))
            ))
    if row.get("city_reading"):
        notes.append("主城顺读对照　" + " · ".join(
            f"[{name}](Chapter070-route-{side}.md#route-{row['step']})" for side, name in (("F", "铃"), ("M", "哲"))
        ))
    if row.get("departure"):
        notes.append(f"[出发与会合对照](city-choices.md#departure-{row['step']})")
    for i, entry in enumerate(row.get("related_goals", ()), 1):
        notes.append(f"[共用文字对照 {i}](#{entry['anchor']})")
    if row.get("window"):
        notes.append("独立任务 · [查看两端的进度条件](progress.md#window-" + str(row["step"]) + ")")
    if reward := row.get("reward"):
        notes.append("一次性奖励　" + _cell(reward_names(reward)))
    if comparisons := row.get("comparisons"):
        for anchor in dict.fromkeys(comparison_anchor(m) for m in comparisons):
            notes.append(f"[相邻两步对照，触发未确认](city-choices.md#{anchor})")
    if resume := row.get("resume"):
        notes.append(resume["label"] + (" · 指定步骤" if resume["scope"] == "step" else " · 整项任务"))
    if row.get("tutorial"):
        notes.append("引导任选一组" if row["tutorial"]["logic"] == "any" else "有界面提示")
    elif row.get("guide"):
        notes.append("引导完成条件")
    if photo := row.get("photo"):
        notes.append("拍照目标　" + _cell(photo.get("name", "指定对象")))
    if row.get("guide_gates"):
        notes.append(f"[引导开放条件](#guides-{row['step']})")
    if training := row.get("training"):
        notes.append("对战条件　" + _cell(training["name"]))
    for link in row["letters"]:
        if "meeting" in link:
            notes.append("邀约私信")
        if "required" in link:
            notes.append("私信完成条件")
        if "gate" in link:
            notes.append("私信开放条件")
    if visit := row.get("partner_visit"):
        notes.append("会面步骤与信赖回忆　" + _cell(visit["memory"]["title"]))
    for flow in row["city_scripts"]:
        cue = flow["calls"]
        types = []
        if any("wait" in item for item in cue):
            types.append("对白与移动汇合")
        if any("interaction" in item for item in cue):
            types.append("交谈触发")
        if any("approaches" in item for item in cue):
            types.append("到达条件")
        if any("after" in item for item in cue):
            types.append("前段结束")
        if any("parallel" in item for item in cue):
            types.append("独立分支")
        if flow["completion_matches"]:
            types.append("玩法与完成条件一致")
        if cue:
            notes.append("**主城脚本**　" + ("、".join(types) or "调用对白"))
        else:
            notes.append("主城脚本参数待定")
    if row["context_only"]:
        chats = row["context_only"]
        notes.append(
            "场景线索　"
            + "　".join(
                (f"（{i}）" if len(chats) > 1 else "") + _links(row, city_anchor(t))
                for i, t in enumerate(chats, 1)
            )
        )
    if row["commissions"]:
        notes.append("委托完成条件" if any(x["by_completion"] for x in row["commissions"]) else "委托关联")
    if row["mentions"]:
        notes.append("提及后续委托")
    return " / ".join(notes) or "待核查"


def _cell(text):
    return text.replace("|", r"\|").replace("\n", " ")


def _call_summary(cues):
    """Summarize observed operations. Never turn the order of node IDs into playback order."""
    details = []
    for cue in cues:
        if action := cue.get("interaction"):
            patrol = action.get("patrol")
            if patrol:
                details.append(f"跟随经过 {len(patrol['points'])} 个路径点后交谈")
            else:
                details.append("主动交谈")
            if cue.get("script_exit", {}).get("callback"):
                details.append(f"对白结束回调 `{cue['script_exit']['callback']}`")
            if action.get("npc"):
                details.append(f"交谈对象 `{action['npc']}`")
        if cue.get("approaches"):
            details.append("范围或距离检查后触发")
        if join := cue.get("wait"):
            details.append(
                "移动结束，空对白回调待核实"
                if any("empty_list" in item for item in join["inputs"])
                else "等待移动和对白都结束"
            )
        if cue.get("after"):
            details.append("前段对白结束")
        if cue.get("parallel"):
            details.append("两条独立分支")
        for event in cue.get("staging", ()):
            if event["kind"] == "CreateMainCityNpc":
                details.append("场景角色就绪")
            elif event["kind"] == "WaitNode":
                details.append(f"等待 {event['seconds']:g} 秒")
            else:
                details.append("镜头操作")
    return "、".join(dict.fromkeys(details)) or "脚本内直接调用"


def _direct_calls(rows, labels):
    body = [
        '<a id="direct-calls"></a>',
        "",
        "## 有脚本调用的主城任务",
        "",
        "点击主角名可读对白。表中列出每步涉及的操作，具体先后见正文。"
        "「完成条件」一栏只检查任务是否要求同一主城玩法结束。",
        "",
        "| 章节 | 任务与视角 | 脚本中的操作 | 完成条件 |",
        "| --- | --- | --- | --- |",
    ]
    sources = []
    for row in rows:
        for link in row["city_scripts"]:
            if not (cues := link["calls"]):
                continue
            label = _links(row, task_anchor(row["step"]))
            match = "同一玩法" if link["completion_matches"] else "未确认"
            body.append(
                f"| {_cell(labels[row['chapter']])} | {_cell(row['title'])}　{label} | {_call_summary(cues)} | {match} |"
            )
            mode = f"玩法 `{link['hall']}` → " if link.get("hall") else ""
            condition = f"完成条件 `{link['condition']}` → " if link.get("condition") else ""
            if link["order"] in {"single", "linear"}:
                order = " → ".join("、".join(f"`{t}`" for t in cue["calls"]) for cue in cues)
            elif link["order"] == "partial":
                order = "只确认部分先后，详见逐步索引"
            else:
                order = "未确认先后　" + " / ".join(f"`{t}`" for cue in cues for t in cue["calls"])
            sources.append(
                f"- 任务 `{row['step']}`　{condition}{mode}脚本图 `{link['graph']}`　`{link['script']}`　{order}"
            )
    return [*body, "", "<details><summary>核对任务、玩法与脚本编号</summary>", "", *sources, "", "</details>", ""]


def _goals(rows, labels):
    tasks = {r["step"]: r for r in rows}
    pairs = [(r, entry) for r in rows for entry in r.get("related_goals", ()) if r["step"] < entry["peer"]]
    if not pairs:
        return []
    spans = sum(edge["relation"] == "boundary" for _, edge in pairs)
    body = [
        '<a id="shared-goals"></a>',
        "",
        "## 共用文字的任务",
        "",
        f"共 {len(pairs)} 对。其中 {spans} 对位于两段任务链的端点，尚未找到连接两端的直接条件。"
        "这里只对照原有任务连接，不合并步骤，也不把一项的对白和奖励移给另一项。",
        "",
    ]

    def sample(row):
        key = row["step"]
        path = row["city_path"]

        def titles(ids):
            return "、".join(tasks[i]["title"] if i in tasks else f"`{i}`" for i in ids)

        before = titles(path["previous"]) or "未列前步"
        after = titles(path["next"]) or "未列后步"
        return f"| `{key}`　{_links(row, task_anchor(key))} | {_cell(before)} | {_cell(row['title'])} | {_cell(after)} |"

    for row, edge in pairs:
        left, right = (
            (tasks[edge["end"]], tasks[edge["start"]])
            if edge["relation"] == "boundary"
            else (row, tasks[edge["peer"]])
        )
        common = "、".join(f"`{edge[n]}`" for n in ("label_key", "target_key") if n in edge)
        body.extend(
            [
                f'<a id="{edge["anchor"]}"></a>',
                "",
                f"**{labels[left['chapter']]} · {left['title']}**",
                "",
                goal_note(edge),
                "",
                "| 任务与视角 | 前一步 | 当前目标 | 后一步 |",
                "| --- | --- | --- | --- |",
                sample(left),
                sample(right),
                "",
                f"共用文本键　{common}",
                "",
            ]
        )
    return body


def task_page(rows: list[dict], labels: dict) -> str:
    direct_rows = [r for r in rows if any(f["calls"] for f in r["city_scripts"])]
    matching = sum(any(f["completion_matches"] and f["calls"] for f in r["city_scripts"]) for r in rows)
    steps = len({row["step"] for row in rows})
    chapters = [(name, list(group)) for name, group in groupby(rows, key=lambda row: row["chapter"])]
    body = [
        "# 第一季 · 按任务查演出",
        "",
        "[返回目录](README.md) · [章节衔接](progress.md) · [主线逐步索引](city-tasks.jsonl) · [独家视界与过渡任务](special-tasks.jsonl)",
        "",
        f"收录 {steps} 个任务步骤。{len(direct_rows)} 步能从主城脚本追到演出调用，其中 {matching} 步的完成条件也指向同一玩法。"
        f"另按场景线索关联了 {sum(bool(row['context_only'] or row.get('outside_route', {}).get('scenes')) for row in rows)} 个步骤。",
        "",
        "点击任务后的主角名可跳到任务原文，点击场景线索后的主角名可读相关对白。"
        "同一任务下的多个入口可能互斥。委托和回放解锁单独标注，不能据此认定主城对白的触发时刻。",
        "[机器可读触发边](city-trigger-edges.jsonl) 将任务路径、直接脚本调用和脚本内明确先后分开保存。",
        "",
        " · ".join(f"[{labels[c]}](#tasks-{c})" for c, _ in chapters),
        "",
    ]
    if direct_rows:
        body.extend(_direct_calls(direct_rows, labels))
    body.extend(_goals(rows, labels))
    tutorials = [r for r in rows if "tutorial" in r]
    if tutorials:
        stats = tutorial_counts(r["tutorial"] for r in tutorials)
        body.extend(
            [
                '<a id="tutorials"></a>',
                "",
                "## 任务里的界面引导",
                "",
                f"{stats['steps']} 步检查引导进度，{stats['with_gate']} 步也能核实开放条件。"
                f"共 {stats['source_keys']} 条不同的提示原文。同一组可能有多套界面配置，按各自的节点顺序阅读。"
                "界面提示单独计数，不作角色台词。",
                "",
                "| 章节 | 任务目标 | 界面配置 | 提示原文 |",
                "| --- | --- | --- | --- |",
            ]
        )
        for row in tutorials:
            stats = tutorial_counts([row["tutorial"]])
            kind = "，满足一组即可" if stats["alternatives"] else ""
            title = _cell(row["title"])
            links = _links(row, task_anchor(row["step"]))
            body.append(
                f"| {labels[row['chapter']]} | {title}　{links} | {stats['configurations']} 套{kind} | {stats['source_keys']} 条 |"
            )
        body.append("")
    if any(r.get("reward") for r in rows):
        body.extend(
            [
                "## 从任务奖励区分相似步骤",
                "",
                "同一目标可能分成几步。下表只列能从配置核实的录像带收纳盒、代理人和剧情物品，帮助区分任务进度。对白开始的时刻仍需另查脚本。",
                "",
                "| 章节 | 任务目标 | 一次性奖励节选 |",
                "| --- | --- | --- |",
            ]
        )
        for row in rows:
            if reward := row.get("reward"):
                body.append(
                    f"| {labels[row['chapter']]} | {_cell(row['title'])}　{_links(row, task_anchor(row['step']))} | {_cell(reward_names(reward))} |"
                )
        body.append("")
    if gated := [r for r in rows if r.get("guide_gates")]:
        body.extend(
            [
                '<a id="available-guides"></a>',
                "",
                "## 另有哪些引导可以开启",
                "",
                f"{len(gated)} 步的状态也会被其他引导检查，涉及 {sum(len(r['guide_gates']) for r in gated)} 组。"
                "其中可能有活动页面或不同进度的提示。以下只列开放条件。",
                "",
            ]
        )
        for row in gated:
            body.extend(
                [
                    f'<a id="guides-{row["step"]}"></a>',
                    "",
                    f"<details><summary>{escape(row['title'])}</summary>",
                    "",
                    f"任务原文　{_links(row, task_anchor(row['step']))}",
                    "",
                ]
            )
            body.extend(available_guides(row["guide_gates"], None, escape))
            body.extend(["</details>", ""])
    if any(r["letters"] for r in rows):
        body.extend(["## 任务与私信", ""])
        for row in rows:
            if row["letters"]:
                body.extend([f"- {row['title']}　{_links(row, task_anchor(row['step']))}　{_summary(row)}", ""])
    if any("resume" in r for r in rows):
        lookup = {r["step"]: r for r in rows}
        body.extend(
            [
                "## 继续剧情的入口",
                "",
                "入口会检查任务进度。下表列出对应任务段和完成后的下一步。多个入口并列时，先后仍未确定。",
                "",
                "| 章节与入口 | 要完成的目标 | 完成后继续 |",
                "| --- | --- | --- |",
            ]
        )
        for row in rows:
            if not (info := row.get("resume")):
                continue
            if info["scope"] == "step":
                goal = lookup[info["target"]]
                requirement = _cell(goal["title"]) + "　" + _links(goal, task_anchor(goal["step"]))
            else:
                starts = [lookup[segment[0]] for segment in info["segments"]]
                requirement = "整项任务，入口有" + "、".join(
                    f"「{_cell(start['title'])}」{_links(start, task_anchor(start['step']))}" for start in starts
                )
            following = lookup[info["next"]]
            body.append(
                f"| {labels[row['chapter']]}　{_links(row, task_anchor(row['step']))} | {requirement} | {_cell(following['title'])}　{_links(following, task_anchor(following['step']))} |"
            )
        body.append("")
    if direct_rows:
        body.extend(["## 能追到主城脚本的步骤", ""])
        for row in direct_rows:
            body.extend([f"- {row['title']}　{_links(row, task_anchor(row['step']))}　{_summary(row)}", ""])
    for chapter, group in chapters:
        body.extend(
            [
                f'<a id="tasks-{chapter}"></a>',
                "",
                f"## {labels[chapter]}",
                "",
                "各链之间先后未定，子任务并列。同一链内按任务依赖排列。",
                "",
                "| 位置 | 目标与任务原文 | 已知关联 | 解锁回放 |",
                "| --- | --- | --- | --- |",
            ]
        )
        for row in group:
            if "subtask_of" in row:
                position = "并列子任务"
            elif "track" in row:
                position = f"链 {row['track']}"
            elif "branch" in row:
                position = f"分支 {row['branch']}"
            elif "resume_segment" in row:
                position = f"继续剧情 {row['resume_segment']}"
            elif "supplement" in row:
                position = f"补读 {row['supplement']}"
            else:
                position = "独立"
            unlocks = (
                "、".join(
                    f"《{_cell(u['name'])}》{_links(row, 'episode-' + str(u['episode']))}" for u in row["unlocks"]
                )
                or "—"
            )
            links = _links(row, task_anchor(row["step"]))
            body.append(
                f"| {position} | {_cell(row['title'])}　{links}　`{row['step']}` | {_summary(row)} | {unlocks} |"
            )
        body.extend(["", "[返回目录](README.md)", ""])
    return "\n".join(body)
