"""Cross-check branch order against current script calls and edition-specific registrations."""

from __future__ import annotations

from collections import Counter

from scripts.branch_assessment import assessment_links, attach_assessment
from scripts.branch_assets import (
    ALTERNATE,
    ONGOING,
    comic_marks,
    paragraph_signature,
    reviewed,
    scene_record,
    token_for,
)
from scripts.branch_catalog import AGENT_EPISODE, AGENT_FILMS, check_agent
from scripts.branch_chapter3 import CHAPTER3_MEDIA, attach_chapter3
from scripts.branch_city_checks import DAILY, SOFA, attach_city_checks
from scripts.branch_city_samples import attach_city_samples
from scripts.branch_consumers import attach_readers
from scripts.branch_contact_history import GROUPS
from scripts.branch_detours import ENTRIES, attach_detours
from scripts.branch_events import battle_calls, city_call, effects_for, transition_facts
from scripts.branch_guides import attach_guides
from scripts.branch_history import BASELINE, condition_ids, digest, linear_paths
from scripts.branch_level_checks import attach_levels
from scripts.branch_license import check_license
from scripts.branch_meeting_checks import attach_meeting, meeting_links
from scripts.branch_messages import attach_messages, isolated_threads
from scripts.branch_older import check_older, join_points
from scripts.branch_progression import attach_progression, family_choice
from scripts.branch_rescue import attach_route
from scripts.branch_rescue_catalog import attach_catalog
from scripts.branch_rescue_checks import attach_comparison
from scripts.branch_review import ARCS, OLDER, PARALLEL, REVIEWS, WALKTHROUGH
from scripts.branch_state_checks import (
    adjacent_objectives,
    attach_state_history,
    object_checks,
)
from scripts.branch_store_checks import attach_store_checks
from zzz_story.playback.city_route import require
from zzz_story.playback.reading_sources import source_scene
from zzz_story.playback.voice import reading
from zzz_story.sources.city_objectives import _QUEST_TRANSFORM


def _intervals(snapshots, steps, keys):
    paths = {v: list(linear_paths(state["tasks"], keys, steps)) for v, state in snapshots.items()}
    for name, title, start, end, pages, note in ARCS:
        variants = {}
        for version, tracks in paths.items():
            for track in tracks:
                if start not in track or end not in track or track.index(start) > track.index(end):
                    continue
                path = tuple(track[track.index(start):track.index(end) + 1])
                variants.setdefault(path, []).append(version)
        require(variants, f"没有找到完整的历史区间 {name}")
        yield dict(
            record_type="interval", name=name, title=title, note=note, trigger_verified=False,
            scope="historical_configuration", sources=[WALKTHROUGH.format(p) for p in pages],
            paths=[dict(steps=list(path), versions=versions) for path, versions in variants.items()],
        )


def _links(row, groups):
    for flow in row["city_script_order"]:
        for call in flow["calls"]:
            for scene in call["scenes"]:
                yield scene["media"], "city_call", dict(node=call["node"], graph=flow["graph"])
    for battle in row["battles"]:
        for scene in battle["scenes"]:
            level = scene["facts"]["level"]
            yield scene["media"], "level_call", dict(node=level["node"], area=level["area"], mission=level["mission"])
    for scene in row["context_scenes"]:
        yield scene["media"], "scene_context", {}
    for scene in row.get("review_comparisons", ()):
        review = scene["facts"]["manual_review"]
        yield scene["media"], "chapter_comparison", dict(note=review["title"], source=review["source"])
    for scene in row.get("alternate_entries", ()):
        yield scene["media"], "other_entry", dict(peer=scene["facts"]["other_entry"]["step"])
    key = row["step"]
    yield from assessment_links(key, groups)
    yield from meeting_links(key)
    if key in (10020167, 10020168):
        for number in DAILY:
            yield token_for(number), "daily_context", dict(object=100901)
    for root, (condition, owner, _, scenes) in ENTRIES.items():
        if key == owner:
            for number in scenes:
                yield token_for(number), "detour_dialogue", dict(root=root, condition=condition)
    if key == 10020202:
        yield token_for(3020001), "family_choice", dict(chapter="Chapter02")
        for position, number in enumerate((1020021, 1020005)):
            yield token_for(number), "chapter_replay", dict(episode=1012001, position=position,
                                                           chapter="Chapter02", chapter_step=10020204)
    if key == 4025207:
        yield token_for(10040001), "visit_memory", dict(memory=10001, step=10050020)
    if key == 10020146:
        for position, number in enumerate(AGENT_FILMS):
            yield token_for(number), "agent_replay", dict(episode=AGENT_EPISODE, position=position)
    if key in OLDER:
        number, note = OLDER[key]
        yield token_for(number), "older_comparison", dict(note=note, anchor=f"older-{number}")
    if key == 10020399:
        yield token_for(30300047), "previous_scene", dict(chapter="Chapter03", chapter_step=10020333)
    if key == 4030102:
        yield token_for(18000010), "special_replay", dict(episode=12220701, position=0)
        yield token_for(18000050), "later_replay", dict(episode=12220704, position=0, peer=4030127)
    if key == 10020284:
        yield "perform:10205010", "chapter_replay", dict(
            episode=12215201, position=0, chapter="Chapter025", chapter_step=4025102,
        )
    if key == 10020266:
        for pos, number in enumerate((5019001, 5019003)):
            yield token_for(number), "rescue_replay", dict(episode=1100201, position=pos)
    for tape in row.get("related_tapes", ()):
        for episode in tape["episodes"]:
            for point in episode["entries"]:
                yield point["entry"]["media"], "linked_replay", dict(
                    episode=point["episode"], position=point["position"],
                )
    candidates = {c["media"]: c["reason"] for c in row.get("perform_candidates", ())}
    for token, reason in candidates.items():
        if token not in {token_for(n) for n in REVIEWS.get(key, {})}:
            yield token, "object_comparison", dict(reason=reason)
    for number, note in REVIEWS.get(key, {}).items():
        if token_for(number) not in row["context_only"]:
            extra = {"reason": candidates[token_for(number)]} if token_for(number) in candidates else {}
            yield token_for(number), "dialogue_comparison", dict(note=note, **extra)
    if key in PARALLEL:
        peer, number, note = PARALLEL[key]
        require(any(t["peer"] == peer and t["parent"] != row["parent"] for t in row.get("parallel_tasks", ())),
                "同目标的另一条任务路线缺失")
        yield token_for(number), "parallel_comparison", dict(peer=peer, note=note)


