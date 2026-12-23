from copy import deepcopy

import pytest

from zzz_story.playback.city import specification, trace_city
from zzz_story.playback.city_tasks import trigger_edges
from zzz_story.playback.city_timeline import call_order, city_cues
from zzz_story.playback.evidence import Evidence
from zzz_story.playback.presentation import passages, path_text
from zzz_story.playback.relations import Transitions, path_calls
from zzz_story.playback.script import ScriptError
from zzz_story.playback.verification import _check_flow
from zzz_story.sources.city_graphs import _document
from zzz_story.sources.playback_tables import CityFile


def test_call_order_uses_completion_dependencies_and_preserves_isolated_branches():
    early = {"node": 99, "calls": ["ongoing:44"]}
    late = {"node": 7, "calls": ["perform:8"], "wait": {"inputs": [{"node": 3, "actor": "player"}, early]}}
    separate = {"node": 6, "calls": ["ongoing:44"]}
    joined = {"node": 4, "calls": ["ongoing:45"], "wait": {"inputs": [late, separate]}}
    order = call_order({4: joined, 7: late, 6: separate, 99: early})
    assert order["order"] == "partial"
    assert order["calls"][-1] == joined
    assert order["calls"].index(early) < order["calls"].index(late)
    assert sorted(order["precedes"]) == [[6, 4], [7, 4], [99, 7]]
    assert call_order({99: early, 6: separate})["order"] == "unordered"
    assert call_order({7: late, 99: early})["calls"] == [early, late]


def test_call_order_rejects_wrong_anchors_or_cycles():
    a = {"node": 3, "calls": ["ongoing:20"], "after": {"node": 4, "calls": ["ongoing:21"]}}
    b = {"node": 4, "calls": ["ongoing:21"], "after": {"node": 3, "calls": ["ongoing:20"]}}
    with pytest.raises(ValueError, match="循环"):
        call_order({3: a, 4: b})
    with pytest.raises(ValueError, match="前置节点"):
        call_order({3: a})
    with pytest.raises(ValueError, match="前置节点"):
        call_order({3: a, 4: {"node": 4, "calls": ["ongoing:22"]}})


def test_trigger_edges_separate_task_paths_from_script_order_and_keep_parallel_calls_unordered():
    rows = [
        {
            "chapter": "Chapter070",
            "step": 4070105,
            "city_path": {"next": [4070106]},
            "city_targets": [600701056],
            "context_only": ["perform:807013002"],
            "context_evidence": [
                {
                    "media": "perform:807013002",
                    "actions": [
                        {"action": "focused_npc", "value": 600701056},
                        {"action": "game", "value": 1001073, "npc": 600701056},
                    ],
                    "target_values": [600701056],
                }
            ],
            "city_scripts": [
                {
                    "graph": 407011,
                    "script": "Chapter070_4070105",
                    "calls": [
                        {"node": 5, "calls": ["perform:10700070"]},
                        {
                            "node": 9,
                            "calls": ["ongoing:110701006", "ongoing:110701007"],
                        },
                    ],
                    "precedes": [[5, 9]],
                }
            ],
        },
        {"chapter": "Chapter070", "step": 4070106, "city_path": {"next": []}, "city_scripts": []},
    ]

    edges = trigger_edges(rows)
    pairs = {
        (edge["from"]["kind"], edge["from"]["id"], edge["to"]["kind"], edge["to"]["id"], edge["relation"])
        for edge in edges
    }
    assert ("task", 4070105, "task", 4070106, "task_path") in pairs
    assert ("task", 4070105, "city_object", 600701056, "task_target") in pairs
    assert ("task", 4070105, "media", "perform:807013002", "scene_clue") in pairs
    assert ("task", 4070105, "media", "perform:807013002", "target_scene_match") in pairs
    assert ("task", 4070105, "media", "perform:10700070", "script_call") in pairs
    assert ("media", "perform:10700070", "media", "ongoing:110701006", "script_order") in pairs
    assert ("media", "perform:10700070", "media", "ongoing:110701007", "script_order") in pairs
    assert not any(edge["relation"] == "script_order" and edge["from"]["id"] == "ongoing:110701006" for edge in edges)
    assert next(edge for edge in edges if edge["relation"] == "scene_clue")["confidence"] == "context"
    match = next(edge for edge in edges if edge["relation"] == "target_scene_match")
    assert match["evidence"]["matched_targets"] == [600701056]
    gate = next(edge for edge in edges if edge["relation"] == "interaction_gate")
    assert gate["evidence"]["gates"][0]["value"] == 1001073


def _node(key, kind, links=(), **inputs):
    return {
        "id": key,
        "type": kind,
        "param": [{"key": k, "value": v} for k, v in inputs.items()],
        "outNodes": [{"nodeId": n, "thisPortName": p, "nextPortName": f} for n, p, f in links],
    }


def _template():
    return {
        "params": {"voice": [999], "default": 123},
        "nodes": [
            _node(31, "GraphNodeStart", [(16, "", "")]),
            _node(16, "Split", [(55, "output1", ""), (13, "output2", "")]),
            _node(13, "ShowFairy", [(5, "onFairyEnd", "input1")], fairyIdList="&voice"),
            _node(55, "MoveTo", [(5, "onMoveEnd", "input2")]),
            _node(5, "WaitAll", [(75, "onAllFinish", "")], inputs=["input1", "input2"]),
            _node(75, "PerformChat", [(99, "", "")], performId="&end"),
            _node(99, "RequestHallGameEnd"),
        ],
    }


