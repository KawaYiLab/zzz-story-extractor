import json
import struct

import flatbuffers
import pytest
from flatbuffers import flexbuffers

from zzz_story.playback.storage import build_playback
from zzz_story.sources.gameplay import (
    Asset,
    DataAssets,
    SourceMismatch,
    _text_asset,
    group_floors,
    group_suites,
    load_assets,
    view_script,
)
from zzz_story.sources.playback_tables import GameplayTables, Row, rows, verify_snapshot
from zzz_story.sources.tables import ARCHIVE, ONGOING, PERFORM, QUESTS, InputTables


def test_group_state_and_member_parameters_come_from_declared_bindings():
    args = [{"Key": "ChatID", "IntValue": 27, "ParamType": "Int"}]
    member = {
        "ConfigID": 17,
        "Backstage": True,
        "ViewObjectOverrideMap": {"ConfigDFScriptTrait.InitParam": {"Elements": args}},
    }
    state = {
        "Index": 4,
        "SuiteGraph": {"DFScriptName": "GroupGraph_90_1", "InitParam": args},
        "RefTriggerKey": ["zone"],
        "RefMembers": [member],
    }
    trait = {"$type": "ConfigDFScriptTrait", "DFScriptName": "GroupGraph_55", "isDisable": False}
    config = {
        "GroupId": 55,
        "SuiteVersion": "V2",
        "Members": [{"ConfigID": 17, "Type": "Global", "ViewObjectID": 91}],
        "GroupViewObjectTrait": [trait, {**trait, "isDisable": True}],
        "SuiteV2List": [state, {**state, "Index": 5, "SuiteGraph": None, "RefMembers": []}],
    }
    raw = flexbuffers.Dumps({"Group": config})
    base, active, terminal = group_suites(raw, 55)
    assert base.index == 0 and base.script == "GroupGraph_55"
    assert (active.script, active.index, active.trigger_keys) == ("GroupGraph_90_1", 4, ("zone",))
    assert active.parameters == (("ChatID", 27),)
    assert active.backstage == (17,) and not terminal.backstage
    assert active.members[0].view == 91 and active.members[0].parameters == (("ChatID", 27),)
    assert not terminal.script and terminal.index == 5
    with pytest.raises(SourceMismatch):
        group_suites(raw, 56)
    config["SuiteV2List"].append(state)
    with pytest.raises(SourceMismatch, match="重复"):
        group_suites(flexbuffers.Dumps({"Group": config}), 55)
    assert group_floors(flexbuffers.Dumps({"FloorEntries": [{"FloorID": 21, "GroupIDs": [55]}]})) == {55: [21]}
    view = flexbuffers.Dumps({"ViewObject": {"ViewObjectID": 91, "Traits": [trait]}})
    assert view_script(view, 91) == "GroupGraph_55"
    assert view_script(view, 92) is None
    assets = DataAssets("r", "hash")
    assets.add("Group_55", Asset(view, "b", "c"))
    assert not assets.groups
    assets.add("Group_55", Asset(raw, "b", "c"))
    assert assets.groups["Group_55"].data == raw
    assets.add("GroupGraph_2_1_Text", Asset(b"x", "b", "c"))
    with pytest.raises(SourceMismatch, match="不同版本"):
        assets.add("GroupGraph_2_1_Text", Asset(b"y", "b", "c"))


def test_serialized_unity_text_asset_name_and_payload_lengths_are_checked():
    raw = struct.pack("<I", 3) + b"abc\0" + struct.pack("<I", 2) + b"\x00\xff\x00\x00"
    assert _text_asset(raw) == ("abc", b"\x00\xff")
    for broken in (raw[:2], raw[:10], raw[:13], struct.pack("<I", 5000) + raw[4:]):
        with pytest.raises(SourceMismatch):
            _text_asset(broken)


def test_filecfg_slot_offsets_vectors_and_defaults():
    b = flatbuffers.Builder(128)
    text = b.CreateString("GroupID:55|SuiteDisk:6")
    b.StartVector(4, 2, 4)
    b.PrependUint32(8)
    b.PrependUint32(15)
    vector = b.EndVector()
    b.StartObject(5)
    b.PrependInt32Slot(0, 83, 0)
    b.PrependUOffsetTRelativeSlot(1, text, 0)
    b.PrependUOffsetTRelativeSlot(4, vector, 0)
    row = b.EndObject()
    b.StartVector(4, 1, 4)
    b.PrependUOffsetTRelative(row)
    vector = b.EndVector()
    b.StartObject(1)
    b.PrependUOffsetTRelativeSlot(0, vector, 0)
    b.Finish(b.EndObject())
    data = bytes(b.Output())
    (parsed,) = rows(data)
    assert parsed.number(0) == 83
    assert parsed.text(1) == "GroupID:55|SuiteDisk:6"
    assert parsed.numbers(4) == (15, 8)
    assert (parsed.text(8), parsed.numbers(7), parsed.number(11)) == ("", (), 0)
    with pytest.raises(SourceMismatch):
        list(rows(b"\xff\xff\xff\xff"))
    with pytest.raises(SourceMismatch):
        Row(struct.pack("<i", 1000), 0).number(0)


def test_explicit_source_fallback_instead_of_cross_version_joins(tmp_path, monkeypatch):
    from zzz_story.sources import gameplay

    def run(game, client="CNPRODWin3.4.0"):
        return build_playback(game, client, "3.4.0", None, None, None, [], [], [])[1]

    assert run(None)["reason"] == "no_game"
    assert run(tmp_path, "CNPRODWin13.4.0")["reason"] == "unsupported_version"
    monkeypatch.setattr(gameplay, "resource_block_dirs", lambda _: [tmp_path / "Blocks"])
    assert run(tmp_path)["reason"] == "no_data_manifest"
    manifest = tmp_path / "data_version"
    entry = {"remoteName": "Blocks/Data/1.blk", "fileSize": 4, "md5": "1234", "tags": [2]}
    manifest.write_text(json.dumps({"files": [entry]}))
    block = tmp_path / entry["remoteName"]
    block.parent.mkdir(parents=True)
    block.write_bytes(b"data")
    monkeypatch.setattr(gameplay, "extract_mhy_named_files", lambda _: pytest.fail("must check hash first"))
    with pytest.raises(SourceMismatch, match="缺少同版本"):
        load_assets(tmp_path, manifest)
    assert run(tmp_path)["reason"] == "source_mismatch"


def test_matching_version_but_different_conditions_is_rejected(tmp_path):
    payload = tmp_path / "q"
    payload.touch()
    sources = InputTables({QUESTS: payload, ONGOING: payload, ARCHIVE: payload, PERFORM: payload}, lambda _: [])
    with pytest.raises(SourceMismatch, match="任务条件"):
        verify_snapshot(GameplayTables(expressions={1: ("", "2")}), sources)
