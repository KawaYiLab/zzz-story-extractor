"""Actor/slot agreement is required even for lines already in the legacy catalog."""

from copy import deepcopy

import pytest

from zzz_story.playback.rescue_city import _check_cast
from zzz_story.sources.rescue_chat import (
    SHEPHERD_ASSET,
    SHEPHERD_KEYS,
    rescue_line,
    rescue_path,
)

PATH = "Data/ScriptConfig/Perform/Data/Chat/ChapterTGS/Chat_ChapterTGS_01.asset"
KEY = "Chat_ChapterTGS_01_01"
NAME = "Chat_ChapterTGS_01_Name1"


def _sample():
    proof = {
        "sections": [[{"say": []}, {"say": []}, {"say": [KEY]}]],
        "rescue_cast": [dict(slot=0, actor=2162, key=NAME, name="「牧羊人」", lines=[[0, 2, KEY, NAME]])],
        "rescue_marks": [[0, 0, "enter", 2162], [0, 1, "look", 2162], [0, 2, "speaker", 2162]],
    }
    hit = dict(
        section=0, node=2, asset=PATH, actor_id=2162, avatar=NAME, node_type="MainCityChatPlayStoryNode",
        parent_node_type="MainCityChatPlayStoryNode", text_field="dialogueKey", is_option=False,
        is_narration=False, hide_name=False,
    )
    row = dict(
        speaker="「牧羊人」", speaker_source="perform", speaker_status="resolved", source_key=KEY, line_type="dialogue",
        perform=dict(assets=[PATH], avatars=[NAME], sides=["M", "F"], is_option=False, occurrences=[hit]),
    )
    return proof, row


def test_registration_is_not_a_level_call_and_requires_both_routes():
    item = dict(kind="Chat", assets={"F": PATH, "M": PATH}, binding="perform_asset", registry_only=True)
    assert not rescue_path(item, city=True)
    item["rescue_context"] = {}
    assert rescue_path(item, city=True) == PATH and not rescue_path(item)
    item["assets"]["F"] = PATH.replace("_01.", "_02.")
    assert not rescue_path(item, city=True)


@pytest.mark.parametrize("index", range(7))
def test_shepherd_cross_prefix_requires_the_exact_shared_instruction(index):
    key = SHEPHERD_KEYS[index]
    option = index in (3, 4)
    s, n = [(0, 2), (0, 3), (0, 4), (0, 5), (0, 5), (1, 0), (1, 1)][index]
    item = dict(id="perform:3019002", kind="Chat", registry_only=True, binding="perform_asset",
                assets=dict(F=SHEPHERD_ASSET, M=SHEPHERD_ASSET), rescue_context={})
    occ = dict(section=s, node=n, asset=SHEPHERD_ASSET, is_option=option, is_narration=False, hide_name=False,
               actor_id=None if option else 2163, avatar="",
               text_field="textKey" if option else "dialogueKey",
               node_type="MainCityChatTransitionDisplayItem" if option else "MainCityChatPlayStoryNode",
               parent_node_type="MainCityChatTransitionNode" if option else "MainCityChatPlayStoryNode")
    link = dict(assets=[SHEPHERD_ASSET], sides=["F", "M"], is_option=option, occurrences=[occ])
    assert rescue_line(item, key, link, city=True)
    assert not rescue_line(item, key, link)
    assert not rescue_line(item, "TGS_Chat02_01", link, city=True)
    assert not rescue_line({**item, "id": "perform:3019026"}, key, link, city=True)
    for fields in (dict(node=n + 1), dict(section=2), dict(actor_id=2162), dict(avatar="another"),
                   dict(is_option=not option), dict(is_narration=True), dict(asset=PATH)):
        assert not rescue_line(item, key, {**link, "occurrences": [{**occ, **fields}]}, city=True)
    for fields in (dict(avatars=["another"]), dict(sides=["M"]), dict(copy_of=key), dict(occurrences=[occ, occ])):
        assert not rescue_line(item, key, {**link, **fields}, city=True)


@pytest.mark.parametrize("case", ["slot", "alias", "hidden", "asset", "actor", "look", "extra", "wrong_speaker", "option"])
def test_unverified_speaker_or_staging_is_rejected(case):
    script, row = _sample()
    _check_cast(script, [row], PATH)
    actor = script["rescue_cast"][0]
    hit = row["perform"]["occurrences"][0]
    if case == "slot":
        actor["slot"] = 1
    if case == "alias":
        actor["lines"][0][-1] = hit["avatar"] = "Other_Name"
        row["perform"]["avatars"] = ["Other_Name"]
    if case == "hidden":
        hit["hide_name"] = True
    if case == "asset":
        hit["asset"] += "F"
    if case == "actor":
        hit["actor_id"] += 1
    if case == "look":
        script["rescue_marks"][1][3] += 1
    if case == "extra":
        actor["lines"].append(deepcopy(actor["lines"][0]))
    if case == "wrong_speaker":
        row["speaker"] = "另一个人"
    if case == "option":
        hit["is_option"] = row["perform"]["is_option"] = True
    with pytest.raises(ValueError):
        _check_cast(script, [row], PATH)