def _trace(template, overrides="end,8"):
    config = CityFile("instance.json", overrides, (100,))
    instance = {"params": {"voice": [124, 11], "end": 700}, "template": "prototype.json"}
    spec = specification(config, {"instance.json": instance, "prototype.json": template})
    return trace_city(spec, {"id": 20, "quests": [100]})


def test_city_graph_follows_callbacks_and_keeps_parallel_evidence():
    flow = _trace(_template())
    _check_flow(flow)
    assert [path_calls(flow, path) for path in flow["paths"]] == [
        ["perform:8"],
        ["ongoing:124", "ongoing:11", "perform:8"],
    ]
    step = {
        "completion": {"terms": []},
        "phase_events": [],
        "city_events": Transitions.build([flow], set()).city[100],
    }
    index = Evidence({100: step}, {flow["id"]: flow}, {}, {}, {}, {})
    (part,) = passages(index, 100, False)
    assert len(part.events) == 2
    assert [n["id"] for n in part.nodes] == [13, 75]
    assert "onFairyEnd → input1" in path_text(part.first)
    assert "WaitAll.onAllFinish" in path_text(part.first)
    assert "RequestHallGameEnd" in path_text(part.first)
    changed = deepcopy(flow)
    changed["city_graph"]["variables"]["end"] = [15]
    with pytest.raises(ValueError, match="旧主城"):
        _check_flow(changed)


def test_broken_wait_data_ports_and_template_defaults_cannot_create_media_calls():
    graph = _template()
    graph["nodes"][3]["outNodes"][0]["nextPortName"] = "value"
    flow = _trace(graph)
    assert [path_calls(flow, p) for p in flow["paths"]] == [["ongoing:124", "ongoing:11"]]
    graph = _template()
    graph["nodes"][5]["param"][0]["value"] = "&default"
    flow = _trace(graph)
    assert [path_calls(flow, p) for p in flow["paths"]] == [["ongoing:124", "ongoing:11"]]
    graph["nodes"][0]["outNodes"].append({"nodeId": 13, "nextPortName": "fairyIdList"})
    assert _trace(graph)["paths"] == []
    assert not _trace(_template(), "end,1|7;voice,88|41")["paths"]
    with pytest.raises(ScriptError):
        _trace(_template(), "end,3;end,2")
    graph["nodes"][0]["outNodes"][0]["nodeId"] = 999
    with pytest.raises(ScriptError):
        _trace(graph)


def _walk():
    return {
        "nodes": [
            _node(1, "GraphNodeStart", [(2, "", "")]),
            _node(
                2,
                "CheckPointRange",
                [(3, "onTrigger", "")],
                centerPos="spot",
                range=4,
                needLocalAvatar=True,
                needNpcTags=[9],
            ),
            _node(3, "Split", [(4, "output1", ""), (5, "output2", ""), (6, "output3", "")]),
            _node(4, "ShowFairy", [(7, "onFairyEnd", "c")], fairyIdList=[8]),
            _node(5, "MoveTo", [(7, "onMoveEnd", "a")], moveLocalAvatar=True, targetPos="finish"),
            _node(6, "MoveTo", [(7, "onMoveEnd", "b")], targetNpcTag=9, targetPos="stop"),
            _node(7, "WaitAll", [(8, "onAllFinish", "")], inputs=["a", "b", "c"]),
            _node(8, "ShowFairy", [(9, "onFairyEnd", "")], fairyIdList=[2]),
            _node(9, "ShowFairy", [(10, "onFairyEnd", "")], fairyIdList=[3]),
            _node(10, "RequestHallGameEnd"),
        ]
    }


def test_city_wait_keeps_both_moves_and_speech_as_sibling_requirements():
    cues = city_cues(_trace(_walk()))
    assert cues[4]["approaches"][0][0]["radius"] == 4
    assert [item.get("actor") for item in cues[8]["wait"]["inputs"]] == ["player", 9, None]
    assert "after" not in cues[8]
    assert cues[9]["after"]["calls"] == ["ongoing:2"]
    assert cues[9]["requests_end"] == {"node": 10, "port": "onFairyEnd"}


@pytest.mark.parametrize("mode", ["bad_finish", "if", "wired", "not_reached", "two_writers", "wait_bypass"])
def test_city_wait_does_not_treat_a_single_walk_through_the_join_as_a_proof(mode):
    doc = _walk()
    nodes = doc["nodes"]
    if mode == "bad_finish":
        nodes[4]["outNodes"][0]["thisPortName"] = "onMoveStart"
    elif mode == "if":
        nodes[2]["type"] = "If"
    elif mode == "wired":
        nodes[0]["outNodes"].append({"nodeId": 5, "nextPortName": "targetPos"})
    elif mode == "not_reached":
        nodes[2]["outNodes"].pop()
    elif mode == "two_writers":
        nodes.append(_node(11, "MoveTo", [(7, "onMoveEnd", "b")], targetNpcTag=9, targetPos="stop"))
    else:
        nodes[0]["outNodes"].append({"nodeId": 8})
    assert "wait" not in city_cues(_trace(doc))[8]


def test_shipped_json_comments_do_not_change_quoted_parameters():
    assert _document(b'{"a":"x//y,]", // note\n "list":[1, 2,],}') == {"a": "x//y,]", "list": [1, 2]}
    with pytest.raises(ValueError):
        _document(b'{"id": 1, "id": 2,}')
