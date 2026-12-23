"""Export omitted objective paths separately from the selected story route."""

from __future__ import annotations

from collections import defaultdict

from scripts.branch_page import branch_page
from scripts.partner_review import branch_partner_comparisons
from zzz_story.playback.branch_access import (
    branch_access,
    object_progress,
    parallel_differences,
    parallel_progress,
    reused_label,
    shared_mission_checks,
    shared_text_keys,
)
from zzz_story.playback.branch_archive import branch_tapes
from zzz_story.playback.branch_candidates import attach_perform_candidates
from zzz_story.playback.branch_levels import level_routes
from zzz_story.playback.branch_outpost import (
    DEFENSE,
    INDEPENDENT,
    PATROL,
    outpost_order,
    outpost_sources,
)
from zzz_story.playback.branch_progress import (
    branch_checks,
    paired_check,
    repeated_goals,
    state_readers,
)
from zzz_story.playback.branch_promotion import STEPS as PROMOTION_STEPS
from zzz_story.playback.branch_promotion import promotion_order
from zzz_story.playback.branch_scenes import (
    branch_scenes,
    family_clues,
    family_order,
    shared_object_clues,
)
from zzz_story.playback.branch_staging import check_staging
from zzz_story.playback.city_letters import step_letters
from zzz_story.playback.city_route import require
from zzz_story.playback.city_timeline import task_city
from zzz_story.playback.city_travel import _adjacent
from zzz_story.playback.field_order import BattleOrder
from zzz_story.playback.field_reading import battle_layers
from zzz_story.playback.legacy import direct, linked_battles
from zzz_story.playback.reading_sources import source_scene
from zzz_story.playback.relations import path_calls
from zzz_story.playback.rescue_city import (
    check_rescue_city,
    other_rescue_path,
    rescue_path_checks,
)
from zzz_story.sources.season_conditions import check_season_conditions


def _state_evidence(index, key):
    step = index.steps[key]
    terms = [
        {"side": side, **term}
        for side in ("activation", "completion")
        for term in step.get(side, {}).get("terms", ())
    ]
    # These are suite/variable writes associated with a predicate. A check on
    # a quest, guide, letter or hall is not evidence of a quest-state writer.
    incoming = []
    if any(term.get("incoming") for term in terms):
        for flow, path in index.incoming(key):
            incoming.append({
                "flow": flow["script"], "path": path["nodes"], "calls": path_calls(flow, path),
            })
    return {
        "terms": terms,
        "incoming": incoming,
        "boundary": "explicit_incoming" if incoming else "condition_only" if terms else "none",
    }


def _city_script_order(index, routes, task):
    result = []
    scripts = task.get("city_scripts", ())
    if scripts and "script_lines" in task:
        require(scripts == task_city(index, task["step"]), "独立任务与主城脚本对应关系不符")
    for flow in scripts:
        calls = []
        for cue in flow.get("calls", ()):
            if not cue.get("calls"):
                continue
            call = {k: v for k, v in cue.items() if k != "calls"}
            call["media"] = cue["calls"]
            if "script_lines" in task:
                call["scenes"] = []
                for token in cue["calls"]:
                    facts = dict(step=task["step"], flow=flow["flow"], node=cue["node"], paths=cue["paths"])
                    scene = source_scene(index, token, routes, {"city_call": facts})
                    require(scene["routes"] == task["script_lines"][token], "独立任务的双视角对白不符")
                    call["scenes"].append(scene)
            calls.append(call)
        if calls:
            result.append({**flow, "calls": calls})
    return result


def _links(tasks, key, direction):
    path = tasks[key].get("city_path", {})
    other = "previous" if direction == "next" else "next"
    return [
        k for k in path.get(direction, ())
        if k != key and k in tasks and key in tasks[k].get("city_path", {}).get(other, ())
    ]


