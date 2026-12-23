from copy import deepcopy

import pytest

from zzz_story.playback.dialogue import _validated, connect_dialogues, validate_dialogue
from zzz_story.playback.evidence import Evidence
from zzz_story.playback.recovery import check_recovered, extend_media, recover
from zzz_story.sources.rescue_chat import rescue_line
from zzz_story.sources.rescue_gal import asset_path, rescue_gal_line
from zzz_story.speakers import SpeakerInfo, SpeakerStats, _index_from_speakers
from zzz_story.story.model import Candidates
from zzz_story.story.selection import speaker_keys
from zzz_story.textmap import TextMap


def test_tgs_gal_uses_exact_shared_registration_and_the_script_text_key_not_the_asset_number():
    token = "perform:1019004"
    key = "TGSGalGame_Chapter03_01"
    path = asset_path(token)
    item = dict(id=token, kind="GalGame", type_id=1, title_key="Title_1019004", binding="perform_asset",
                assets=dict(M=path, F=path), registry_only=True, rescue_dialogue=True)
    assert key in speaker_keys(TextMap({key: "旁白"}, "CHS"), Candidates([], {}, []), [])
    assert rescue_gal_line(item, key)
    assert not rescue_gal_line(item, "TGSGalGame_Chapter04_01")
    assert not rescue_gal_line(item, "TGSGalGame_Chapter03_Name1")
    assert not rescue_gal_line(dict(item, assets=dict(M=path, F=asset_path("perform:1019003"))), key)
    assert not rescue_gal_line(dict(item, registry_only=False), key)
    assert not rescue_gal_line(dict(item, rescue_dialogue=False), key)
    assert not rescue_gal_line(dict(item, id="perform:1019003"), "Chat_ChapterTGS_25_11")


def _rescue():
    key = "TGS_Chat10_01"
    path = "Data/ScriptConfig/Perform/Data/Chat/ChapterTGS/Chat_ChapterTGS_10.asset"
    occurrence = dict(
        asset=path,
        section=0,
        node=1,
        node_type="MainCityChatPlayStoryNode",
        parent_node_type="MainCityChatPlayStoryNode",
        text_field="dialogueKey",
        actor_id=7,
        is_option=False,
        is_narration=False,
        hide_name=False,
        avatar=None,
    )
    link = dict(assets=[path], occurrences=[occurrence], sides=["F", "M"], is_option=False, is_narration=False)
    item = dict(id="perform:5", kind="Chat", binding="perform_asset", assets={"M": path, "F": path}, lines=[])
    return item, key, link


def test_rescue_line_binds_only_the_actual_instruction_and_shared_asset():
    item, key, link = _rescue()
    assert rescue_line(item, key, link)
    for invalid in (key + "_Name01", key + "_Bubble", "TGS_Chat11_01", "TGS_Chat10_1"):
        assert not rescue_line(item, invalid, link)
    for changed in ({"registry_only": True}, {"kind": "Video"}, {"assets": {**item["assets"], "F": "other"}}):
        assert not rescue_line({**item, **changed}, key, link)
    occ = link["occurrences"][0]
    for changed in ({"is_option": True}, {"sides": ["M"]}, {"occurrences": [occ, occ]}, {"paired_key": key}):
        assert not rescue_line(item, key, {**link, **changed})
    for changed in ({"actor_id": True}, {"hide_name": True}, {"text_field": "textKey"}, {"asset": "other"}):
        assert not rescue_line(item, key, {**link, "occurrences": [{**occ, **changed}]})
    link["is_option"] = True
    occ.update(
        node_type="MainCityChatTransitionDisplayItem",
        parent_node_type="MainCityChatTransitionNode",
        is_option=True,
        actor_id=None,
        text_field="textKey",
    )
    assert rescue_line(item, key, link)
    occ["parent_node_type"] = "Unknown"
    assert not rescue_line(item, key, link)


def test_rescue_dialogue_round_trip_and_actor_proof():
    item, key, link = _rescue()
    path = link["assets"][0]
    speakers = _index_from_speakers(
        {key: SpeakerInfo(None, None, 0.0, "perform", False, perform=link)}, {key}, SpeakerStats()
    )
    actor = dict(actor=7, slot=2, entry=[0, 0], key=key + "_Name01", name="学生", lines=[[0, 1, key]])
    proof = {path: dict(sections=[[{"say": []}, {"say": [key]}]], rescue_actor=actor)}
    text = TextMap({key: "谢谢大家。"}, "CHS")
    assert not recover(item, proof, set(), speakers, text, 0)
    assert not recover(item, proof, {key}, speakers, text, 0, rescue=True)
    rows = recover(item, proof, set(), speakers, text, 0, rescue=True)
    (row,) = rows
    assert row["speaker"] == "学生" and row["speaker_source"] == "scene_alias"
    item.update(extend_media(item, rows), dialogue=proof)
    diag = {"dialogue": {"recovered": [row["line_id"]]}}
    check_recovered({item["id"]: item}, diag, rows)
    actor["actor"] = 8
    with pytest.raises(ValueError, match="出场记录"):
        check_recovered({item["id"]: item}, diag, rows)


