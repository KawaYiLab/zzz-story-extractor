"""Build a compact machine-readable coverage report for the season-one reading export."""

from __future__ import annotations

from collections import Counter

from scripts.reading_plan import CHAPTER_GROUPS

_BRANCH_COUNTS = (
    "branch_steps", "branch_segments", "branch_steps_read", "branch_state_reads", "branch_mixed_reads", "branch_pairs",
    "branch_steps_with_calls", "branch_city_calls", "branch_level_calls", "branch_context_scenes",
    "branch_interface_checks", "branch_interface_steps", "branch_shared_activations",
    "branch_parallel_steps", "branch_parallel_edges", "branch_commission_paths",
    "branch_steps_with_state_reads", "branch_replay_tapes", "branch_replay_episodes", "branch_replay_entries",
    "branch_perform_candidates", "branch_candidate_steps",
    "branch_historical_steps", "branch_dialogue_comparisons", "branch_comparison_steps",
    "branch_repeated_goals", "branch_review_comparisons", "branch_alternate_entries",
    "branch_access_checks", "branch_access_steps", "branch_access_mixed", "branch_level_routes",
    "branch_level_changes", "branch_parallel_differences", "branch_parallel_progress",
    "branch_default_steps", "branch_default_reads", "branch_default_pairs",
    "branch_time_steps", "branch_time_reads",
)


def _chapter_report(chapter, entries, routes, reading, reviews):
    steps = [step for row in routes for step in row.get("steps", ())]
    scenes = [scene for row in routes for block in row.get("blocks", ()) for scene in block.get("scenes", ())]
    placements = Counter(row.get("placement") for row in reading)
    archive = {"F": [], "M": []}
    for row in reading:
        if entry := row.get("archive"):
            archive[row["route"]].append((entry["episode"], entry["position"], entry.get("archive_id"), row["media"]))
    expected = [
        (row["episode"], row["position"], row["entry"].get("archive_id"), row["entry"].get("media"))
        for row in entries
    ]
    # Older exports only have the common outline. Count its locations without
    # treating it as verification of either protagonist's actual reading.
    positions = len(archive["F"]) if reading else sum("replay" in s.get("facts", {}) for s in scenes)
    review_tasks = [row for row in reviews if not row.get("route") and row.get("record_type") == "task"]
    review_scenes = [row for row in reviews if not row.get("route") and row.get("record_type") == "scene"]
    level_rows = [r for r in reading if "level" in r]
    field_placements = Counter((r["route"], r["placement"]) for r in level_rows)
    for placement in ("level_interval", "level_one_sided"):
        if field_placements["F", placement] != field_placements["M", placement]:
            raise ValueError(f"{chapter} 两条主角路线的关卡位置统计不一致")
    return {
        "route_sections": len(routes),
        "task_steps": len(steps),
        "unique_task_steps": len(set(steps)),
        "scenes": len(scenes),
        "reading_rows": len(reading),
        "F_rows": sum(row.get("route") == "F" for row in reading),
        "M_rows": sum(row.get("route") == "M" for row in reading),
        "archive_positions": positions,
        "expected_archive_positions": len(expected),
        "archive_exact": bool(routes and expected) and archive["F"] == archive["M"] == expected,
        "manual_review_rows": placements.get("manual_review", 0),
        "missing_rows": sum(bool(row.get("missing")) for row in reading),
        "folded_rows": sum(bool(row.get("folded")) for row in reading),
        "continuation_rows": sum("continuation" in row.get("evidence", ()) for row in reading),
        "decision_rows": sum("decision" in row for row in reading),
        "level_choice_rows": sum("level_check" in r.get("decision", {}) for r in reading),
        "collection_rows": sum("collection" in r for r in reading),
        "conditional_exit_rows": sum(any(e["kind"] == "exit" for e in r.get("decision", {}).get("selected", ()))
                                     for r in reading),
        "battle_rows": placements.get("battle", 0),
        "context_rows": sum(bool(row.get("context_only")) for row in reading),
        "review_tasks": len(review_tasks),
        "review_scenes": len(review_scenes),
        "joins": sum(bool(row.get("joins_at")) for row in routes),
        "external_tasks": sum(bool(row.get("external_task")) for row in reading),
        "placements": dict(sorted(placements.items(), key=lambda item: str(item[0]))),
        "level_scenes": len(level_rows),
        "level_interval_scenes": sum(r["placement"] == "level_interval" for r in level_rows),
        "level_one_sided_scenes": sum(r["placement"] == "level_one_sided" for r in level_rows),
        "level_interval_per_route": field_placements["F", "level_interval"],
        "level_one_sided_per_route": field_placements["F", "level_one_sided"],
        **dict.fromkeys(_BRANCH_COUNTS, 0),
    }