def branch_segments(tasks, selected):
    """Follow reciprocal 1:1 links. Split at forks, joins, cycles and chapter boundaries."""
    remaining = {k for k, row in tasks.items() if row["chapter"] in selected and k not in selected[row["chapter"]]}
    # A closed path has no consistent offset numbering. Detect it from
    # reciprocal pointers before requiring offsets, so an offset reset
    # cannot accidentally claim a definite beginning for a loop.
    raw = {}
    for k in remaining:
        nxt = tasks[k].get("city_path", {}).get("next", ())
        if len(nxt) != 1 or nxt[0] not in remaining:
            continue
        other = tasks[nxt[0]]
        if other.get("city_path", {}).get("previous") == [k] and all(
            tasks[k].get(f) == other.get(f) for f in ("parent", "chain", "chapter", "resource_groups")
        ):
            raw[k] = nxt[0]
    cycles = remaining.copy()
    for key in remaining - set(raw.values()):
        while key in cycles:
            cycles.remove(key)
            key = raw.get(key)
    edges = {}
    for k in remaining - cycles:
        nxt = _adjacent(tasks, k)
        if nxt in remaining and tasks[nxt]["chapter"] == tasks[k]["chapter"]:
            edges[k] = nxt
    starts = remaining - set(edges.values()) - cycles
    for key in tasks:
        if key not in starts:
            continue
        path = [key]
        while path[-1] in edges:
            path.append(edges[path[-1]])
        remaining.difference_update(path)
        yield path, False
    require(remaining == cycles, "路线外任务链未覆盖所有节点")
    for key in tasks:
        if key in cycles:
            yield [key], True


def _encounters(index, task, cues, routes):
    key = task["step"]
    candidates = defaultdict(list)
    for link in index.steps[key].get("legacy", ()):
        if direct(link) and "mission" in link:
            for battle in linked_battles(index, link):
                candidates[link["condition"], battle.mission, battle.event].append(battle)
    for (condition, mission, event), battles in candidates.items():
        if len(battles) != 1:
            continue
        battle = battles[0]
        selected = [
            c for c in cues
            if c["step"] == key and c.get("chapter") == task["chapter"]
            and (c["condition"], c["mission"], c["event"], c["level"]) == (condition, mission, event, battle.level)
        ]
        if not selected:
            continue
        order = BattleOrder(index.legacy, battle)
        points = [order.find(c["media"], area=c["area"], node=c["node"]) for c in selected]
        require(
            None not in points and len(set(points)) == len(points),
            f"独立委托的关卡节点不唯一 step={key} condition={condition} mission={mission} event={event}",
        )
        batch = {}
        for p, cue in zip(points, selected, strict=True):
            raw = order.cues[p.area, p.node]
            require(raw["path"] == cue["path"] and raw["ports"] == cue["ports"], "委托入口与回调不符")
            facts = {k: v for k, v in cue.items() if k not in ("asset", "source", "routes", "chapter")}
            scene = source_scene(index, cue["media"], routes, {"level": facts})
            require(scene["routes"] == cue["routes"], "独立委托的双视角原文不符")
            batch[p] = scene
        layers = battle_layers(order, batch)
        require(layers, "独立委托的关卡前置关系存在环路")
        yield {
            "condition": condition, "mission": mission, "event": event, "level": battle.level,
            "areas": order.areas, "ordered": all(len(layer) == 1 for layer in layers),
            "scenes": [batch[p] for layer in layers for p in layer],
        }


def _messages(step, task):
    result = {"letters": [], "available_letters": [], "invitations": []}
    sources = list(step_letters(step))
    for letter in task.get("letters", ()):
        link = {k: v for k, v in letter.items() if k != "routes"}
        require(sources.count(link) == 1, "独立任务的私信组与原始条件不符")
        if not all(letter.get("routes", {}).get(s) for s in ("F", "M")):
            continue
        if rule := link.get("required"):
            check = step["completion"]
            if check["logic"] == "single" and check["expression"] == str(rule["id"]) and check["terms"] == [{
                "kind": 3061, "id": rule["id"], "arguments": f"LetterGroupID:{link['group']}|Status:{rule['status']}",
            }]:
                result["letters"].append(letter)
        elif link == step.get("partner_invite"):
            result["invitations"].append(letter)
        elif (gate := link.get("gate")) and gate["step"] == task["step"] and gate["state"] == 1:
            result["available_letters"].append(letter)
    return result