def _resource(index, number, routes, expected, snapshots):
    token = token_for(number)
    item = index.media[token]
    require(item["id"] == token and scene_record(item, routes) == expected, f"不再匹配已核对的脚本或台词 {token}")
    exact, different, edits, unavailable, spacing = [], {}, {}, [], []
    paragraphs = {
        side: paragraph_signature((r["source_key"], r["text"]) for r in reading(item, routes[side], side))
        for side in ("F", "M")
    }
    for v, state in snapshots.items():
        if number not in state["scenes"]:
            if number in ONGOING and not state["graphs"]:
                unavailable.append(v)
            continue
        other = state["scenes"][number]
        if not other:
            exact.append(v)
        elif "other_registration" in other:
            different[v] = other["other_registration"]
        else:
            edits[v] = other
            if all(row.get("paragraphs") == paragraphs[side] for side, row in other.items()):
                spacing.append(v)
    require(BASELINE in exact, f"演出与基线不符 {token}")
    record = dict(
        record_type="resource", media=token, scope="historical_registration", trigger_verified=False,
        matching_registration_and_text=exact, different_registration=different,
        different_text=edits, unavailable=unavailable, historical_call_verified=False,
        only_line_breaks=spacing,
    )
    if number in ONGOING:
        record["positions"] = list(zip(item["tip_positions"], item["source_keys"], strict=True))
    elif item["kind"] == "Comic":
        record["assets"] = item["assets"]
        record["comic"] = comic_marks(item, reading(item, routes["F"], "F"))
    elif item["kind"] == "Video":
        record["assets"] = item["assets"]
        record["tracks"] = sorted(item["movie"]["tracks"])
    else:
        scripts = item.get("dialogue") or item.get("bubble") or item["untimed"]
        record["assets"] = {
            side: dict(path=path, sha256=scripts[path]["sha256"]) for side, path in item["assets"].items()
        }
    if effects := effects_for(number, item, routes):
        record["effects"] = effects
    return record


def _levels(route, snapshots, rules):
    """A listed mission, one alternative, and a required completion differ."""
    key, mission = route["step"], route["mission"]
    result = {"listed": [], "required": [], "alternative": []}
    for version, state in snapshots.items():
        if key not in state["tasks"]:
            continue
        row = state["tasks"][key]
        if mission not in row[4]:
            continue
        result["listed"].append(version)
        for number in condition_ids(row[3]):
            condition = rules[number]
            if condition["kind"] not in (3010, 3014) or condition["arguments"] != f"ID:{mission}|State:3":
                continue
            require("&" not in row[3], "委托检查包含未经核对的组合条件")
            result["alternative" if "|" in row[3] else "required"].append(version)
    require(result["listed"] and route["scope"] == "level_only" and not route["city_trigger_verified"],
            "缺少独立的关卡配置依据")
    return dict(
        mission=mission, level=route["level"], versions=result, trigger_verified=False,
        variable=route["variable"], areas=[
            dict(value=p["value"], area=p["area"], write=p["activation"].get("write"))
            for p in route["path"]
        ],
    )


