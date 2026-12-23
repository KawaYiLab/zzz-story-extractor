import os
from pathlib import Path

import pytest

from scripts.check_story_questions import (
    load,
    missing_gates,
    missing_levels,
    missing_quotes,
    missing_versions,
    read_questions,
)


def test_every_question_has_an_answer_or_says_that_none_can_be_known():
    questions = read_questions()
    assert len({q["id"] for q in questions}) == len(questions)
    assert {q["area"] for q in questions} >= {"main", "side", "activity", "companion", "special", "order", "trust"}
    for question in questions:
        if question["points"]:
            assert all(p["text"] and p["evidence"] for p in question["points"]), question["id"]
        else:
            assert question["note"], question["id"]


def test_a_changed_line_is_reported():
    question = dict(id="x", points=[dict(text="", evidence=[dict(line="a", field="text", quote="列车")])])
    assert missing_quotes([question], {"a": {"text": "我们要拦下列车"}}) == []
    assert missing_quotes([question], {"a": {"text": "我们要拦下卡车"}}) and missing_quotes([question], {})


def test_snapshot_supports_every_answer():
    bundle = os.environ.get("ZZZ_PLAYBACK_TEST_BUNDLE")
    if not bundle:
        pytest.skip("需要本地播放索引")
    questions = read_questions()
    rows, stories = load(Path(bundle))
    assert missing_quotes(questions, rows) == [] and missing_gates(questions, stories) == []
    assert missing_versions(questions, stories) == [] and missing_levels(questions, stories) == []
    wrong = [dict(id="y", points=[dict(text="", evidence=[dict(quest=10030116, requires=42510)])])]
    assert missing_gates(wrong, stories)
    wrong = [dict(id="z", points=[dict(text="", evidence=[dict(trust=12051922, level=2, name="鲨鱼希人的搭讪")])])]
    assert missing_levels(wrong, stories)
