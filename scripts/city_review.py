"""Project the same typed sources into each season-one chapter's review."""

from __future__ import annotations

from collections import defaultdict

from zzz_story.playback.city_travel import _adjacent
from zzz_story.playback.reading_links import task_anchor

SIDES = ("F", "M")


def _links(page, anchor, sides=SIDES):
    return {s: f"{page}-{s}.md#{anchor}" for s in SIDES if s in sides}


def scene_links(location):
    if not location:
        return {}
    _, page, anchor, item = location
    return _links(page, anchor, [s for s in SIDES if item.get("routes", {}).get(s)])


def _chain(tasks, step):
    """Do not cross a fork, a merge, a handoff to another parent, or a missing step."""
    start = step
    seen = set()
    while start not in seen:
        seen.add(start)
        prev = tasks[start].get("city_path", {}).get("previous", ())
        if len(prev) != 1 or prev[0] not in tasks or _adjacent(tasks, prev[0]) != start:
            break
        start = prev[0]
    else:
        return [step]
    chain = []
    while start is not None and start not in chain:
        chain.append(start)
        start = _adjacent(tasks, start)
    return chain if start is None else [step]


def _base(kind, chapter, links, sources):
    return dict(
        record_type=kind,
        chapter=chapter,
        step=None,
        media=None,
        method="configuration",
        links=links,
        link=links.get("F") or links.get("M"),
        sources=sources,
        activation={},
        completion={},
        direct_calls=[],
        city_objective={},
        city_targets=[],
        state_transition=dict(
            activation={}, completion={}, task_edge=dict(previous=[], next=[])
        ),
        context_only=kind == "scene",
        trigger_verified=False,
    )


def task_record(tasks, step, related=()):
    task = tasks[step]
    path = task.get("city_path", {})
    edge = {k: path.get(k, []) for k in ("previous", "next")}
    links = _links(task["chapter"], task_anchor(step))
    sources = [{"file": "city-tasks.jsonl", "step": step}]
    sources.extend({"file": "city.jsonl", "media": r["media"]} for r in related)
    record = _base("task", task["chapter"], links, sources)
    # Retain the original conditions, objective, separate branch/track numbers,
    # handoff, recovery segments and script witnesses. context_only is a list in
    # the source, while in review records it describes the record as a whole.
    record.update({k: v for k, v in task.items() if k != "context_only"})
    # These pairs are derived from the object position and the two objectives.
    # Keep them distinct from the manually checked reading notes below.
    if pairs := record.pop("comparisons", None):
        record["encounters"] = pairs
    flows = task.get("city_scripts", [])
    calls = [c for flow in flows for c in flow["calls"] if c.get("calls")]
    objective = task.get("city_objective") or {}
    brief = (
        "script_call" if calls else "scene_context_only" if related else "not_located"
    )
    if calls:
        note = (
            "找到主城脚本调用。演出先后按脚本控制流核对，结束请求与任务完成条件分列。"
        )
    elif related:
        note = "可按场景动作对照原文，尚未定位发起对白的调用。"
    else:
        note = "保留任务条件，尚未定位对白调用。"
    record.update(
        review_status="task_graph_checked",
        trigger_verified=bool(calls),
        trigger_evidence="direct_city_script_call"
        if calls
        else "no_direct_client_caller_in_extracted_graph",
        evidence=dict(
            task_path="verified_from_city_path"
            if path
            else "subtask"
            if task.get("subtask_of")
            else "not_located",
            objective="city_objective" if objective else "not_located",
            interaction="target_objects_and_interactions_preserved"
            if objective.get("objects")
            else "no_target_object",
            dialogue=brief,
        ),
        relations=dict(
            parent=task.get("parent"),
            track=task.get("track"),
            chain=_chain(tasks, step),
            branch=any(len(v) > 1 for v in edge.values()),
            **edge,
        ),
        track_name=task.get("parent_name", ""),
        scene_media=[r["media"] for r in related],
        scene_links={r["media"]: r["links"] for r in related},
        direct_calls=calls,
        state_transition=dict(
            activation=record["activation"],
            completion=record["completion"],
            task_edge=edge,
        ),
        notes=note,
    )
    counts = [
        src["objective"]
        for row in related
        for src in row["actions"]
        if src["step"] == step and "objective" in src
    ]
    if counts and all(v == counts[0] for v in counts):
        goal = counts[0]
        if goal["targets"] == record["city_targets"] and str(
            goal["condition"]
        ) == record["completion"].get("expression"):
            record["count_objective"] = goal
    return record


def _scene_record(scene, tasks, locations, effects):
    token = scene["media"]
    links = scene_links(locations.get(token))
    sources = [{"file": "city.jsonl", "media": token}]
    by_side = {}
    for media in [token, *scene.get("aliases", ())]:
        if events := effects.get(media):
            by_side[media] = events
            sources.append({"file": "city-actions.jsonl", "media": media})
    record = _base("scene", scene["chapter"], links, sources)
    matches = []
    for src in scene["sources"]:
        step = src["step"]
        if step not in tasks:
            continue
        task = tasks[step]
        # target_values has already separated object tags from transition,
        # journey and game IDs. A scene may match a position alone.
        tags = {
            tag
            for ref in task.get("context_evidence", ())
            if ref["media"] == token and ref["actions"] == src["actions"]
            for tag in ref["target_values"]
        }
        matched = sorted(tags.intersection(task.get("city_targets", ())))
        matches.append(
            dict(
                step=step,
                matched_targets=matched,
                other_objects=sorted(tags.difference(matched)),
            )
        )
    record.update({k: v for k, v in scene.items() if k != "sources"})
    record.update(
        title=token.removeprefix("perform:"),
        review_status="scene_action_checked",
        trigger_evidence="scene_context_without_caller",
        evidence=dict(
            task_path="referenced_by_task_context" if matches else "not_referenced",
            objective="action_values_cross_checked",
            interaction="dialogue_action_only",
            dialogue="routes_preserved",
        ),
        relations=dict(
            task_steps=[m["step"] for m in matches], previous=[], next=[], branch=False
        ),
        city_targets=sorted({tag for m in matches for tag in m["matched_targets"]}),
        target_matches=matches,
        scene_media=[token],
        scene_links=links,
        actions=scene["sources"],
        effects=by_side,
        notes="动作和选项仅给出场景线索，不能单独确认任务状态切换。",
    )
    return record


def action_index(actions):
    result = defaultdict(lambda: defaultdict(list))
    for action in actions:
        result[action["media"]][action["side"]].append(action)
    return result


def chapter_records(chapter, task_rows, city, locations, effects, *, parent=None):
    # task_rows is already in the chapter plan's track order, with each
    # parallel subquest following its owner and recovery tracks kept separate.
    tasks = {
        t["step"]: t
        for t in task_rows
        if t["chapter"] == chapter and (not parent or t["parent"] == parent)
    }
    if not tasks:
        return []
    scenes = []
    by_step = defaultdict(list)
    for src in city:
        if src["chapter"] != chapter or not any(
            s["step"] in tasks for s in src["sources"]
        ):
            continue
        row = _scene_record(src, tasks, locations, effects)
        scenes.append(row)
        for step in row["relations"]["task_steps"]:
            by_step[step].append(row)
    return [*(task_record(tasks, step, by_step[step]) for step in tasks), *scenes]