def _named_transitions(settings, key):
    for number, row in settings.items():
        for group in row["variants"]:
            value = group["configuration"]
            match = _QUEST_TRANSFORM.fullmatch(value["position"])
            if match and int(match[1]) == key:
                yield dict(transition=number, enabled=value["enabled"], versions=group["versions"],
                           position=value["position"], caller_verified=False)


def _task_checks(index, key, row, snapshots, rules, descriptions, settings):
    result = {"references": [], "matching_goals": []}
    if objects := object_checks(index, key, row, snapshots):
        result["objective_fields"], result["object_checks"] = objects
    if row.get("city_script_order"):
        result["program"] = city_call(index, key, row["city_script_order"], snapshots, rules)
    if row["battles"]:
        result["battles"] = [battle_calls(key, b, snapshots, rules) for b in row["battles"]]
    if row.get("level_routes"):
        result["level_routes"] = [_levels(route, snapshots, rules) for route in row["level_routes"]]
    if transitions := list(_named_transitions(settings, key)):
        result["destinations"] = transitions
    for v, state in snapshots.items():
        if key not in state["tasks"]:
            continue
        if state["descriptions"][key] == descriptions[key] and key not in state["titles"]:
            result["matching_goals"].append(v)
        if row["objects"] and all(
            state["actors"].get(o["tag"], [])[:2] == [o["npc"], o["position"]] for o in row["objects"]
        ):
            result.setdefault("matching_objects", []).append(v)
    if row["objects"]:
        require(BASELINE in result.get("matching_objects", ()), "历史对象的编号、NPC 或站位不符")
    require(BASELINE in result["matching_goals"], "历史目标说明与当前基线不符")
    if key == 10020254:
        alternatives = {}
        for version, state in snapshots.items():
            if data := state["scenes"].get(ALTERNATE):
                alternatives[version] = data["registration_only"]
        if alternatives:
            result["other_registration"] = dict(
                media=token_for(ALTERNATE), samples=alternatives, complete_pair=False, trigger_verified=False,
            )
    if key == 10020283:
        question = [digest(f"嗯呢，嗯呢呢呢？（{name}，考试，完成了吗？）") for name in "铃哲"]
        greetings = [digest(f"嗯呢，嗯呢呢呢？（{name}，你来了。你在找什么吗？）") for name in "铃哲"]
        samples = {"exam": [], "greeting": []}
        for v, state in snapshots.items():
            opening = state["openings"][30205064]
            require(opening in (question, greetings), "18 号的双视角首句变化")
            samples["exam" if opening == question else "greeting"].append(v)
        result["openings"] = samples
    return result


def _link(record, category, details, checks, snapshots, key):
    versions = details.get("configuration_versions", snapshots)
    samples = [v for v, state in snapshots.items() if key in state["tasks"] and v in versions]
    same = [v for v in samples if v in record["matching_registration_and_text"]]
    matches = [v for v in same if v in checks["matching_goals"] and v in checks.get("matching_objects", samples)]
    return dict(
        media=record["media"], category=category, matching_samples=same,
        matching_text_goal_and_targets=matches, current_call_verified=category in ("city_call", "level_call"),
        trigger_verified=False, historical_call_verified=False, **details,
    )


