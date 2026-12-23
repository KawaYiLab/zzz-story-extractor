"""Small historical client fixtures. No game installation or network access required."""

import json
import struct

import pytest
import xxhash

from scripts.branch_client_graphs import named_graphs, read_document, standalone_graph
from scripts.check_detour_clients import (
    _blocks,
    _finish_flags,
    _references,
    _tag_references,
)
from zzz_story.odin import Entry, Node
from zzz_story.playback.city_timeline import call_order, city_cues
from zzz_story.playback.flow import trace_graph
from zzz_story.sources.gameplay import Suite
from zzz_story.sources.season_detours import mission_references


def test_client_block_requires_a_unique_matching_release_record(tmp_path):
    path = tmp_path / "Blocks" / "Data" / "1.blk"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"sample")
    row = dict(remoteName="Blocks/Data/1.blk", fileSize=6, md5=str(xxhash.xxh64(b"sample").intdigest()))

    def blocks(*rows):
        return list(_blocks(tmp_path, json.dumps({"files": rows}), [1]))

    assert blocks(row) == [(path, b"sample")]
    for bad in (dict(row, md5="1"), dict(row, fileSize=5), dict(row, remoteName="Blocks/../Data/1.blk")):
        with pytest.raises(ValueError, match="缺少资源块"):
            blocks(bad)
    with pytest.raises(ValueError, match="重复资源块"):
        blocks(row, dict(row, remoteName="Blocks/1.blk"))
    path.write_bytes(b"tamper")
    with pytest.raises(ValueError, match="校验失败"):
        blocks(row)


def test_reference_search_does_not_confuse_a_prefix_or_port_with_an_object():
    raw = {"items": [225050104, True, ["ID:10021139|State:3", "desk_2250501040", "910021139"]]}
    assert list(_references(raw, {1, 225050104, 10021139})) == [225050104, 10021139]
    doc = {"id": 1002, "nodes": [{"nodeId": 1002}, {"Name": "TargetNpcTag", "Param": {"Value": 2103}}],
           "params": {"npcTag": 102201, "npcType": 2328}}
    assert sorted(_tag_references(doc, {1002, 2103, 102201, 2328})) == [2103, 102201]


def test_mission_strings_and_list_are_separate():
    class Record:
        def text(self, slot):
            return {19: "12240101", 20: "12240111", 21: "0", 22: "12240111+1"}[slot]

    assert mission_references(Record()) == [[19, 12240101], [20, 12240111]]


def test_finish_flags_preserve_addresses_and_distinguish_absence_from_false():
    def play(value):
        return Node("MoleMole.GalGame.MainCityChatPlayStoryNode, Logic", None, [Entry("triggerOnFinish", value)])

    other = Node("MainCityChatLookIKNode", None)
    assert _finish_flags([[other]]) == dict(checked=0, enabled=[])
    assert _finish_flags([[play(False)], [other, play(True)]]) == dict(checked=2, enabled=[[1, 1]])
    for bad in (play(0), Node("MainCityChatPlayStoryNode", None)):
        with pytest.raises(ValueError, match="结束标记"):
            _finish_flags([[bad]])


def test_child_graphs_must_resolve_once_even_with_shared_or_cyclic_bindings():
    def asset(name, *children):
        return name, json.dumps(dict(GraphName=name, SubGraph=[dict(GraphName=n) for n in children])).encode()

    assets = [asset("a", "b", "c"), asset("c", "b"), asset("b", "a"), asset("unrelated", "missing")]
    assert [(name, children) for name, _, children in named_graphs(assets, {"a"}, (1, 7))] == [
        ("a", ["b", "c"]), ("b", ["a"]), ("c", ["b"])]
    for changed in (assets[:2], [*assets, assets[2]]):
        with pytest.raises(ValueError, match="缺失或同名 b"):
            list(named_graphs(changed, {"a"}, (1, 7)))
    assert list(named_graphs([], {"Date_Test"}, (1, 6))) == []
    with pytest.raises(ValueError, match="缺失"):
        list(named_graphs([], {"Date_Test"}, (1, 7)))


def test_early_graph_document_versions_preserve_lists_and_reject_corrupt_records():
    payload = (b"\x02\x01\0\0\0\x03ids\x01\x04\0\0\0\x04" + struct.pack("<i", 225050104)
               + b"\x03\x03abc\x06\x01\x07" + struct.pack("<f", 1.5))
    doc = {"ids": [225050104, "abc", True, 1.5]}
    assert read_document(b'{"ids":[225050104,"abc",true,1.5,],//a\n}', (1, 7)) == doc
    with pytest.raises(ValueError, match="duplicate"):
        read_document(b'{"name":"a", "name":"b"}', (1, 7))
    for version in ((2, 0), (2, 1)):
        assert read_document(payload, version) == doc
        for bad in (payload[:-1], payload + b"!", b"\x01\xff\xff\xff\xff", b"\x06\x02",
                    b"\x02\x02\0\0\0\x01x\x06\0\x01x\x06\0", b"\x07\0\0\x80\x7f",
                    b"\x01\x01\0\0\0" * 64 + b"\x06\x01", b"\xff"):
            with pytest.raises(ValueError):
                read_document(bad, version)
    with pytest.raises(ValueError, match="版本"):
        read_document(payload, (2, 2))


@pytest.fixture
def document():
    return dict(GraphName="sample", GraphCategory=3, NodeList=[
        dict(Id=5, Name="ShowOngoing", In=[
            dict(PortId=32, Name="In"), dict(PortId=33, Name="OngoingId", Param=220)]),
        dict(Id=8, Name="OnStartNode", Out=[dict(PortId=902, Name="Out", BindId=75)]),
        dict(Id=7, Name="ShowOngoing", In=[
            dict(PortId=75, Name="In"), dict(PortId=73, Name="OngoingId",
                                              Param=dict(Type=dict(MainType="Int32"), Value=210))],
             Out=[dict(PortId=76, Name="OnFinish", BindId=32)]),
    ])


def test_historical_callback_uses_port_ids_and_not_record_order(document):
    graph = standalone_graph(document, "sample")
    flow = trace_graph(graph, Suite(0, 0, graph.name, (), ()))
    flow["city"] = dict(id=11, quests=[123])
    order = call_order(city_cues(flow))
    assert order["precedes"] == [[7, 5]]
    assert [n["calls"] for n in order["calls"]] == [["ongoing:210"], ["ongoing:220"]]
    document["NodeList"][2]["In"][1]["ForwardId"] = 76
    assert standalone_graph(document, "sample").nodes[7].literal("OngoingId") is None


def test_standalone_requires_exact_owner_resolved_pins_and_typed_values(document):
    with pytest.raises(ValueError, match="名称"):
        standalone_graph(document, "other")
    with pytest.raises(ValueError, match="子图"):
        standalone_graph(dict(document, SubGraph=["child"]), "sample")
    pin = document["NodeList"][2]["In"][1]
    for field, invalid in (("PortId", 902), ("ForwardId", 999), ("Dynamic", 1)):
        with pytest.raises(ValueError, match="端口"):
            pin[field] = invalid
            standalone_graph(document, "sample")
        pin.pop(field)
        pin["PortId"] = 73
    pin["Param"]["Value"] = True
    with pytest.raises(ValueError, match="参数类型"):
        standalone_graph(document, "sample")