def _branch_task(index, routes, task, cues, checkpoint_neighbors=(), *, readers=()):
    row = {k: task[k] for k in (
        "step", "parent", "parent_name", "title", "city_path", "city_targets", "activation", "completion",
        "city_scripts", "script_lines", "context_only", "commissions", "subtask_of", "window", "text_overlap",
        "journey_milestones", "journey_commission", "clue_gates", "checkpoints",
        "context_evidence", "guide_gates", "tutorial", "partner_visit", "mentions", "chain", "offset", "related_goals",
    ) if k in task}
    row["objects"] = [
        {k: obj[k] for k in ("tag", "name", "name_key", "npc", "avatar", "avatar_key", "position", "interactions") if k in obj}
        for obj in task.get("city_objective", {}).get("objects", ()) if obj["tag"] in task.get("city_targets", ())
    ]
    key = task["step"]
    row.update(_messages(index.steps[key], task))
    row["battles"] = list(_encounters(index, task, cues, routes))
    row["city_script_order"] = _city_script_order(index, routes, task)
    row["state_evidence"] = _state_evidence(index, key)
    row["state_readers"] = list(readers)
    if pair := paired_check(index, key):
        row["paired_check"] = pair
    if checkpoint_neighbors:
        row["checkpoint_neighbors"] = list(checkpoint_neighbors)
    evidence = []
    if task.get("city_path", {}).get("previous"):
        evidence.append("task_path_previous")
    if task.get("city_path", {}).get("next"):
        evidence.append("task_path_next")
    if task.get("city_targets"):
        evidence.append("main_city_objective")
    if task.get("city_objective"):
        evidence.append("main_city_object_config")
    if task.get("letters"):
        evidence.append("message_config")
    if task.get("commissions"):
        evidence.append("commission_config")
    if row.get("guide_gates") or row.get("tutorial"):
        evidence.append("tutorial_config")
    if row["city_script_order"]:
        evidence.append("main_city_script")
    if row.get("journey_milestones"):
        evidence.append("journey_milestone")
    if row.get("journey_commission") or row.get("clue_gates") or row.get("window") or row.get("activation", {}).get("terms"):
        evidence.append("state_gate")
    if row.get("checkpoints"):
        evidence.append("static_checkpoint")
    if row.get("checkpoint_neighbors"):
        evidence.append("checkpoint_order")
    if row["battles"]:
        evidence.append("level_script")
    if readers:
        evidence.append("state_reader")
    if row.get("paired_check"):
        evidence.append("paired_check")
    if task.get("completion", {}).get("terms"):
        evidence.append("completion_condition")
    if task.get("context_evidence"):
        evidence.append("scene_context")
    row["evidence"] = evidence
    row["evidence_boundary"] = (
        "task_and_scene" if row["city_script_order"] or row["battles"] or row.get("context_evidence")
        else "task_configuration"
    )
    return row


def _checkpoint_neighbors(tasks):
    groups = defaultdict(dict)
    totals = {}
    for task in tasks:
        for point in task.get("checkpoints", ()):
            group, pos = point["id"], point["position"]
            require(
                1 <= pos <= point["total"] and pos not in groups[group]
                and totals.setdefault(group, point["total"]) == point["total"],
                "检查点组的位置重复或范围不符",
            )
            groups[group][pos] = task
    result = defaultdict(list)
    for group, positions in groups.items():
        ordered = sorted(positions)
        for a, b in zip(ordered, ordered[1:]):
            for prev, dest, direction in ((a, b, "next"), (b, a, "previous")):
                other = positions[dest]
                result[positions[prev]["step"]].append({
                    "group": group, "direction": direction, "step": other["step"],
                    "chapter": other["chapter"], "position": dest, "delta": b - a,
                })
    return result