def attach_history_playback(records, index, quests, outside, snapshots, rules, data, routes, chapters,
                            *, locations, messages, rescue):
    """Keep all review material separate from the player's confirmed call graph."""
    scripts = reviewed()
    require(digest(scripts) == data["reviewed"], "历史对照的脚本清单发生变化")
    tasks = {row["step"]: row for row in records if row["record_type"] == "task"}
    descriptions = {k: digest(" ".join(quests[k]["description"].split())) for k in outside}
    settings = transition_facts(index, snapshots)
    source = records[0]
    source["reviewed_sha256"] = data["reviewed"]
    source["transition_configurations"] = settings
    source["graph_coverage"] = [v for v, state in snapshots.items() if state["graphs"]]
    resources = {}
    counts = Counter()
    for key, row in outside.items():
        checks = _task_checks(index, key, row, snapshots, rules, descriptions, settings)
        seen = set()
        for token, category, details in _links(row, data["state_checks"]):
            number = int(token.split(":")[1])
            require(token == token_for(number) and token not in seen and number in scripts,
                    f"场景重复或未经版本核对 {key}/{token}")
            seen.add(token)
            if token not in resources:
                resources[token] = _resource(index, number, routes, scripts[number], snapshots)
            record = resources[token]
            link = _link(record, category, details, checks, snapshots, key)
            if category == "older_comparison":
                link["comparison"] = check_older(index, quests, snapshots, rules, row, record, routes)
                require(locations[token][:3] == ("Chapter02", "older", link["anchor"]),
                        "旧目录中的对白锚点不存在或不唯一")
            if category == "family_choice":
                link["comparison"] = family_choice(index, row, record, routes, locations, snapshots)
            if "episode" in details:
                entry = index.episodes[details["episode"]]["entries"][details["position"]]
                require(entry["media"] == token, "回放登记与对照的演出不同")
                link["title"] = entry["name"]
            if category == "chapter_replay":
                first = chapters[details["chapter"]][0]
                opening = [scene for block in first["blocks"] for scene in block["scenes"]]
                scene = opening[details["position"]]
                require(first["step"] == details["chapter_step"] and scene["media"] == token
                        and scene["facts"]["replay"]["episode"] == details["episode"]
                        and scene["facts"]["replay"]["position"] == details["position"], "开场回放的任务或位置变化")
            if category in ("dialogue_comparison", "parallel_comparison", "rescue_replay", "agent_replay"):
                require("scene" not in record, "重复展示同一份对白")
                record["scene"] = source_scene(index, token, routes, dict(comparison=category, trigger_verified=False))
            checks["references"].append(link)
            counts[category] += 1
        tasks[key]["playback"] = checks
        if seen or checks.get("level_routes") or checks.get("destinations"):
            row["history"]["comparisons"] = [
                dict(media=r["media"], category=r["category"], versions=r["matching_samples"],
                     trigger_verified=False) for r in checks["references"]
            ]
    attach_state_history(index, source, tasks, data, outside, snapshots)
    attach_readers(source, tasks, outside, data)
    check_agent(index, quests, tasks, source, outside, snapshots, rules)
    attached = {n: rows for n, rows in (messages or {}).items() if n in GROUPS}
    attach_messages(index, tasks, source, outside, snapshots, attached, resources)
    if messages:
        isolated_threads(index, quests, source, messages)
    attach_detours(index, quests, tasks, source, snapshots, routes, locations, resources)
    attach_progression(index, quests, tasks, source, outside, snapshots, rules, resources)
    for number in SOFA:
        token = token_for(number)
        require(token not in resources, "未分配的沙发对白已有任务引用")
        resources[token] = _resource(index, number, routes, scripts[number], snapshots)
    attach_city_checks(index, quests, tasks, source, outside, snapshots, rules, routes, locations, resources)
    attach_guides(index, source, tasks, data, snapshots, routes)
    attach_store_checks(index, quests, tasks, source, snapshots, routes)
    levels = attach_levels(index, quests, tasks, source, snapshots)
    attach_assessment(index, quests, tasks, source, snapshots, rules, routes, levels)
    join_points(tasks, snapshots, rules)
    adjacent_objectives(tasks, snapshots)
    attach_meeting(index, quests, tasks, source, snapshots, routes, resources)
    if rescue:
        attach_catalog(index, source, *rescue, routes, data)
    attach_route(index, tasks, source, snapshots, rules)
    if rescue:
        attach_comparison(index, quests, source, rescue[0], messages)
    check_license(index, quests, tasks, source, snapshots, chapters)
    for number in CHAPTER3_MEDIA:
        token = token_for(number)
        if token not in resources:
            resources[token] = _resource(index, number, routes, scripts[number], snapshots)
    attach_chapter3(index, quests, source, outside, snapshots, chapters, routes, resources, levels)
    attach_city_samples(index, quests, source, tasks, snapshots, resources, routes, scripts, data["city_catalog_sha256"])
    source["anby_history"] = data["state_checks"]["visit_followup"]
    intervals = list(_intervals(snapshots, index.steps, set(outside)))
    playback = [t["playback"] for t in tasks.values() if "playback" in t]
    source["coverage"] = dict(
        resources=len(resources), references=dict(sorted(counts.items())),
        shared_sofa_scenes=len(source["sofa_comparisons"]),
        steps=sum(bool(t.get("playback", {}).get("references")) for t in tasks.values()),
        levels=sum(len(t.get("playback", {}).get("level_routes", ())) for t in tasks.values()),
        intervals=len(intervals),
        replay_steps=sum(bool(t.get("replay_gates")) for t in playback),
        journey_steps=sum(bool(t.get("journey_checks")) for t in playback),
        teleport_steps=sum(bool(t.get("teleports")) for t in playback),
        objects=sum(bool(t.get("object_checks")) for t in playback),
        interaction_steps=sum(any(o["interactions"] for o in t.get("object_checks", ())) for t in playback),
        time_controls=len(source["time_controls"]), message_groups=len(source["message_scripts"]),
        message_readers=sum(len(p.get("message_conditions", ())) for p in playback),
        mixed_message_readers=sum(len(g["gates"]) > 1 for p in playback for g in p.get("message_conditions", ())),
    )
    records.extend(intervals)
    records.extend(resources[t] for t in sorted(resources))