def build_report(version, data, entries, review_data=None, *, epilogue_routes=(), epilogue_reading=(), branches=()):
    """Summarize generated route, reading, and review records without copying dialogue."""
    if review_data is None:
        review_data = data
    chapters = {}
    for chapter, *_ in CHAPTER_GROUPS:
        routes = data.get(f"{chapter}-route", epilogue_routes if chapter == "Chapter070" else ())
        reading = data.get(f"{chapter}-reading", epilogue_reading if chapter == "Chapter070" else ())
        reviews = review_data.get(f"{chapter}-task-review", review_data.get(f"{chapter}-review", ()))
        chapters[chapter] = _chapter_report(
            chapter,
            [row for row in entries if row.get("chapter") == chapter],
            routes,
            reading,
            reviews,
        )
    for row in branches:
        stats = chapters[row["chapter"]]
        stats["branch_segments"] += 1
        stats["branch_steps"] += len(row["steps"])
        stats["branch_repeated_goals"] += len(row.get("repeated_goals", ()))
        for task in row.get("tasks", ()):
            for tape in task.get("related_tapes", ()):
                stats["branch_replay_tapes"] += 1
                stats["branch_replay_episodes"] += len(tape["episodes"])
                stats["branch_replay_entries"] += sum(len(ep["entries"]) for ep in tape["episodes"])
            stats["branch_steps_read"] += bool(task.get("state_readers"))
            stats["branch_state_reads"] += len(task.get("state_readers", ()))
            stats["branch_mixed_reads"] += sum(bool(r.get("mixed")) for r in task.get("state_readers", ()))
            stats["branch_pairs"] += int("paired_check" in task)
            gates = task.get("interface_checks", ())
            stats["branch_interface_steps"] += bool(gates)
            access = task.get("access_checks", ())
            defaults = task.get("default_objects", ())
            reads = sum(o["reads"] for o in defaults)
            stats["branch_default_steps"] += bool(defaults)
            stats["branch_default_reads"] += reads
            stats["branch_default_pairs"] += sum("next_target" in o for o in defaults)
            times = task.get("time_checks", ())
            stats["branch_time_steps"] += bool(times)
            stats["branch_time_reads"] += len(times)
            stats["branch_steps_with_state_reads"] += bool(gates or access or task.get("state_readers") or reads or times)
            stats["branch_access_steps"] += bool(access)
            stats["branch_access_checks"] += len(access)
            stats["branch_access_mixed"] += sum(r["mixed"] for r in access)
            stats["branch_level_routes"] += len(task.get("level_routes", ()))
            stats["branch_level_changes"] += sum(len(level["path"]) - 1 for level in task.get("level_routes", ()))
            stats["branch_parallel_differences"] += "parallel_difference" in task
            stats["branch_parallel_progress"] += "parallel_progress" in task
            stats["branch_interface_checks"] += len(gates)
            stats["branch_shared_activations"] += sum(
                c["same_activation"] for g in gates for c in g["completion_checks"]
            )
            stats["branch_parallel_steps"] += bool(task.get("parallel_tasks"))
            stats["branch_parallel_edges"] += sum("next" in peer for peer in task.get("parallel_tasks", ()))
            stats["branch_commission_paths"] += "commission_path" in task
            city = sum(len(c["scenes"]) for s in task["city_script_order"] for c in s["calls"])
            level = sum(len(b["scenes"]) for b in task["battles"])
            stats["branch_city_calls"] += city
            stats["branch_level_calls"] += level
            stats["branch_steps_with_calls"] += bool(city or level)
            stats["branch_context_scenes"] += len(task.get("context_scenes", ()))
            stats["branch_alternate_entries"] += len(task.get("alternate_entries", ()))
            stats["branch_review_comparisons"] += len(task.get("review_comparisons", ()))
            stats["branch_perform_candidates"] += len(task.get("perform_candidates", ()))
            stats["branch_candidate_steps"] += bool(task.get("perform_candidates"))
            refs = task.get("history", {}).get("comparisons", ())
            stats["branch_historical_steps"] += bool(refs)
            dialogue = sum(r["category"] == "dialogue_comparison" for r in refs)
            stats["branch_dialogue_comparisons"] += dialogue
            stats["branch_comparison_steps"] += bool(dialogue)
    numeric = (
        "route_sections", "task_steps", "scenes", "reading_rows", "F_rows", "M_rows",
        "archive_positions", "manual_review_rows", "missing_rows", "folded_rows",
        "continuation_rows", "decision_rows", "conditional_exit_rows", "level_choice_rows", "collection_rows",
        "battle_rows", "context_rows", "review_tasks", "review_scenes",
        "joins", "external_tasks",
        "level_scenes", "level_interval_scenes", "level_one_sided_scenes",
        "level_interval_per_route", "level_one_sided_per_route", *_BRANCH_COUNTS,
    )
    totals = {key: sum(chapter[key] for chapter in chapters.values()) for key in numeric}
    totals["chapters"] = len(chapters)
    totals["archive_exact_chapters"] = sum(chapter["archive_exact"] for chapter in chapters.values())
    totals["available_chapters"] = sum(bool(c["route_sections"]) for c in chapters.values())
    return {"source_version": version, "chapters": chapters, "totals": totals}
