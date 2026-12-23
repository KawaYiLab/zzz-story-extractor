"""UI calls have a direction. They can place a scene without supplying its caller."""

from copy import deepcopy
from types import SimpleNamespace as NS

import pytest

from zzz_story.filecfg import MessageFields as M
from zzz_story.odin import Entry, Node
from zzz_story.playback.city_effects import (
    actions_for,
    check_interfaces,
    interface_candidates,
)
from zzz_story.playback.legacy_journey import chapter_reward, reward_step
from zzz_story.sources.city_ui import bind_ui, ui_actions, ui_positions
from zzz_story.sources.playback_tables import GameplayTables


def node(kind, **values):
    return Node("Game." + kind + ", Game", 1, [Entry(k, v) for k, v in values.items()])


def chat(action, sections):
    script = {"sections": sections, "city_ui": [action]}
    return {
        "kind": "Chat",
        "scenes": [{"chapter": "Chapter01"}],
        "assets": {"M": "m", "F": "f"},
        "dialogue": {"m": script, "f": deepcopy(script)},
    }


def test_only_typed_show_ui_configs_are_actions():
    show = "MainCityChatShowUINode"
    article = node("MainCityChatShowPostConfig", PostId=7)
    values = [
        node(show, Config=article),
        node("Other", Config=article),
        node(show, Config=node("MainCityChatShowJourneyConfig", startNodeID=1, endNodeID=True)),
        node(show, Config=node("Other", PostId=7)),
        node(show, Config=node("MainCityChatBeginUIGameConfig", GameId=3, NpcId=4, StoreConfigId=5)),
    ]
    assert ui_actions([values]) == [
        {"kind": "post", "post": 7, "at": [0, 0]},
        {"kind": "game", "game": 3, "npc": 4, "store": 5, "at": [0, 4]},
    ]
    proofs = {"a": {"city_ui": ui_actions([values])}, "b": {"city_ui": ui_actions([values])}}
    assert bind_ui(proofs, NS(tables={}), None, {"a"}) == {}
    assert proofs["a"]["city_ui"] and not proofs["b"]


@pytest.mark.parametrize("problem", [None, "category", "name", "text", "wrong_key", "duplicate", "missing"])
def test_only_unique_typed_message_item_can_open_the_verified_letter(monkeypatch, problem):
    values = [
        node("MainCityChatShowUINode", Config=node("MainCityChatShowMessageItem", ItemConfigId=8)),
        node("MainCityChatShowUINode", Config=node("AnotherConfig", ItemConfigId=8)),
        node("MainCityChatShowUINode", Config=node("MainCityChatShowMessageItem", ItemConfigId=True)),
    ]
    actions = ui_actions([values])
    assert actions == [dict(kind="item", item=8, at=[0, 0])]
    stem = "MessageItem_8_"
    fields = {1: stem + "name", 6: stem + "des", 22: "MessageItem"}
    item = NS(number=lambda i: 71 if problem == "category" else 72, text=fields.get)
    data = NS(tables={"Item": NS(reference=lambda: {"block": 3})})
    monkeypatch.setattr("zzz_story.sources.city_ui._table", lambda d, k: {8: item})
    record = {M.ITEM_ID: 8, M.ITEM_TEXT_1: stem + "title", M.ITEM_TEXT_2: stem + "detail"}
    if problem == "wrong_key":
        record[M.ITEM_TEXT_2] = "MessageItem_9_detail"
    docs = [record] * (2 if problem == "duplicate" else 1)
    text = {
        stem + "name": "别的信" if problem == "name" else "来信",
        stem + "title": "来信",
        stem + "des": "背包描述",
        stem + "detail": " " if problem == "text" else "正文",
        "MessageItem_9_detail": "正文",
    }
    proof = {"city_ui": actions, "sections": [[{"ui": [[-1, -1], [-1, -1]]}]]}
    report = bind_ui({"a": proof}, data, text, {"a"}, message_items=None if problem == "missing" else docs)
    assert report["Item"]["resolved"] == int(problem is None)
    action = ui_positions(proof)[0, 0]
    assert action["item"] == 8
    if problem:
        assert "attachment" not in action
    else:
        assert action["attachment"] == dict(
            title="来信", body="正文", keys=dict(title=stem + "title", body=stem + "detail")
        )


@pytest.mark.parametrize("at", [[True, 0], [-1, 0], [0, -1], [0, 0], [1, 1], [4, 0]])
def test_reject_wrong_ui_address(at):
    with pytest.raises(ValueError, match="界面"):
        ui_positions(
            {"city_ui": [{"kind": "post", "post": 7, "at": at}], "sections": [[{"say": []}], [{"ui": [[0, 0]]}]]}
        )


def scenario(quest=7):
    term = {"id": 11, "kind": 3014, "state": 3, "quest": quest}
    j = {
        1: {"id": 1, "kind": 1, "chapter": 4, "next": [2]},
        2: {"id": 2, "kind": 2, "chapter": 4, "next": [3]},
        3: {
            "id": 3,
            "kind": 4,
            "chapter": 4,
            "next": [],
            "name_key": "Journey_ChapterReward",
            "completion": {"logic": "single", "terms": [term]},
        },
    }
    index = NS(
        journey=j,
        steps={
            k: {"id": k, "chain": 6, "offset": k - 6, "parent": 101, "open_end": k == 7, "resource_groups": [55]}
            for k in (6, 7)
        },
        legacy={"object:22": {"id": "object:22", "position": "a", "alternate": "b", "sole": [7]}},
    )
    item = chat(
        {"at": [1, 0], "kind": "journey", "start": 1, "end": 3},
        [[{"options": [["yes", [1, 0]], ["no", [2, 0]]]}], [{"ui": [[2, 0]]}], [{"say": []}]],
    )
    points = [{"node": 2, "step": 6}]
    return index, item, points


