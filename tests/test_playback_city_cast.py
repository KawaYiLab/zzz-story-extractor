"""Route-specific evidence for the first speakers must survive a round trip."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from zzz_story.playback.city_cast import (
    contact_cast,
    contact_scenes,
    paired_cast,
    tagged_family,
    unique_pairs,
)
from zzz_story.playback.legacy_city import _opening
from zzz_story.sources import city_npcs


def _speech(path, node, speaker, title, actor):
    return dict(
        speaker=speaker,
        speaker_status="resolved",
        speaker_source="perform",
        perform={
            "occurrences": [
                dict(
                    asset=path,
                    node=node,
                    section=0,
                    node_type="MainCityChatPlayStoryNode",
                    text_field="dialogueKey",
                    actor_id=actor,
                    avatar=title,
                    hide_name=False,
                    is_option=False,
                    is_narration=False,
                )
            ]
        },
    )


def _family():
    profiles = {"M": {"name": "铃"}, "F": {"name": "哲"}}
    item = {"assets": {"M": "a", "F": "b"}, "lines": ["a", "b"], "dialogue": {}}
    rows = {}
    index = SimpleNamespace(steps={7: dict(parent=11, city_targets=[33, 34])}, legacy={})
    for side, path, tag in (("M", "a", 33), ("F", "b", 34)):
        rows[path] = dict(source_key=path, **_speech(path, 2, profiles[side]["name"], "name_" + path, tag))
        item["dialogue"][path] = dict(
            sections=[[{"say": []}, {"say": []}, {"say": [path]}]],
            city_marks=[[0, 0, "enter", tag], [0, 1, "look", tag], [0, 2, "speaker", tag]],
        )
        index.legacy[f"object:{tag}"] = dict(id=f"object:{tag}", owners=[7], position="Workshop_ARole")
    return index, item, profiles, rows


def _contact(monkeypatch, *, counted=False):
    chapter = "Chapter025"
    scene, family = ("0022", "MainChat") if counted else ("700", "Chat")
    prefix = f"MainChat_{chapter}_{scene}_" if counted else f"Main_Chat_{chapter}_{scene}_"
    line = prefix + "01"
    alias = prefix + ("Name01" if counted else "Name_01")
    label = "NPCName_Quest101" if counted else alias
    name = "治安局邦布" if counted else "凯西"
    position = "Square_PlayerPos_Chapter025_police_1" if counted else "Street_NPCPos_Chapter025_4000001_1"
    tag = dict(owners=[4000001], position=position)
    legacy = {"object:101": tag}
    if counted:
        legacy["objective:4000001"] = dict(count=2, targets=[101, 102])
    else:
        tag["name_key"] = label
    index = SimpleNamespace(
        steps={4000001: dict(parent=1, city_targets=[101, 102] if counted else [101])},
        legacy=legacy,
        diagnostics={
            "legacy": {"locations": {}},
            "data": {
                "tables": {
                    k: dict(block="b", cab="c", sha256="f" * 64)
                    for k in ("ConditionConfig", "MainCityQuest", "MainCityObject")
                }
            },
        },
    )
    objects = {101: SimpleNamespace(text={2: position, 4: label}.get)}
    monkeypatch.setattr(city_npcs, "_table", lambda data, table: objects)
    data = SimpleNamespace(tables={"MainCityObject": None})
    city_npcs.bind_contacts(index, data, {label: name})
    profile = city_npcs.check_contacts(index)
    meta = dict(chapter=chapter, family=family, scene=scene)
    row = dict(source_key=line, **meta, **_speech("a", 2, name, alias, 0))
    actor = dict(name_key=alias, source_key=line, object=0, speaker=0, speech=2, slot=0, look=1)
    item = dict(
        id="perform:700",
        assets={"F": "a", "M": "a"},
        scenes=[meta],
        dialogue={"a": dict(sections=[[{"say": []}, {"say": []}, {"say": [line]}]], city_actor=actor)},
        lines=["l"],
    )
    return index, item, {"l": row}, profile, objects


def _cast(index, item, rows, profile):
    actors = {s: _opening(item["dialogue"]["a"]) for s in ("F", "M")}
    return contact_cast(index, item, actors, rows, profile, contact_scenes(rows, profile))


@pytest.mark.parametrize("counted", [True, False])
def test_shared_script_needs_matching_object_and_one_visible_opening(monkeypatch, counted):
    index, item, rows, profile, _ = _contact(monkeypatch, counted=counted)
    step, mark = _cast(index, item, rows, profile)
    assert step == 4000001 and mark["value"] == 101
    assert mark["action"] == ("objective_alias" if counted else "placed_actor")
    assert (mark["object_key"] != mark["name_key"]) == counted
    assert mark["nodes"] == {s: [[0, 0], [0, 1], [0, 2]] for s in ("F", "M")}


@pytest.mark.parametrize("counted", [True, False])
@pytest.mark.parametrize(
    "error", ["other_scene", "actor", "narration", "other_side", "other_key", "route", "other_family"]
)
def test_unreliable_opening_or_reused_name_is_not_a_scene_clue(monkeypatch, counted, error):
    index, item, rows, profile, _ = _contact(monkeypatch, counted=counted)
    row = rows["l"]
    occ = row["perform"]["occurrences"][0]
    if error == "other_scene":
        rows["b"] = {**row, "scene": "44"}
    elif error == "actor":
        occ["actor_id"] = 100
    elif error == "narration":
        occ["is_narration"] = True
    elif error == "other_side":
        item["assets"]["M"] = "b"
    elif error == "other_key":
        occ["avatar"] += "1"
    elif error == "route":
        row["selected_variant"] = "F"
    elif error == "other_family":
        item["scenes"][0]["family"] = "GalGame"
    assert not _cast(index, item, rows, profile)


@pytest.mark.parametrize(
    "error", ["different_step", "ambiguous", "object", "count", "missing_table", "wrong_alias"]
)
def test_contact_evidence_rechecks_the_step_and_the_object(monkeypatch, error):
    counted = error in {"count", "wrong_alias"}
    index, item, rows, profile, _ = _contact(monkeypatch, counted=counted)
    tag = index.legacy["object:101"]
    if error == "different_step":
        tag["position"] = "Street_NPCPos_Chapter025_40000011_1"
    elif error == "ambiguous":
        tag["owners"].append(4000002)
    elif error == "object":
        index.steps[4000001]["city_targets"] = [100]
    elif error == "count":
        index.legacy["objective:4000001"]["count"] = 3
    elif error == "missing_table":
        index.diagnostics["data"]["tables"].pop("MainCityObject")
    elif error == "wrong_alias":
        tag["contact"]["key"] = "NPCName_Quest102"
    with pytest.raises(ValueError, match="交谈对象"):
        city_npcs.check_contacts(index)


def test_name_must_be_unique_including_objects_outside_this_quest(monkeypatch):
    index, _, _, _, objects = _contact(monkeypatch, counted=True)
    objects[500] = SimpleNamespace(text={4: "other"}.get)
    assert not list(city_npcs._contacts(index, None, {"NPCName_Quest101": "甲", "other": "甲"}))


def test_family_requires_complementary_route_tags_and_speakers():
    i, item, names, rows = _family()
    saved = deepcopy(rows)
    step, proof = tagged_family(i, item, names, unique_pairs([item]), rows)
    assert step == 7 and proof["action"] == "tagged_family" and proof["value"] == {"F": 34, "M": 33}
    assert proof["roles"]["M"]["name"] == "铃" and proof["roles"]["F"]["name"] == "哲"
    assert rows == saved


@pytest.mark.parametrize(
    "bad",
    [
        "reused",
        "same",
        "conflict",
        "other",
        "tag",
        "owner",
        "place",
        "number",
        "hidden",
        "duplicate",
        "alias",
        "unknown",
    ],
)
def test_ambiguous_actor_does_not_create_a_task_candidate(bad):
    i, item, names, rows = _family()
    candidates = [item]
    a = rows["a"]["perform"]["occurrences"][0]
    if bad == "reused":
        candidates.append(deepcopy(item))
    elif bad == "same":
        item["assets"]["M"] = "b"
    elif bad == "conflict":
        rows["a"]["speaker"] = "哲"
    elif bad == "other":
        a["asset"] = "other"
    elif bad == "tag":
        a["actor_id"] = 34
    elif bad == "owner":
        i.legacy["object:33"]["owners"].append(10)
    elif bad == "place":
        i.legacy["object:34"]["position"] = "other"
    elif bad == "number":
        for v in i.legacy.values():
            v["position"] = "Workshop_NPCPos_ARole_10020043"
    elif bad == "hidden":
        a["hide_name"] = True
    elif bad == "duplicate":
        rows["a"]["perform"]["occurrences"].append(a.copy())
    elif bad == "alias":
        rows["a"]["speaker_source"] = "alias"
    else:
        item["dialogue"]["a"]["city_marks"][1][3] = 0
    assert not tagged_family(i, item, names, unique_pairs(candidates), rows)


def _meeting():
    i, item, _, _ = _family()
    i.steps[7]["city_targets"] = [33]
    i.legacy.pop("object:34")
    rows = {}
    for path in ("a", "b"):
        bound = path == "a"
        n = 3 if bound else 2
        block = [{"say": []} for _ in range(5)]
        for key, who, actor, node in [("a", "甲", 15, n), ("b", "乙", 16, 4)]:
            block[node] = {"say": [key]}
            line = dict(source_key=key, **_speech(path, node, who, "Avatar_" + key, actor))
            if bound:
                rows[key] = line
            else:
                rows[key]["perform"]["occurrences"].extend(line["perform"]["occurrences"])
        proof = item["dialogue"][path]
        proof.update(
            sections=[block],
            city_actor=dict(
                object=33 if bound else 0,
                slot=0,
                look=1,
                speech=n,
                speaker=15,
                name_key="Avatar_a",
                source_key="a",
            ),
        )
        proof["city_marks"] = (
            [[0, 0, "enter", 33], [0, 0, "enter", 35], [0, 1, "look", 33], [0, 2, "look", 35]] if bound else []
        )
    return i, item, rows


def _pair(i, item, rows):
    actors = {s: _opening(item["dialogue"][p]) for s, p in item["assets"].items()}
    return paired_cast(i, item, actors, rows)


def test_two_distinct_speakers_and_exact_lines_can_identify_a_shared_scene():
    i, item, rows = _meeting()
    key, mark = _pair(i, item, rows)
    assert key == 7 and mark["bound_side"] == "M" and mark["value"] == 33 and mark["second"] == 35
    assert [x["speaker"] for x in mark["roles"]] == [15, 16]
    assert item["dialogue"]["b"]["city_actor"]["object"] == 0


@pytest.mark.parametrize(
    "bad", ["actor", "object", "turn", "slot", "name", "step", "branch", "duplicate", "occurrence"]
)
def test_one_numbered_route_does_not_override_a_conflict(bad):
    i, item, rows = _meeting()
    other = item["dialogue"]["b"]
    pair = rows["b"]["perform"]["occurrences"]
    if bad == "actor":
        pair[1]["actor_id"] = 17
    elif bad == "object":
        other["city_marks"] = [[0, 3, "enter", 19]]
    elif bad == "turn":
        other["sections"][0][4]["say"] = ["c"]
    elif bad == "slot":
        item["dialogue"]["a"]["city_marks"][1][3] = 33
    elif bad == "name":
        pair[1]["avatar"] = "Avatar_other"
    elif bad == "step":
        i.steps[7]["city_targets"] = [33, 35]
    elif bad == "branch":
        other["sections"][0][3] = {"options": [["skip", [1, 0]]]}
    elif bad == "duplicate":
        pair.append(pair[0].copy())
    else:
        pair[1]["node"] = 3
    assert _pair(i, item, rows) is None
