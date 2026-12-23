"""Regression checks for the separate ChapterTGS comparison layer."""

import json
from copy import deepcopy

import pytest

from scripts.branch_assets import reviewed, token_for
from scripts.branch_history import digest
from scripts.branch_meeting import (
    CAST,
    CHATS,
    NUMBERS,
    PROJECTION,
    STEPS,
    UNTIMED,
    check_historical_meeting,
    projection,
)
from scripts.branch_meeting_checks import _choices, meeting_links
from scripts.build_branch_history import render
from scripts.export_season1 import _history_inputs
from zzz_story.playback.dialogue_graph import control_graph
from zzz_story.sources.reviewed import for_revision


def _manifest():
    sources = json.loads(PROJECTION.read_bytes())["sources"]
    details = dict(revision=sources["revision"], tables={k: dict(sha256=v) for k, v in sources["tables"].items()})
    return dict(language="CHS", source_version="3.4.0", files={k: dict(sha256=v) for k, v in sources["files"].items()},
                playback=dict(diagnostics=dict(data=details, rescue_city=dict(track=True))))


def test_rechecked_patch_requires_the_complete_proof_and_cannot_mix_old_inputs():
    manifest = _manifest()
    data = manifest["playback"]["diagnostics"]["data"]
    original = json.loads(PROJECTION.read_bytes())
    data["revision"] = "21395382"
    current = for_revision(original, data["revision"])
    assert digest(current) == "2adcab20893feb03837282984305620c03a78cdf8e8996fca70d604a11792e51"
    assert original["sources"]["revision"] == "21075041"
    data["tables"] = {k: dict(sha256=v) for k, v in current["sources"]["tables"].items()}
    with pytest.raises(ValueError, match="版本不同"):
        _history_inputs(manifest)
    manifest["files"] = {k: dict(sha256=v) for k, v in current["sources"]["files"].items()}
    assert projection(manifest) == original["items"]
    original["items"].pop("perform:3019024")
    assert for_revision(original, data["revision"]) is original
    data["revision"] = "99999999"
    assert _history_inputs(manifest) == (False, {}, {})
    data["revision"] = ""
    with pytest.raises(ValueError, match="修订号"):
        _history_inputs(manifest)


def test_meeting_requires_matching_inputs_and_uses_the_exact_registration():
    manifest = _manifest()
    proof = projection(manifest)
    assert render(json.loads(PROJECTION.read_bytes())) == PROJECTION.read_text(encoding="utf8")
    assert set(proof) == {token_for(k) for k in NUMBERS}
    assert len({k for item in proof.values() for k in item["lines"]}) == 26
    for n in NUMBERS:
        item = proof[token_for(n)]
        assert reviewed()[n][0] == digest([item["type_id"], item["assets"]["M"], item["assets"]["F"]])
    assert "bubble" not in proof[token_for(UNTIMED)]
    script, = proof[token_for(UNTIMED)]["untimed"].values()
    assert script["raw_cue"] == ["Bubble_ChapterTGS_34_01", 0, 0]
    for changed in (manifest["files"], manifest["playback"]["diagnostics"]["data"]["tables"]):
        for value in changed.values():
            original = value["sha256"]
            value["sha256"] = "0" * 64
            with pytest.raises(ValueError, match="版本不同"):
                projection(manifest)
            value["sha256"] = original
    manifest["playback"]["diagnostics"]["rescue_source_check"] = dict(reverified_block=335937019, xxh64="1")
    with pytest.raises(ValueError, match="资源块"):
        projection(manifest)
    assert projection(dict(source_version="other")) == {}


def test_both_objectives_share_the_same_unassigned_pair():
    links = list(meeting_links(STEPS[0]))
    assert links == list(meeting_links(STEPS[1]))
    assert len(links) == 6 and {t for t, category, _ in links if category == "meeting_actor"} == {
        token_for(n) for n in CHATS
    }
    assert not list(meeting_links(10020253))
    assert list(meeting_links(10020257)) == [("perform:4019023", "meeting_bubble", {"mentions": "乔普师傅"})]
    names = {f"Chat_ChapterTGS_{n % 100}_Name{i}": c[2] for n in CHATS for i, c in enumerate(CAST.values(), 1)}
    city = {k: [None] * 4 + [[2312, 2313]] for k in STEPS}
    check_historical_meeting(city, names)
    with pytest.raises(ValueError, match="另有历史引用"):
        check_historical_meeting({**city, 777: [None] * 4 + [[2312]]}, names)
    with pytest.raises(ValueError, match="角色名"):
        check_historical_meeting(city, dict(names, Chat_ChapterTGS_25_Name2="铃"))


@pytest.mark.parametrize("side", ["F", "M"])
def test_optional_vendor_plan_cannot_be_promoted_to_mandatory_speech(side):
    item = projection(_manifest())["perform:3019025"]
    script = item["dialogue"][item["assets"][side]]
    choices = _choices(script, side)
    assert choices["responses"][1] == dict(option="Chat_ChapterTGS_25_04", lines=[[2, 0], [2, 1]])
    assert [2, 0] not in choices["required"] and choices["join"] == [1, 1]
    for key in ("redirect", "bypass", "repeat"):
        other = deepcopy(script)
        sections = other["sections"]
        if key == "redirect":
            sections[0][2]["options"][0][1] = [2, 0]
        elif key == "bypass":
            sections[2][2]["jump"] = [1, 2]
        else:
            sections[2][2]["jump"] = [1, 0]
        control_graph(sections, side)
        with pytest.raises(ValueError, match="汇合点"):
            _choices(other, side)
