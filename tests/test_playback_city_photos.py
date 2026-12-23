"""A photo requirement identifies a group, not a PhotoData row or a dialogue."""

from types import SimpleNamespace

import pytest

from zzz_story.sources import city_photos


class _Row(dict):
    def number(self, field):
        return self.get(field, 0)

    def numbers(self, field):
        return self.get(field, ())

    def text(self, field):
        return self.get(field, "")


def _case(monkeypatch):
    tables = {
        "ConditionConfig": {17: _Row({4: 3088, 5: 1, 1: "PhotoID:4"})},
        "MainCityQuest": {12: _Row({38: (20,)})},
        "PhotoQuest": {4: _Row({1: 1, 3: 1})},
        "PhotoData": {4: _Row({13: (2,), 2: 1, 3: 29, 4: "Wrong"}), 5: _Row({13: (4,), 2: 1, 3: 20, 4: "Head"})},
        "MainCityObject": {20: _Row({2: "NPCPos", 4: "Cat"})},
    }
    monkeypatch.setattr(city_photos, "_table", lambda d, name: d.tables[name])
    step = {
        "parent": 1,
        "city_targets": [20],
        "completion": {"logic": "single", "terms": [{"kind": 3088, "id": 17, "arguments": "PhotoID:4"}]},
    }
    index = SimpleNamespace(steps={12: step}, diagnostics={"data": {"tables": dict.fromkeys(tables)}})
    return index, SimpleNamespace(tables=tables), step


def test_photo_requires_independent_subject_group_and_target(monkeypatch):
    index, data, step = _case(monkeypatch)
    city_photos.connect_photos(index, data, {"Cat": "小黑"})
    assert step["city_photo"] == dict(
        condition=17, group=4, record=5, target=20, point="Head", position="NPCPos", name_key="Cat", name="小黑"
    )
    assert "city_scripts" not in step
    city_photos.check_photos(index)


@pytest.mark.parametrize(
    "change",
    [
        "name",
        "table",
        "wrong_subject",
        "multiple",
        "unrelated",
        "inactive",
        "logic",
        "type",
        "other_config",
        "no_point",
        "no_position",
        "two_targets",
        "extra_group",
    ],
)
def test_failure_or_multiple_groups_never_select_the_closest_id(monkeypatch, change):
    index, data, step = _case(monkeypatch)
    t = data.tables
    if change == "name":
        del t["MainCityObject"][20][4]
    elif change == "table":
        del t["PhotoQuest"]
    elif change == "wrong_subject":
        t["PhotoData"][5][3] = 21
    elif change == "multiple":
        t["PhotoData"][4][13] = (4,)
    elif change == "unrelated":
        t["PhotoData"][5][13] = (1,)
    elif change == "inactive":
        t["PhotoQuest"][4][1] = 0
    elif change == "logic":
        step["completion"]["logic"] = "any"
    elif change == "type":
        step["completion"]["terms"][0]["kind"] = 3080
    elif change == "other_config":
        t["ConditionConfig"][17][1] = "PhotoID:5"
    elif change == "no_point":
        t["PhotoData"][5][4] = ""
    elif change == "no_position":
        t["MainCityObject"][20][2] = ""
    elif change == "two_targets":
        t["MainCityQuest"][12][38] = (20, 21)
    else:
        t["PhotoData"][5][13] = (4, 5)
    city_photos.connect_photos(index, data, {"Cat": "小黑"})
    if change == "name":
        assert step["city_photo"]["target"] == 20 and "name" not in step["city_photo"]
    else:
        assert "city_photo" not in step
    city_photos.check_photos(index)


@pytest.mark.parametrize("bad", ["condition", "group", "target", "record", "name", "point", "source", "count"])
def test_photo_recheck_rejects_broken_references(monkeypatch, bad):
    index, data, step = _case(monkeypatch)
    city_photos.connect_photos(index, data, {"Cat": "小黑"})
    if bad == "source":
        del index.diagnostics["data"]["tables"]["PhotoQuest"]
    elif bad == "count":
        index.diagnostics["city_photos"]["steps"] = 0
    else:
        step["city_photo"][bad] = "" if bad in ("point", "name") else 0
    with pytest.raises(ValueError, match="主城拍照"):
        city_photos.check_photos(index)