def _case(monkeypatch, *, stale=False, shared=False, invalid=False):
    key = "GalGame_01_BlackScene"
    path = "Data/GalGame/Chapter010/transition.asset"
    occurrence = {
        "asset": path,
        "section": 0,
        "node": int(stale),
        "is_option": False,
        "is_narration": True,
        "avatar": None,
    }
    link = {
        "assets": [path],
        "occurrences": [occurrence],
        "is_option": False,
        "is_narration": True,
        "sides": ["M", "F"],
    }
    raw = {
        key: SpeakerInfo(None, None, 0.0, "perform", False, perform=link),
        "Galgame_Test": SpeakerInfo("甲", "A", 1, "voice"),
    }
    speakers = _index_from_speakers(raw, set(), SpeakerStats())
    assert speakers.lookup(key) is not None and speakers.lookup("Galgame_Test") is None
    text = TextMap({key: "与此同时，另一侧——"}, "CHS")
    media = {
        "perform:5": {
            "id": "perform:5",
            "kind": "GalGame",
            "assets": {"M": path, "F": path},
            "lines": [],
            "status": "no_indexed_text",
        }
    }
    if shared:
        media["perform:6"] = {**media["perform:5"], "id": "perform:6"}
    i = Evidence({}, {}, media, {1: {"entries": [{"media": "perform:5"}]}}, {}, {})
    proof = {path: {"sections": [[{"say": [key]}]], "block": 23, "cab": "cab", "object": -15, "sha256": "f" * 64}}
    if invalid:
        proof[path]["sections"][0].append({"jump": [0, 0]})
    monkeypatch.setattr("zzz_story.playback.dialogue.scan_dialogues", lambda *args: (proof, {}))
    extra = [{"line_id": "existing", "source_key": "published"}]
    connect_dialogues(i, None, [], extra, speakers=speakers, text=text)
    return i, extra


def test_old_script_key_outside_generic_grammar_is_recovered_after_full_validation(monkeypatch):
    i, extra = _case(monkeypatch)
    assert len(extra) == 2 and extra[0]["line_id"] == "existing"
    row = extra[-1]
    assert row["recovered_from"] == "perform:5" and row["order"] == 2
    assert row["line_id"] == "EX_GalGame_01_BlackScene"
    assert row["line_type"] == "narration"
    assert i.media["perform:5"]["lines"] == [row["line_id"]]
    check_recovered(i.media, i.diagnostics, extra)
    with pytest.raises(ValueError):
        check_recovered(i.media, i.diagnostics, list(reversed(extra)))
    row["text"] = "改写"
    with pytest.raises(ValueError, match="脚本"):
        check_recovered(i.media, i.diagnostics, extra)


@pytest.mark.parametrize("reason", ["stale", "shared", "invalid"])
def test_partial_or_ambiguous_recovery_does_not_mutate_existing_records(monkeypatch, reason):
    i, extra = _case(monkeypatch, **{reason: True})
    assert extra == [{"line_id": "existing", "source_key": "published"}]
    assert not i.diagnostics["dialogue"]["recovered"]
    assert not i.media["perform:5"]["lines"]


def test_old_chat_requires_a_live_spoken_or_black_screen_node_not_just_a_table_key():
    path = "Data/Chat/Chapter025/scene.asset"
    key = "Quest_Transition_8_1"
    occurrence = {
        "asset": path,
        "section": 0,
        "node": 1,
        "is_option": False,
        "is_narration": True,
        "node_type": "MainCityChatBlackScreenNode",
        "text_field": "dialogueKeys",
    }
    link = {
        "assets": [path],
        "occurrences": [occurrence],
        "is_option": False,
        "is_narration": True,
        "sides": ["M", "F"],
    }
    speaker = SpeakerInfo(None, None, 0.0, "perform", False, perform=link)
    speakers = _index_from_speakers({key: speaker}, set(), SpeakerStats())
    tm = TextMap({key: "天亮了。"}, "CHS")
    proof = {path: {"sections": [[{"say": ["existing"]}, {"say": [key]}]]}}
    item = {
        "id": "perform:13",
        "kind": "Chat",
        "assets": {"M": path, "F": path},
        "lines": ["old"],
        "scenes": [{"chapter": "Chapter025"}],
        "registry_only": True,
    }
    added = recover(item, proof, {"existing"}, speakers, tm, 10)
    assert len(added) == 1 and added[0]["family"] == "Chat" and added[0]["order"] == 11
    assert added[0]["line_type"] == "narration"
    candidate = extend_media({**item, "dialogue": proof}, added)
    check_recovered({"perform:13": candidate}, {"dialogue": {"recovered": [added[0]["line_id"]]}}, added)
    assert not recover({**item, "registry_only": False}, proof, {"existing"}, speakers, tm, 10)
    occurrence["node_type"] = "MainCityChatPlayStoryNode"
    assert not recover(item, proof, {"existing"}, speakers, tm, 10)


