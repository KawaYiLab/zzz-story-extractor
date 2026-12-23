"""Physical progress markers must never supply or reorder playback events."""

import struct
from copy import deepcopy
from types import SimpleNamespace

import pytest

from zzz_story.filecfg import QuestFields
from zzz_story.playback.city_tasks import reward_names
from zzz_story.sources import city_rewards
from zzz_story.sources.gameplay import SourceMismatch
from zzz_story.sources.playback_tables import Row


def test_inline_list_length_uses_the_whole_element():
    # vtable at 0, object at 8 and vector at 16. Each item spans three uint32s.
    payload = struct.pack("<3H2x3I6I", 6, 8, 4, 8, 4, 2, 71, 1, 0, 72, 1, 0)
    layout = struct.Struct("<III")
    assert Row(payload, 8).structs(0, layout) == ((71, 1, 0), (72, 1, 0))
    assert not Row(payload, 8).structs(1, layout)
    with pytest.raises(SourceMismatch):
        Row(payload[:-1], 8).structs(0, layout)


class Record(dict):
    def text(self, slot):
        return self.get(slot, "")

    def number(self, slot):
        return self.get(slot, 0)

    def structs(self, slot, layout):
        assert layout.size == 12 and slot == 5
        return self[slot]


@pytest.fixture()
def setup(monkeypatch):
    tables = {
        "QuestConfig": {1: Record(), 2: Record({13: 8}), 3: Record({13: 9})},
        "OnceReward": {8: Record({5: [(71, 1, 0), (10, 9, 0)]}), 9: Record({5: [(13, 1, 0)]})},
        "Item": {
            71: Record({1: "VHSCollection_Name_71", 3: 19, 6: "VHSCollection_Desc_71"}),
            13: Record({1: "Avatar_A", 3: 3, 6: "Item_Avatar_Des"}),
            10: Record({1: "Item_Gold", 3: 1, 6: "Item_Gold_des"}),
        },
        "VHSCollectionConfig": {71: Record({4: "VHSCollection_Name_1", 5: "VHSCollection_Desc_1"})},
        "AvatarBase": {13: Record({2: "Avatar_A"})},
    }
    snapshot = [
        {QuestFields.ID: k, QuestFields.ONCE_REWARD_34: v.number(13)} for k, v in tables["QuestConfig"].items()
    ]
    names = {
        "VHSCollection_Name_71": "《旧时光》收纳盒",
        "VHSCollection_Name_1": "旧时光",
        "VHSCollection_Desc_71": "录像带",
        "Avatar_A": "甲",
        "Item_Avatar_Des": "代理人",
    }
    monkeypatch.setattr(city_rewards, "_table", lambda assets, key: tables.get(key, {}))

    def collect():
        index = SimpleNamespace(
            steps={k: dict(parent=6, city_targets=[5], city_events=[]) for k in (1, 2, 3)},
            diagnostics={"data": {"tables": tables}},
        )
        city_rewards.connect_rewards(
            index, SimpleNamespace(tables=tables), SimpleNamespace(get=lambda key: snapshot), names
        )
        city_rewards.check_rewards(index)
        return index

    return collect, tables, snapshot, names


def test_only_the_actual_quest_has_the_marker(setup):
    collect, _, _, _ = setup
    index = collect()
    assert "city_reward" not in index.steps[1]
    assert reward_names(index.steps[2]["city_reward"]) == "《旧时光》收纳盒"
    assert reward_names(index.steps[3]["city_reward"]) == "代理人·甲"
    assert all(step["city_events"] == [] for step in index.steps.values())
    assert index.diagnostics["city_reward"] == {"steps": 2, "markers": {"filmcase": 1, "agent": 1}}


@pytest.mark.parametrize(
    "fault", ("missing", "shared", "conflict", "film", "unknown", "extra", "duplicate", "count", "text")
)
def test_mismatched_or_ambiguous_tables_do_not_create_markers(setup, fault):
    collect, tables, snapshot, names = setup
    items = tables["OnceReward"][8][5]
    if fault == "missing":
        del tables["VHSCollectionConfig"]
    elif fault == "shared":
        tables["QuestConfig"][4] = Record({13: 8})
    elif fault == "conflict":
        snapshot[1][QuestFields.ONCE_REWARD_34] = 9
    elif fault == "film":
        tables["VHSCollectionConfig"][71][5] = "VHSCollection_Desc_12"
    elif fault == "unknown":
        items.append((98, 1, 0))
    elif fault == "extra":
        items[0] = (71, 1, 3)
    elif fault == "duplicate":
        items.append(items[0])
    elif fault == "count":
        items[0] = (71, 2, 0)
    else:
        del names["VHSCollection_Name_1"]
    steps = collect().steps
    assert "city_reward" not in steps[2]
    assert "city_reward" in steps[3]


def test_inconsistent_reward_references_fail_validation(setup):
    index = setup[0]()
    for bad in ({"item": 72}, {"name": ""}, {"category": 3}, {"kind": "agent"}, {"avatar_key": "A"}):
        copy = deepcopy(index)
        copy.steps[2]["city_reward"]["markers"][0].update(bad)
        with pytest.raises(ValueError):
            city_rewards.check_rewards(copy)
    index.steps[3]["city_reward"]["id"] = 8
    with pytest.raises(ValueError):
        city_rewards.check_rewards(index)
