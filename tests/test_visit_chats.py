"""Offline checks for the reviewed visit, including the misleading PartnerCat tag."""

from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from types import SimpleNamespace

import pytest

from scripts.branch_history import load_history
from zzz_story.domains.agents import _interactions, _link_interactions, _roster
from zzz_story.filecfg import AvatarFields, CommonFields
from zzz_story.lore_machine import Documents, SourceTextMap
from zzz_story.playback.dialogue_graph import control_graph, reunions
from zzz_story.playback.visit_chats import visit_chats
from zzz_story.sources import visit_chats as source
from zzz_story.speakers import SpeakerIndex, SpeakerInfo, SpeakerStats
from zzz_story.textmap import TextMap

CAT = "PartnerTalkChat_PartnerCat_0519"
OTHER = "PartnerTalkChat_PartnerCat_0005_01"


def test_reviewed_graph_has_two_greeting_joins_and_distinct_shop_replies():
    proof = source.reviewed_chats()
    groups = proof["groups"]
    assert list(groups) == list(source.SCENES)
    assert [t["prop"] for t in proof["targets"].values()] == ["Hamburger:true", "", ""]
    opening, recommendation, work, end = [g["scripts"] for g in groups.values()]
    assert len(opening) == len(recommendation) == len(work) == 1 and len(end) == 2
    assert opening[0]["look"] == recommendation[0]["look"] == [0, 1, 900118]
    assert opening[0]["trust"] == [[2, 0, 101011]] and opening[0]["exit"] == [2, 2, 50020]
    assert work[0]["look"] == [0, 1, 900153] and not work[0]["exit"]
    assert end[0]["sections"] == end[1]["sections"] and end[0]["sha256"] != end[1]["sha256"]
    for side in "FM":
        nodes, edges = control_graph(opening[0]["sections"], side)
        assert reunions(nodes, edges)[0] == {(0, 4): (1, 2), (1, 2): (2, 0)}
        nodes, edges = control_graph(work[0]["sections"], side)
        assert edges[(1, 3)] == [(2, 0), (3, 0)]
        assert reunions(nodes, edges)[0] == {(1, 3): None}
        assert "boundary" in nodes[edges[3, 1][0]] and not edges[2, 0]
    _, _, snapshots, _ = load_history()
    entries = [s["visit_chats"][30040039] for s in snapshots.values()]
    assert len(entries) == 7 and len({r["rest"] for r in entries}) == 1
    assert [r["opening"] for r in entries] == ["好巧，你也在。"] * 6 + ["绳匠，你来了。"]


@pytest.fixture
def interaction(monkeypatch):
    # Synthetic text at the real branch addresses. No game files required.
    proof = source.reviewed_chats()
    scene = proof["groups"][CAT]
    script, = scene["scripts"]
    path = script["asset"]
    keys = source.keys_for(CAT)
    text = {k: f"文字{n}" for n, k in enumerate(keys)}
    text.update({source.AVATAR: "安比", OTHER: "喵", "LoadingQuest_60023": text[keys[0]]})
    scene["text"] = source.signature([[k, text[k]] for k in keys])
    speakers, occurrences, options = {}, {}, set()
    for i, group in enumerate(script["sections"]):
        for j, node in enumerate(group):
            option = "options" in node
            for k in node.get("say", [o[0] for o in node.get("options", ())]):
                if option:
                    options.add(k)
                occ = dict(section=i, node=j, is_option=option, actor_id=None if option else 1011)
                occurrences[k] = [occ]
                link = dict(assets=[path], sides=["F", "M"], avatars=[] if option else [source.AVATAR],
                            is_option=option, is_narration=False, occurrences=[dict(occ, asset=path)])
                speakers[k] = SpeakerInfo(None if option else "安比", None, 0.98, "perform", False, None, link)
    script["occurrences"] = source.signature(occurrences)
    monkeypatch.setattr("zzz_story.domains.visit_dialogue.reviewed_chats", lambda: proof)
    avatar = {CommonFields.ID: 1011, AvatarFields.NAME_KEY: source.AVATAR, AvatarFields.CODE: "anbi"}

    def extract():
        tm = TextMap(dict(reversed(list(text.items()))), "CHS")
        machine = Documents(tm, "M")
        machine.begin("agents", "1011", "安比", "agents/test.md", doc_type="agent")
        machine.end()
        data = SourceTextMap(tm, machine)
        roster = _roster(tm, [avatar], None, "M")
        streams = defaultdict(list)
        info = _interactions(data, roster, SpeakerIndex(speakers, SpeakerStats(), options),
                             {"cat_inkky"}, streams, "M")
        assert [r["source_key"] for r in streams["cat_inkky"]] == [OTHER]
        _link_interactions(data, info.audit, roster.playable_ids)
        doc = machine.documents["lore:agents:agent:1011"]
        return [r for r in info.audit if r["source_key"] != OTHER], doc["items"]

    return SimpleNamespace(extract=extract, text=text, keys=keys, speakers=speakers, avatar=avatar, script=script)