def branch_reading(index, tasks, routes, views, chapters, cues, *, archived=(), reviews=(), messages=None):
    """Branch step coverage must be disjoint from the selected chapter reading."""
    lookup = {t["step"]: t for t in tasks}
    require(len(lookup) == len(tasks), "主城任务重复，无法核实路线外步骤")
    checkpoint_neighbors = _checkpoint_neighbors(tasks)
    selected = {ch: {k for row in rows for k in row["steps"]} for ch, rows in chapters.items() if rows}
    paths = list(branch_segments(lookup, selected))
    keys = {k for path, _ in paths for k in path}
    check_season_conditions(index)
    quests = views["M"].quests
    checks = branch_checks(index, quests, keys)
    branch_access(index, keys, checks)
    for key, objects in object_progress(index, quests, keys).items():
        checks[key]["default_objects"] = objects
    for key, progress in parallel_progress(index, checks):
        checks[key]["parallel_progress"] = progress
    for key, difference in parallel_differences(index, checks):
        checks[key]["parallel_difference"] = difference
    reused = shared_text_keys(index)
    for key, scene in branch_partner_comparisons(index, routes, keys, reviews):
        checks[key].setdefault("review_comparisons", []).append(scene)
    for key, tape in branch_tapes(index, checks, keys, routes, excluded=archived):
        checks[key].setdefault("related_tapes", []).append(tape)
    readers = state_readers(index, keys) if keys else {}
    for key, match in family_clues(index, routes):
        if (key not in keys or lookup[key].get("context_evidence")
                or lookup[key]["chapter"] != index.media[match["media"]]["scenes"][0]["chapter"]):
            continue
        lookup[key] = {**lookup[key], "context_evidence": [match], "context_only": [match["media"]]}
        if order := family_order(index, quests, key, match, routes):
            other = order["steps"][1]
            if other in keys and lookup[other]["context_only"] == order["media"][1:]:
                checks[key]["family_order"] = order
    for key, match in shared_object_clues(index, lookup, keys, quests, routes):
        lookup[key] = {**lookup[key], "context_evidence": [match], "context_only": [match["media"]]}
    staged = check_staging(index, routes=routes)
    for record in staged:
        key, token, action = record["step"], record["media"], record["action"]
        if (
            key in keys and action["action"] == "actor_exit" and not lookup[key].get("context_evidence")
            and index.media[token]["scenes"][0]["chapter"] == lookup[key]["chapter"]
        ):
            match = dict(media=token, actions=[action], target_values=[action["value"]])
            lookup[key] = {**lookup[key], "context_evidence": [match], "context_only": [token]}
        if action["action"] != "family_arrival" or key in keys:
            continue
        for owner in sorted(keys):
            # An alternate predecessor can be read next to the shared actor.
            # Keep it off the original path and out of the target-match count.
            if any(
                a.get("action") == "shared_actor" and a["peer"] == action["following"]
                for clue in lookup[owner].get("context_evidence", ()) for a in clue["actions"]
            ):
                scene = source_scene(index, token, routes, {"other_entry": record})
                checks[owner].setdefault("alternate_entries", []).append(scene)
    rescue = rescue_path_checks(index)
    registered = check_rescue_city(index, routes["M"].values())
    require(registered == check_rescue_city(index, routes["F"].values()), "搜救脚本的双视角登记不同")
    for token in sorted(registered):
        item = index.media[token]
        context = item["rescue_context"]
        key = context["step"]
        if key in keys:
            target = context["target"]
            match = dict(media=token, actions=[dict(action="rescue_cast", **context)],
                         target_values=[target] if context["relation"] in ("target_and_speech", "device_speaker") else [])
            task = lookup[key]
            lookup[key] = {
                **task, "context_evidence": [*task["context_evidence"], match],
                "context_only": [*task["context_only"], token],
            }
    separate = {
        row["separate"]["step"]: {"main_step": row["step"], **row["separate"]}
        for sections in chapters.values() for row in sections if row.get("separate")
    }
    records = []
    for path, cycle in paths:
        first = lookup[path[0]]
        before = _links(lookup, path[0], "previous")
        after = _links(lookup, path[-1], "next")
        records.append({
            "chapter": first["chapter"], "scope": "outside_route", "cycle": cycle, "steps": path,
            "previous": before, "next": after,
            "tasks": [
                _branch_task(index, routes, lookup[k], cues, checkpoint_neighbors.get(k, ()), readers=readers.get(k, ()))
                for k in path
            ],
            "relation": "cycle" if cycle else "connected_branch" if len(path) > 1 or before or after else "isolated",
        })
    if not records:
        return []
    for segment in records:
        if tuple(segment["steps"]) in (DEFENSE, PATROL):
            tokens = outpost_sources(index, quest=segment["steps"][0])
            if order := outpost_order(index, quests, routes, tokens, messages):
                segment["outpost"] = order
                if order["visit"] == "defense":
                    other = outpost_sources(index, quest=INDEPENDENT[0])
                    if alt := outpost_order(index, quests, routes, other):
                        segment["outpost_alternative"] = alt
        if tuple(segment["steps"]) == PROMOTION_STEPS and (order := promotion_order(index, quests, routes)):
            segment["promotion_order"] = order
        if duplicates := list(repeated_goals(index.steps, quests, segment["steps"])):
            segment["repeated_goals"] = duplicates
        if rescue and segment["steps"] == rescue["steps"]:
            segment["rescue"] = rescue
            if other := other_rescue_path(index):
                segment["rescue_comparison"] = other
        for row in segment["tasks"]:
            row.update(checks.get(row["step"], {}))
            if levels := list(level_routes(index, row["step"])):
                row["level_routes"] = levels
                row["evidence"].append("level_checkpoints")
            if peers := list(shared_mission_checks(index, row["step"], row.get("parallel_tasks", ()))):
                row["parallel_missions"] = peers
            if row.get("access_checks"):
                row["evidence"].append("access_condition")
            for obj in row["objects"]:
                if labels_used := [i["id"] for i in obj.get("interactions", ()) if reused_label(obj, i, reused)]:
                    obj["shared_labels"] = labels_used
            if row.get("related_tapes"):
                row["evidence"].append("replay_unlock")
            if row.get("review_comparisons"):
                row["evidence"].append("manual_review")
            row["context_scenes"] = branch_scenes(index, row, routes, separate.get(row["step"]))
    attach_perform_candidates(index, records, chapters, routes)
    return records