def test_journey_requires_single_same_chapter_reward_and_monotone_path():
    index, _, points = scenario()
    reward = chapter_reward(index, points)
    assert reward_step(index, reward) == 7
    index.steps[7]["resource_groups"] = [99]
    assert reward_step(index, reward) is None
    for key, changes in (
        (1, {"next": [2, 3]}),
        (1, {"next": [1]}),
        (3, {"chapter": 9}),
        (3, {"kind": 2}),
        (3, {"next": [1]}),
        (3, {"completion": {"logic": "any", "terms": []}}),
    ):
        other = deepcopy(index)
        other.journey[key].update(changes)
        assert not chapter_reward(other, points)
    index.journey[3]["completion"]["terms"][0]["state"] = 1
    assert not chapter_reward(index, points)


@pytest.mark.parametrize("quest,scope", [(7, "step"), (101, "parent")])
def test_reward_paths_distinguish_step_from_parent_and_require_both_routes(quest, scope):
    index, item, points = scenario(quest)
    reward = chapter_reward(index, points)
    matches = interface_candidates(index, item, reward, {6, 7})
    assert list(matches) == [7] and matches[7][0]["scope"] == scope
    assert matches[7][0]["conditional"] == ["M", "F"]
    assert not interface_candidates(index, item, reward, {6})
    assert not interface_candidates(index, item, {**reward, "start": 9}, {6, 7})
    item["dialogue"]["m"]["sections"][0] = [{"jump": [2, 0]}]
    assert not interface_candidates(index, item, reward, {6, 7})
    assert not list(actions_for(item, "M"))
    assert list(actions_for(item, "F"))[0]["paths"] == [[{"at": [0, 0], "branch": 0}]]


def test_parent_requires_last_commission_chain_end_and_an_unambiguous_target():
    index, item, points = scenario(101)
    reward = chapter_reward(index, points)
    index.steps[7]["open_end"] = False
    assert not interface_candidates(index, item, reward, {6, 7})
    index.steps[7]["open_end"] = True
    index.legacy["object:30"] = {**index.legacy["object:22"], "id": "object:30"}
    assert not interface_candidates(index, item, reward, {6, 7})


def test_shared_game_target_keeps_all_same_chapter_candidates_and_writes():
    action = {"at": [0, 0], "kind": "game", "game": 31, "npc": 12, "store": 22, "config": {"type": 1, "level": 3}}
    item = chat(
        action, [[{"ui": [[1, 0], [2, 0]]}], [{"set": {"GameCompleted": 1}}], [{"set": {"GameCompleted": 0}}]]
    )
    index = NS(
        steps={k: {"parent": 1} for k in [3, 4]}, legacy={"object:12": {"owners": [3, 4, 7], "position": "P"}}
    )
    result = interface_candidates(index, item, None, {3, 4})
    assert list(result) == [3, 4] and result[3][0]["candidates"] == [3, 4]
    index.steps[4]["parent"] = 2
    assert not interface_candidates(index, item, None, {3, 4})
    assert [w["value"] for w in next(actions_for(item, "F"))["writes"]] == [1, 0]
    item["dialogue"]["f"]["sections"][1] = [{"set": {"Other": 1}}]
    assert not interface_candidates(index, item, None, {3})


def test_result_writes_are_not_a_quest_call():
    item = chat(
        {},
        [
            [{"options": [["go", [1, 0]], ["later", [2, 0]]]}],
            [{"set": {"EnterHollowQuest": 1}}],
            [{"set": {"EnterHollowQuest": 0}}],
            [{"set": {"FinishTask": 1}}],
        ],
    )
    for v in item["dialogue"].values():
        del v["city_ui"]
    assert [(r["kind"], r["name"], r["value"]) for r in actions_for(item, "M")] == [
        ("write", "EnterHollowQuest", 1),
        ("write", "EnterHollowQuest", 0),
    ]
    assert not interface_candidates(NS(), item, None, {1})


def test_articles_need_a_source_and_identical_keys_across_scripts():
    src = {"block": "1", "cab": "2", "sha256": "f" * 64}
    table = "InterknotConfig"
    action = {
        "at": [0, 0],
        "kind": "post",
        "post": 7,
        "article": {
            "keys": {"author": "poster", "body": "content", "title": "subject"},
            "author": "A",
            "body": "B",
            "title": "T",
        },
    }
    item = chat(action, [[{"ui": [[1, 0]]}], [{"say": []}]])
    index = NS(media={"item": item}, legacy={"level:1": {}}, diagnostics={})
    with pytest.raises(ValueError, match="资源"):
        check_interfaces(index, GameplayTables())
    index.diagnostics = {
        "data": {"tables": {table: src}},
        "dialogue": {"city_ui": {table: {"status": "checked", "source": src}}},
    }
    check_interfaces(index, GameplayTables())
    action["article"]["body"] = "different"
    with pytest.raises(ValueError, match="矛盾"):
        check_interfaces(index, GameplayTables())
