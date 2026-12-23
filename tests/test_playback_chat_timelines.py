"""Literal PlayTimeline calls in chat. No added dialogue or inferred task trigger."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from zzz_story.odin import Entry, Node
from zzz_story.playback.chat_timelines import (
    check_chat_timelines,
    timeline_effects,
    timeline_positions,
)
from zzz_story.playback.dialogue_graph import control_graph
from zzz_story.sources.chat_timelines import _director, check_binding, timeline_call

KEY = "Cutscene_Overnight_MainCharacter_01"
CAB = "CAB-" + "1" * 32


def _request(n, op="play", key=KEY):
    return {"at": [n, 0], "op": op, "timeline_key": key, "wait": False}


def test_timeline_request_requires_typed_flags_and_script_identity():
    args = dict(nodeType=32, TimelineKey=KEY, IsStop=False, WaitFinish=False)

    def read(**fields):
        values = {**args, **fields}
        node = Node("Logic.MainCityChatPlayTimelineNode, Logic", None, [Entry(k, v) for k, v in values.items()])
        return timeline_call(node, 1, 0)

    assert read() == _request(1)
    assert read(IsStop=True) == _request(1, "stop")
    assert read(WaitFinish=True)["wait"] is True
    for wrong in [dict(IsStop=0), dict(WaitFinish=1), dict(TimelineKey="../x"), dict(nodeType=33)]:
        assert read(**wrong) is None


def test_stop_needs_one_matching_play_on_all_paths_and_no_intervening_stop():
    sections = [
        [{"options": [["a", [1, 0]], ["b", [2, 0]]]}],
        [{"say": []}, {"jump": [3, 0]}],
        [{"say": []}, {"jump": [3, 0]}],
        [{"say": []}, {"jump": [4, 0]}],
        [{"say": []}],
        [{"say": []}],
    ]
    _, edges = control_graph(sections, "F")
    calls = [_request(1), _request(3, "stop"), _request(4, "stop"), _request(5)]
    proof = dict(sections=sections, timeline_calls=calls)
    result = timeline_effects(proof, edges)
    assert "play_at" not in result[3, 0] and (5, 0) not in result
    calls.append(_request(2))
    alternatives = timeline_effects(proof, edges)
    assert "play_at" not in alternatives[3, 0]
    assert all("ordinal" not in e for e in alternatives.values())
    sections[0][0]["options"][1][1] = [1, 0]
    _, edges = control_graph(sections, "F")
    result = timeline_effects(proof, edges)
    assert result[3, 0]["play_at"] == [1, 0] and "play_at" not in result[4, 0]
    calls[0]["timeline_key"] += "F"
    assert "play_at" not in timeline_effects(proof, edges)[3, 0]


def test_timeline_node_cannot_replace_text_or_share_an_address():
    for sections, calls in (
        ([[{"say": ["hello"]}]], [_request(0)]),
        ([[{"say": []}]], [_request(0), _request(0, "stop")]),
        ([[{"say": []}]], [_request(-1)]),
        ([[{"say": []}]], [dict(_request(0), wait="False")]),
    ):
        with pytest.raises(ValueError, match="invalid_chat_timeline"):
            timeline_positions(dict(sections=sections, timeline_calls=calls))


def test_director_requires_a_backlink_to_the_prefab_and_an_actual_external():
    def pointer(file, key):
        return SimpleNamespace(file_id=file, path_id=key)

    game = SimpleNamespace(m_IsActive=True, m_Name=KEY, m_Component=[SimpleNamespace(component=pointer(0, 2))])
    data = SimpleNamespace(m_Enabled=True, m_GameObject=pointer(0, 1), m_PlayableAsset=pointer(1, 3))
    file = SimpleNamespace(externals=[SimpleNamespace(path=f"archive:/{CAB}/{CAB}")])
    env = SimpleNamespace(
        objects=[
            SimpleNamespace(path_id=1, class_id=1, read=lambda: game),
            SimpleNamespace(path_id=2, class_id=320, read=lambda: data, assets_file=file),
        ]
    )
    assert _director(env, 1, KEY) == dict(director=2, file=1, external=CAB, playable=3)
    assert not _director(env, 1, KEY + "F")
    data.m_GameObject = pointer(0, 3)
    assert not _director(env, 1, KEY)
    data.m_GameObject = pointer(0, 1)
    data.m_PlayableAsset = pointer(2, 3)
    assert not _director(env, 1, KEY)


def test_verified_timeline_key_cannot_change_assets_or_disagree_with_report():
    asset = dict(block=1, cab=CAB, object=3, sha256="f" * 64)
    binding = {
        "path": f"CutScene_Runtime/{KEY}/{KEY}.prefab",
        "config": dict(asset, name="TimelineData"),
        "prefab": dict(asset, director=2, file=1, playable=3, external=CAB),
        "timeline": dict(asset, name=KEY + "_Timeline"),
    }
    check_binding(KEY, binding)
    for field, value in (("cab", "CAB-" + "c" * 32), ("object", 2), ("name", KEY + "F_Timeline")):
        bad = deepcopy(binding)
        bad["timeline"][field] = value
        with pytest.raises(ValueError, match="invalid_chat_timeline_asset"):
            check_binding(KEY, bad)
    proof = {"timeline_calls": [dict(_request(0), binding=binding)]}
    item = dict(kind="Chat", dialogue={"p": proof})
    report = {"verified": [KEY], "missing": []}
    index = SimpleNamespace(media={"m": item}, diagnostics={"dialogue": {"city_timelines": report}})
    check_chat_timelines(index)
    report["missing"].append(KEY)
    with pytest.raises(ValueError, match="资源状态矛盾"):
        check_chat_timelines(index)