def test_relocation_requires_unique_key_in_same_asset_and_option_role():
    p = "test.asset"
    proof = {
        p: {"sections": [[{"say": []}, {"say": ["a"]}]], "block": 3, "cab": "cab", "object": 7, "sha256": "a" * 64}
    }
    item = {"kind": "Chat", "assets": {"M": p, "F": p}, "lines": ["a"]}
    rows = {
        "a": {
            "source_key": "a",
            "line_id": "a",
            "perform": {"occurrences": [{"asset": p, "section": 0, "node": 0, "is_option": False}]},
        }
    }
    original = deepcopy(rows)
    validated = _validated(item, proof, rows)
    assert validated["relocated"][p]["a"] == {"from": [0, 0], "to": [0, 1], "option": False}
    assert original == rows
    validated["relocated"][p]["a"]["from"] = [1, 2]
    with pytest.raises(ValueError, match="invalid_relocation"):
        validate_dialogue(validated, rows)
    for fields in ({"asset": "other.asset"}, {"is_option": True}):
        wrong = deepcopy(original)
        wrong["a"]["perform"]["occurrences"][0].update(fields)
        with pytest.raises(ValueError, match="missing_text"):
            _validated(item, proof, wrong)
    proof[p]["sections"][0].append({"say": ["a"]})
    with pytest.raises(ValueError, match="missing_text"):
        _validated(item, proof, rows)


def _shared_chat(monkeypatch, *, bad_path=None, voiced=False):
    key = "Chat_SceneObject00_22_03"
    paths = ["Data/Chat/one.asset", "Data/Chat/two.asset", "Data/Chat/unused.asset"]
    link = {
        "assets": paths,
        "occurrences": [
            {
                "asset": path,
                "section": 0,
                "node": 0,
                "is_option": True,
                "is_narration": False,
                "node_type": "MainCityChatTransitionDisplayItem",
                "parent_node_type": "MainCityChatTransitionNode",
                "text_field": "textKey",
            }
            for path in paths
        ],
        "is_option": True,
        "is_narration": False,
        "sides": ["F", "M"],
    }
    speaker = SpeakerInfo(None, None, 0.0, "perform", voiced, perform=link)
    speakers = _index_from_speakers({key: speaker}, set(), SpeakerStats())
    proof, media, story = {}, {}, []
    for n, path in enumerate(paths[:2], 1):
        end = f"end-{n}"
        token = f"perform:{n}"
        proof[path] = {
            "sections": [[{"options": [[key, [1, 0]]]}], [{"say": ["unknown" if n == bad_path else end]}]],
            "block": 9,
            "object": n,
            "cab": "cab",
            "sha256": "a" * 64,
        }
        media[token] = {
            "id": token,
            "lines": [end],
            "assets": {"F": path, "M": path},
            "kind": "Chat",
            "scenes": [{"chapter": "Chapter01"}],
            "registry_only": True,
        }
        story.append(
            {
                "line_id": end,
                "source_key": end,
                "perform": {"occurrences": [{"asset": path, "section": 1, "node": 0, "is_option": False}]},
            }
        )
    monkeypatch.setattr("zzz_story.playback.dialogue.scan_dialogues", lambda *args: (proof, {}))
    index = Evidence({}, {}, media, {}, {}, {})
    index.legacy = {"city:1": {}}
    extra = []
    connect_dialogues(index, None, story, extra, speakers=speakers, text=TextMap({key: "离开"}, "CHS"))
    assert len(link["occurrences"]) == 3 and len(paths) == 3
    check_recovered(media, index.diagnostics, extra)
    return index, extra


def test_shared_option_is_appended_once_and_checked_against_each_accepted_entry(monkeypatch):
    index, (row,) = _shared_chat(monkeypatch)
    assert row["line_type"] == "option" and row["text"] == "离开"
    assert row["recovered_from"] == "perform:1" and row["recovered_also"] == ["perform:2"]
    assert row["perform"]["assets"] == ["Data/Chat/one.asset", "Data/Chat/two.asset"]
    for token, item in index.media.items():
        assert item["lines"] == ["end-" + token[-1], row["line_id"]]
    index.media["perform:2"]["dialogue"]["Data/Chat/two.asset"]["sections"][0][0]["options"][0][0] = "other"
    with pytest.raises(ValueError, match="脚本"):
        check_recovered(index.media, index.diagnostics, [row])


def test_invalid_sibling_does_not_borrow_another_scripts_proof(monkeypatch):
    index, (row,) = _shared_chat(monkeypatch, bad_path=2)
    assert row["recovered_also"] == [] and row["perform"]["assets"] == ["Data/Chat/one.asset"]
    assert index.media["perform:2"]["dialogue_gap"] == "missing_text"
    assert index.media["perform:2"]["lines"] == ["end-2"]
    _, extra = _shared_chat(monkeypatch, voiced=True)
    assert not extra
