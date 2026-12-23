"""Reverse state reads, independent route variants, and level-order regression."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from scripts.reading_branches import _checkpoint_neighbors, _messages, branch_segments
from zzz_story.playback.branch_progress import paired_check, state_readers
from zzz_story.playback.branch_scenes import _answer_joins
from zzz_story.playback.dialogue_graph import control_graph, reunions
from zzz_story.playback.field_order import Point
from zzz_story.playback.field_reading import battle_layers


def _rule(*terms, logic="single"):
    op = {"single": "", "all": "&", "any": "|"}[logic]
    return dict(expression=op.join(str(t["id"]) for t in terms), logic=logic, terms=list(terms))


def _quest(number, key, state=3):
    return dict(id=number, kind=3014, state=state, quest=key, arguments=f"ID:{key}|State:{state}")


def _track(first, second, parent=8):
    return {
        k: dict(id=k, step=k, parent=parent, chain=first, offset=i, chapter="C",
                city_path=dict(previous=[first] if i else [], next=[] if i else [second]))
        for i, k in enumerate((first, second))
    }


def test_family_answers_follow_branches_even_if_shared_ending_is_stored_first():
    sections = [
        [{"options": [["a", [3, 0]], ["b", [4, 0]]]}],
        [{"say": ["end"]}],
        [{"say": ["shared"]}, {"options": [["c", [1, 0]], ["d", [1, 0]]]}],
        [{"say": ["one"]}, {"jump": [2, 0]}],
        [{"say": ["two"]}, {"jump": [2, 0]}],
    ]

    def joins():
        nodes, edges = control_graph(sections, "F")
        speech = {p: n for p, n in nodes.items() if n.get("say")}
        return _answer_joins(speech, edges, reunions(nodes, edges)[0])

    assert joins() == [[2, 0], [1, 0]]
    sections[4].pop()
    assert joins() is None


def test_reverse_reads_preserve_other_terms_and_distinguish_namespaces():
    rule = _rule(_quest(31, 10), dict(id=32, kind=3007, arguments=""), logic="all")
    raw = dict(id=41, kind=3540, arguments="ID:10|State:4")
    i = SimpleNamespace(
        steps={12: dict(id=12, completion=rule, activation=_rule(raw)), 10: dict(id=10, completion=rule)},
        journey={10: dict(id=10, completion=_rule(_quest(15, 10, 1), _quest(16, 13), logic="any"))},
    )
    reads = state_readers(i, {10})[10]
    assert [(r["source"], r["reader"], r["kind"], r["state"]) for r in reads] == [
        ("step", 12, 3540, 4), ("step", 12, 3014, 3), ("journey", 10, 3014, 1),
    ]
    assert reads[1]["rule"] == rule and reads[-1]["rule"]["terms"][-1]["quest"] == 13
    assert all("incoming" not in r for r in reads)


@pytest.mark.parametrize("change", [
    {"id": True}, {"arguments": "ID:11|State:3"}, {"quest": 11}, {"state": True},
    {"arguments": "ID:10|State:3x"}, {"kind": 3010}, {"kind": 3080},
])
def test_untyped_or_conflicting_state_never_creates_a_reference(change):
    term = {**_quest(31, 10), **change}
    index = SimpleNamespace(steps={12: dict(id=12, activation=_rule(term))}, journey={})
    assert not state_readers(index, {10, 11})


def test_partial_or_stale_rules_are_not_simplified():
    for rule in [
        dict(logic="single", expression="4&5", terms=[_quest(4, 10)]),
        dict(logic="all", expression="4|5", terms=[_quest(4, 10), _quest(5, 20)]),
        _rule(_quest(4, 10), _quest(4, 10), logic="any"),
        dict(logic="unknown", expression="4|5&6", terms=[_quest(4, 10)]),
    ]:
        index = SimpleNamespace(steps={12: dict(id=12, activation=rule)}, journey={})
        assert not state_readers(index, {10})


def test_two_routes_check_the_same_quest_but_do_not_follow_each_other():
    steps = _track(11, 10) | _track(23, 22, 9)
    steps[10]["completion"] = steps[22]["completion"] = _rule(_quest(8, 40))
    steps[40] = dict(id=40, activation=_rule(_quest(3, 11), _quest(4, 23), logic="any"))
    i = SimpleNamespace(steps=steps)
    pair = paired_check(i, 10)
    assert pair["quest"] == 40 and pair["gate"]["step"] == 11
    assert [(r["gate"]["step"], r["next"]) for r in pair["alternatives"]] == [(11, 10), (23, 22)]
    assert paired_check(i, 22)["gate"]["step"] == 23
    for key, change in [
        (40, dict(activation=_rule(_quest(3, 11), _quest(4, 23), logic="all"))),
        (40, dict(activation=_rule(_quest(4, 23)))),
        (22, dict(completion=_rule(_quest(8, 41)))),
        (22, dict(completion=_rule(_quest(8, 40, 1)))),
        (11, dict(city_path={"next": [10, 23]})),
        (22, dict(city_path={"previous": [23, 11]})),
        (23, dict(chain=11)),
        (10, dict(offset=3)),
    ]:
        mutated = deepcopy(i)
        mutated.steps[key].update(change)
        assert paired_check(mutated, 10) is None


def test_letter_progress_requires_both_group_and_previous_gate():
    i = SimpleNamespace(steps=_track(12, 7))
    step = i.steps[7]
    gate = dict(kind=3014, id=53, state=3, step=12)
    link = dict(group=42, required=dict(id=36, status=2), after_step=gate)
    step.update(city_letters=[link], completion=_rule(dict(id=36, kind=3061, arguments="LetterGroupID:42|Status:2")))
    task = {**step, "letters": [{**link, "routes": {"F": [1], "M": [2]}}]}
    assert paired_check(i, 7)["kind"] == "letter"
    assert _messages(step, task)["letters"] == task["letters"]
    task["letters"][0]["routes"]["M"] = []
    assert not _messages(step, task)["letters"]
    for changed in [dict(step=7), dict(state=1), dict(id=False), dict(kind=3010)]:
        other = deepcopy(i)
        other.steps[7]["city_letters"][0]["after_step"].update(changed)
        assert paired_check(other, 7) is None
    link["group"] = 43
    assert paired_check(i, 7) is None
    with pytest.raises(ValueError, match="私信组"):
        _messages(step, task)
    step["city_guide"] = dict(group=42, gate=gate, condition=36)
    assert paired_check(i, 7) is None
    step["completion"] = _rule(dict(id=36, kind=3080, arguments="GroupID:42"))
    assert paired_check(i, 7)["kind"] == "guide"
    step["city_guide"]["condition"] = 35
    assert paired_check(i, 7) is None


def test_partial_selection_cannot_erase_a_fork_or_join():
    tasks = _track(10, 3)
    assert list(branch_segments(tasks, {"C": set()})) == [([10, 3], False)]
    for k, direction in ((10, "next"), (3, "previous")):
        other = deepcopy(tasks)
        other[k]["city_path"][direction].append(15)
        assert list(branch_segments(other, {"C": {15}})) == [([10], False), ([3], False)]


def test_loop_at_offset_reset_has_no_fixed_entry():
    tasks = _track(10, 3)
    tasks[10]["city_path"]["previous"] = [3]
    tasks[3]["city_path"]["next"] = [10]
    assert list(branch_segments(tasks, {"C": set()})) == [([10], True), ([3], True)]
    tasks[10]["city_path"]["previous"] = []
    assert list(branch_segments(tasks, {"C": set()})) == [([10, 3], False)]


def test_checkpoint_positions_are_scoped_per_list_and_preserve_gaps():
    tasks = [
        dict(step=10, chapter="C", checkpoints=[dict(id=g, position=1, total=4) for g in (6, 7)]),
        dict(step=11, chapter="C", checkpoints=[dict(id=6, position=3, total=4)]),
        dict(step=13, chapter="D", checkpoints=[dict(id=7, position=4, total=4)]),
    ]
    neighbors = _checkpoint_neighbors(tasks)
    assert [(n["group"], n["step"], n["delta"]) for n in neighbors[10]] == [(6, 11, 2), (7, 13, 3)]
    assert neighbors[13][0]["direction"] == "previous"
    with pytest.raises(ValueError, match="检查点"):
        _checkpoint_neighbors([*tasks, tasks[0]])


def test_battle_order_does_not_depend_on_file_order_or_interleave_independent_arms():
    a, b, c = (Point(str(n), "during", 0, n) for n in (42, 18, 1))
    batch = {p: {"facts": {"level": {}}} for p in (c, b, a)}
    edges = {(a, b), (b, c)}
    order = SimpleNamespace(precedes=lambda start, end: {"kind": "finish"} if (start, end) in edges else None)
    assert battle_layers(order, batch) == [(a,), (b,), (c,)]
    assert batch[c]["facts"]["level"]["predecessors"] == [{**b.reference(), "proof": {"kind": "finish"}}]
    edges.add((c, a))
    assert not battle_layers(order, batch)
    edges.difference_update({(c, a), (a, b)})
    assert set(battle_layers(order, batch)[0]) == {a, b}
