"""A visit needs a full task chain, independent contact, script and memory evidence."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from zzz_story.playback.partner_visit_view import (
    related_visit,
    visit_alternatives,
    visit_context,
    visit_page,
)
from zzz_story.sources import partner_visits as visits
from zzz_story.sources.playback_tables import Condition, GameplayTables, Performance


def _check(quest, state):
    term = dict(id=90, kind=3014, quest=quest, state=state, arguments=f"ID:{quest}|State:{state}")
    return dict(terms=[term], logic="single", expression="90")


def _chain(start, parent, size):
    return {
        key: dict(
            parent=parent,
            chain=start,
            offset=i,
            open_start=i == 0,
            open_end=i == size - 1,
            city_path=dict(previous=[key - 1] if i else [], next=[key + 1] if i < size - 1 else []),
            city_targets=[key + 100],
        )
        for i, key in enumerate(range(start, start + size))
    }


def _steps():
    steps = _chain(1, 60, 3)
    for key in (11, 21):
        steps.update(_chain(key, key + 50, 2))
        steps[key]["completion"] = _check(1, 1)
        steps[key + 1]["completion"] = _check(60, 3)
    return steps


@pytest.mark.parametrize(
    ("key", "field", "value"),
    [
        (11, "completion", _check(2, 1)),
        (11, "completion", _check(1, 3)),
        (11, "completion", {**_check(1, 1), "logic": "or"}),
        (11, "completion", {**_check(1, 1), "expression": "90|91"}),
        (11, "city_path", {"next": [12, 22]}),
        (12, "completion", _check(3, 3)),
        (12, "completion", _check(60, 1)),
        (12, "city_path", {"previous": [11, 21]}),
        (12, "parent", 62),
        (12, "offset", 2),
    ],
)
def test_pair_must_be_local_adjacent_and_unconditional(key, field, value):
    steps = _steps()
    steps[key][field] = value
    assert list(visits._pairs(steps)) == [(21, 22, 60, [1, 2, 3])]


@pytest.mark.parametrize(
    ("key", "field", "value"),
    [
        (1, "open_start", False),
        (2, "open_start", True),
        (2, "offset", 2),
        (2, "parent", 80),
        (2, "city_path", {"next": [3], "previous": []}),
        (2, "city_targets", [102, 103]),
        (3, "open_end", False),
    ],
)
def test_visit_cannot_have_unverified_internal_edges(key, field, value):
    steps = _steps()
    steps[key][field] = value
    assert not list(visits._pairs(steps))


class _Row(dict):
    def number(self, i):
        return self.get(i, 0)

    def numbers(self, i):
        return self.get(i, ())

    def text(self, i):
        return self.get(i, "")


@pytest.fixture
def example(monkeypatch):
    tables = {k: {} for k in visits._TABLES}
    tables.update(
        PartnerEventConfig={60: _Row({2: 80}), 1: _Row({2: 80})},
        PartnerConfig={80: _Row({4: 70, 15: "avatar"})},
        MainCityObject={k: _Row({1: 70}) for k in (101, 102, 103)},
        NPCSub={70: _Row({1: "npc"})},
        MessageNPC={40: _Row({2: "contact"})},
        MessageGroupConfig={30: _Row({7: 40, 22: (60,), 23: (60,)})},
        PartnerMemoryConfig={44: _Row({1: "memory", 2: 80, 4: 55, 5: "88"})},
    )
    records = [
        [101, 40, 40, 1, 0, 0, 0, 0, "message", "", "", "", ""],
        [102, 0, 0, 1, 1, 0, 2, 2, "", "a", "", "b", ""],
        [103, 40, 40, 2, 3, 0, 0, 0, "", "", "", "", ""],
    ]
    monkeypatch.setattr(visits, "_table", lambda data, k: data.tables[k])
    monkeypatch.setattr(visits, "message_scripts", lambda data, wanted: {30: records})
    rules = GameplayTables(
        conditions={88: Condition(3014, "ID:3|State:3")}, perform={55: Performance(1, "M", "F", "title")}
    )
    text = dict(npc="安比", avatar="安比", contact="安比", memory="往事", title="往事")
    media = {"perform:55": dict(kind="GalGame", title="往事", title_key="title", assets={"M": "M", "F": "F"})}
    sources = {k: dict(block="block", cab="asset", sha256="a" * 64) for k in tables}

    def build():
        idx = SimpleNamespace(steps=_steps(), media=media, diagnostics=dict(data={"tables": sources}))
        visits.connect_visits(idx.steps, SimpleNamespace(tables=tables), rules, text, idx.diagnostics)
        return idx

    return build, tables, text, records, rules


def test_shared_visit_resolves_once_and_preserves_both_entry_points(example):
    build, *_ = example
    index = build()
    visits.check_visits(index)
    assert index.diagnostics["partner_visits"] == {"pairs": 2}
    assert visits.memory_tokens(index.steps.values()) == {"perform:55"}
    assert visit_context(index.steps[11]) == [12] and visit_context(index.steps[22]) == [21]
    assert related_visit(index, 60, False) == (11, 12)
    assert related_visit(index, 1, False) is None
    assert related_visit(index, 2, True) == (11, 12)
    assert related_visit(index, 11, True) is None
    assert related_visit(index, 25, True) is None
    view = SimpleNamespace(
        index=index,
        title=str,
        detail=False,
        quests={60: {"name": "困扰"}},
        lines=None,
        task_letter=lambda k, offer, shared: ["共用短信"] if shared else [],
    )
    body = "\n".join(visit_page(view, (11, 12), 60))
    assert body.count("共用短信") == body.count("信赖回忆 · 往事") == 1
    assert "`11`" in body and "`21`" in body and "现场播放时机待核实" in body
    assert "补读" not in body and "上一步" not in body


@pytest.mark.parametrize(
    "mutate",
    [
        lambda t: t.pop("MessageNPC"),
        lambda t: t["PartnerEventConfig"][1].update({2: 81}),
        lambda t: t["MainCityObject"][103].update({1: 71}),
        lambda t: t["MainCityObject"][101].update({4: "other"}),
        lambda t: t["MessageGroupConfig"][30].update({23: (61,)}),
        lambda t: t["MessageGroupConfig"][30].update({22: (60, 61), 23: (60, 61)}),
        lambda t: t["MessageGroupConfig"][30].update({9: 1}),
        lambda t: t["MessageGroupConfig"].update({31: t["MessageGroupConfig"][30]}),
        lambda t: t["PartnerMemoryConfig"].update({45: t["PartnerMemoryConfig"][44]}),
        lambda t: t["PartnerMemoryConfig"][44].update({5: "88&90"}),
        lambda t: t["PartnerMemoryConfig"][44].update({2: 81}),
    ],
)
def test_ambiguous_or_incomplete_sources_do_not_bind(example, mutate):
    build, tables, *_ = example
    mutate(tables)
    index = build()
    visits.check_visits(index)
    assert "partner_invite" not in index.steps[11]
    assert "partner_visit" not in index.steps[22]


def test_memory_must_name_the_same_partner_and_check_the_final_step(example):
    build, _, text, _, rules = example
    for label in ("avatar", "contact", "npc", "memory", "title"):
        original = text[label]
        text[label] = "别名"
        assert not visits.memory_tokens(build().steps.values())
        text[label] = original
    for condition in (
        Condition(3014, "ID:2|State:3"),
        Condition(3010, "ID:3|State:3"),
        Condition(3014, "ID:3|State:1"),
    ):
        rules.conditions[88] = condition
        assert not visits.memory_tokens(build().steps.values())


@pytest.mark.parametrize(
    ("row", "column", "value"), [(0, 1, 41), (0, 8, ""), (1, 6, 3), (1, 11, ""), (2, 4, 0), (2, 8, "body")]
)
def test_empty_control_and_converging_replies_are_required(example, row, column, value):
    build, _, _, records, _ = example
    records[row][column] = value
    assert not visits.memory_tokens(build().steps.values())


def test_check_recomputes_chain_and_compares_shared_sources(example):
    index = example[0]()
    for mutate in (
        lambda i: i.diagnostics["data"]["tables"]["Perform"].pop("cab"),
        lambda i: i.diagnostics["data"]["tables"]["NPCSub"].update(sha256="0"),
        lambda i: i.steps[11]["partner_invite"].update(script_sha256="x"),
        lambda i: i.steps[21]["partner_invite"].update(contact=41),
        lambda i: i.steps[21]["partner_invite"].update(group=31),
        lambda i: i.steps[22]["partner_visit"].update(npc=71),
        lambda i: i.steps[22]["partner_visit"]["memory"]["condition"].update(step=2),
        lambda i: i.steps[3].update(open_end=False),
        lambda i: i.media["perform:55"].update(title="不同标题"),
        lambda i: i.media["perform:55"]["assets"].pop("M"),
    ):
        altered = deepcopy(index)
        mutate(altered)
        with pytest.raises(ValueError, match="邀约"):
            visits.check_visits(altered)
    index.steps[21]["partner_invite"].update(contact=41)
    assert related_visit(index, 60, False) is None


def test_any_progress_requires_exactly_one_direct_condition_from_each_visit_route(example):
    index = example[0]()
    visit = index.steps[12]["partner_visit"]
    index.steps[12]["city_path"]["next"] = [13, 14]
    index.steps[13] = dict(parent=61, city_path={"previous": [12]})
    a = _check(22, 3)["terms"][0]
    b = {**_check(13, 1)["terms"][0], "id": 91}
    rule = dict(terms=[a, b], expression="90|91", logic="any")
    index.steps[50] = dict(completion=rule)
    assert visit_alternatives(index, visit) == [
        {
            "step": 50,
            "any": [
                dict(meeting=22, step=22, state=3, condition=90),
                dict(meeting=12, step=13, state=1, condition=91),
            ],
        }
    ]
    for field, value in (
        ("logic", "all"),
        ("expression", "90&91"),
        ("terms", [a, b, a]),
        ("terms", [a, {**b, "kind": 3010}]),
        ("terms", [a, {**b, "quest": 14}]),
    ):
        index.steps[50]["completion"] = {**rule, field: value}
        assert not visit_alternatives(index, visit)
    index.steps[50]["completion"] = rule
    index.steps[13]["city_path"]["previous"].append(22)
    assert not visit_alternatives(index, visit)