def render_branches(records, tasks, views, labels, documents):
    """Render after historical evidence and links have been attached."""
    if not records:
        return
    lookup = {t["step"]: t for t in tasks}
    for side, view in views.items():
        documents[f"season-branches-{side}.md"] = branch_page(records, lookup, labels, view)
        for ch in dict.fromkeys(row["chapter"] for row in records):
            filename = f"{ch}-route-{side}.md"
            documents[filename] += f"\n[本章的其他任务路线](season-branches-{side}.md#branches-{ch})\n"


def attach_branch_index(tasks, branches, review_data=None):
    """Keep the chapter's existing links and provide a separate route to the new scenes."""
    lookup = {t["step"]: t for t in tasks}
    for segment in branches:
        for row in segment["tasks"]:
            key = row["step"]
            task = lookup[key]
            additions = [m for m in row["context_evidence"] if m["media"] not in task["context_only"]]
            task["outside_route"] = {
                "segment": segment["steps"][0], "anchor": f"objective-{key}",
                "scenes": additions,
                **{k: row[k] for k in ("state_readers", "paired_check", "interface_checks", "commission_path",
                                       "parallel_tasks", "completion_operand", "jump_only", "level_routes",
                                       "access_checks", "menu_references", "parallel_missions", "default_objects", "time_checks",
                                       "parallel_difference", "parallel_progress") if k in row},
            }
            if candidates := row.get("perform_candidates"):
                task["outside_route"]["perform_candidates"] = candidates
            if historical := row.get("history"):
                task["outside_route"]["historical"] = historical
            if tapes := row.get("related_tapes"):
                task["outside_route"]["replay_unlocks"] = [
                    dict(tape=t["tape"]["id"], episodes=[e["episode"] for e in t["episodes"]],
                         rule=t["rule"], alternatives=t["alternatives"], trigger_verified=False)
                    for t in tapes
                ]
            if scenes := row.get("review_comparisons"):
                task["outside_route"]["review_comparisons"] = [
                    dict(media=s["media"], **s["facts"]["manual_review"]) for s in scenes
                ]
            if scenes := row.get("alternate_entries"):
                task["outside_route"]["alternate_entries"] = [s["facts"]["other_entry"] for s in scenes]
    for page, rows in (review_data or {}).items():
        if not page.endswith("-review"):
            continue
        for row in rows:
            if row.get("record_type") != "task":
                continue
            task = lookup.get(row["step"], {})
            if not (branch := task.get("outside_route")) or task["chapter"] != row.get("chapter"):
                continue
            links = {side: f"season-branches-{side}.md#{branch['anchor']}" for side in ("F", "M")}
            row["outside_route"] = {**branch, "links": links}
            row["sources"].append(dict(file="season-branches.jsonl", step=row["step"], segment=branch["segment"]))
            if branch["scenes"] and row["evidence"].get("dialogue") == "not_located":
                row["evidence"]["dialogue"] = "scene_context_only"
                row["notes"] = "路线外的场景可按目标对象或站位对照。发起对白的调用仍待确认。"
                for scene in branch["scenes"]:
                    row["scene_media"].append(scene["media"])
                    row["scene_links"][scene["media"]] = links
