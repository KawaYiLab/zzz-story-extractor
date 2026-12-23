from scripts.reading_report import build_report


def test_report_counts_routes_and_falls_back_to_epilogue_replay_facts():
    entries = [{"chapter": "Chapter00", "episode": 1, "position": 0, "entry": {"media": "a"}}]
    data = {
        "Chapter00-route": [{"steps": [10], "blocks": [{"scenes": [{"media": "a"}]}]}],
    }
    report = build_report(
        "3.4.0",
        data,
        entries,
        {"Chapter00-task-review": [{"record_type": "task"}]},
        epilogue_routes=[{
            "steps": [70],
            "blocks": [{"scenes": [{"media": "z", "facts": {"replay": {"episode": 2, "position": 3}}}]}],
        }],
        epilogue_reading=[],
    )
    assert report["chapters"]["Chapter00"]["archive_exact"] is False
    assert report["chapters"]["Chapter00"]["review_tasks"] == 1
    assert report["chapters"]["Chapter070"]["archive_positions"] == 1
    assert report["totals"]["chapters"] == 9
    assert report["totals"]["archive_exact_chapters"] == 0


def test_archive_requires_both_readings_including_the_original_gap():
    entries = [dict(chapter="Chapter02", episode=1, position=i, entry=dict(media=None, archive_id=i)) for i in (1, 2)]
    rows = [dict(route=side, media=None, archive=dict(episode=1, position=i, archive_id=i)) for side in "FM" for i in (1, 2)]
    data = {"Chapter02-route": [{"steps": [1]}], "Chapter02-reading": rows}

    def matches():
        return build_report("test", data, entries)["totals"]["archive_exact_chapters"]

    assert matches() == 1
    rows[2], rows[3] = rows[3], rows[2]
    assert matches() == 0
    rows[2], rows[3] = rows[3], rows[2]
    rows[3]["archive"]["archive_id"] = 1
    assert matches() == 0
    del rows[2:]
    assert matches() == 0


def test_one_task_with_three_calls_and_one_comparison_only():
    calls = dict(city_script_order=[{"calls": [{"scenes": ["a", "b"]}]}], battles=[{"scenes": ["c"]}])
    context = dict(city_script_order=[], battles=[], history={"comparisons": [{"category": "dialogue_comparison"}]})
    group = dict(chapter="Chapter02", steps=[1, 2], tasks=[calls, context])
    totals = build_report("test", {}, [], branches=[group])["totals"]
    assert (totals["branch_steps"], totals["branch_steps_with_calls"], totals["branch_historical_steps"]) == (2, 1, 1)
    assert (totals["branch_city_calls"], totals["branch_level_calls"]) == (2, 1)