def test_whole_event_moves_once_with_options_before_their_answers(interaction):
    rows, items = interaction.extract()
    assert all(r["agent_id"] == "1011" and r["event_tag"] == "PartnerCat" for r in rows)
    assert [int(i["source_key"][-2:]) for i in items] == [2, 3, 4, 5, 6, 7, 9, 8, 10, 1]
    assert all("正事" in i["scene_title"] for i in items[:-1]) and "加载" in items[-1]["scene_title"]
    by_id = {int(r["sequence"]): r for r in rows}
    assert by_id[7]["visit_context"]["target"] == by_id[9]["visit_context"]["at"] == [2, 0]
    assert by_id[8]["visit_context"]["target"] == by_id[10]["visit_context"]["at"] == [3, 0]
    assert "boundary" in by_id[10]["visit_context"]
    assert all(by_id[k]["line_order_source"] == "dialogue_graph" for k in range(2, 11))
    assert by_id[1]["line_order_source"] == "source_key" and not by_id[1]["speaker"]
    assert by_id[1]["line_type"] == "text" and by_id[1]["speaker_status"] == "not_applicable"
    assert "step" not in by_id[1]["visit_context"]
    assert all(r["chronology_status"] == "unknown" for r in rows)


@pytest.mark.parametrize("damage", [
    lambda a: a.text.pop(a.keys[4]),
    lambda a: a.text.update({a.keys[3]: "不同文字"}),
    lambda a: a.text.update({CAT + "_11": "额外行"}),
    lambda a: a.text.pop("LoadingQuest_60023"),
    lambda a: a.speakers.pop(a.keys[5]),
    lambda a: a.speakers[a.keys[1]].perform["occurrences"][0].update(actor_id=1021),
    lambda a: a.speakers[a.keys[7]].perform["occurrences"][0].update(node=0),
    lambda a: a.speakers[a.keys[2]].perform.update(sides=["M"]),
    lambda a: a.avatar.update({CommonFields.ID: 1021}),
    lambda a: a.script.update(look=[0, 1, 900124]),
])
def test_incomplete_or_conflicting_visit_never_falls_back_to_cat(interaction, damage):
    damage(interaction)
    rows, items = interaction.extract()
    assert not items
    assert rows and all(r["agent_id"] is None and "visit_context" not in r for r in rows)


def test_other_versions_missing_audits_and_changed_owners_cannot_gain_chats():
    proof = source.reviewed_chats()["sources"]
    data = dict(revision=proof["revision"], tables={k: {"sha256": v} for k, v in proof["tables"].items()})
    manifest = dict(source_version="3.4.0", language="CHS", files={k: {"sha256": v} for k, v in proof["files"].items()},
                    playback={"diagnostics": {"data": data}})
    visit = dict(parent=10050062, name="安比", partner=101011, npc=100172041, steps=list(source.STEPS),
                 objects=list(source.STEPS.values()), memory=dict(media="perform:10040001"))
    index = SimpleNamespace(steps={4025207: dict(partner_visit=visit)})
    reader = SimpleNamespace(manifest=manifest, has_member=lambda _: False)
    assert visit_chats(reader, index) is None
    reader.has_member = lambda _: True
    changed = deepcopy(reader)
    changed.manifest["files"]["FileCfg/PerformTemplateTb.json"]["sha256"] = "0" * 64
    assert visit_chats(changed, index) is None
    index.steps[10050014] = dict(parent=10050062, city_targets=[900118], city_events=[],
                                 completion={"terms": []}, activation={"terms": []})
    index.steps[4025208] = dict(city_targets=[900118])
    with pytest.raises(ValueError, match="站位不唯一"):
        visit_chats(reader, index)
