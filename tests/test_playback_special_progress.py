"""A tape's gates and the order of its own objective chain are separate facts."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from zzz_story.playback.audit import ReplayCall, replay_calls
from zzz_story.playback.preview import View
from zzz_story.playback.special_progress import (
    call_note,
    parent_gates,
    parent_page,
    progress,
    reference,
)
from zzz_story.playback.specials import _by_replay, _replay_links


def _book():
    tape = dict(id=7, name_key="special_ova", resource_groups=[9])
    episodes = {}
    steps = {}
    track = list(range(10, 15))
    for i, k in enumerate(track):
        steps[k] = dict(
            id=k,
            parent=100,
            chain=10,
            offset=i,
            subquests=[],
            open_start=i == 0,
            open_end=i == len(track) - 1,
            resource_groups=[9],
            city_path={"previous": track[max(0, i - 1) : i], "next": track[i + 1 : i + 2]},
        )
    for eid, goal in [(91, 11), (92, 11), (93, 13)]:
        episodes[eid] = dict(tape=tape, tape_id=7, name=str(eid))
        steps[eid] = dict(
            parent=None, completion=dict(logic="single", terms=[dict(kind=3014, state=3, quest=goal)])
        )
    return SimpleNamespace(episodes=episodes, steps=steps)


def _parent_view():
    index = _book()
    quests = {100: dict(id=100, kind=4, name_key="QuestName_100", name="来客", target="")}
    for k in range(10, 15):
        step = index.steps[k]
        step["parent_name"] = "来客"
        path = step["city_path"]
        path["label_key"] = f"QuestTarget_{k}"
        quests[k] = dict(id=k, kind=5, target="与{F#哲}{M#铃}谈谈", target_key=path["label_key"],
                         previous=path["previous"], next=path["next"])
    for eid, ep in index.episodes.items():
        ep.update(id=eid, name_key=f"QuestName_{eid}", entries=[])
        quests[eid] = dict(id=eid, kind=1, name_key=ep["name_key"])
        if eid == 93:
            continue
        rule = dict(logic="single", expression="70",
                    terms=[dict(id=70, kind=3014, state=3, quest=100, arguments="ID:100|State:3")])
        index.steps[eid].update(activation=rule, completion=deepcopy(rule))
    return View(index, quests, "F", False, True, None)


def test_whole_quest_is_a_replay_gate_and_never_an_individual_step_call():
    view = _parent_view()
    link = view.parent_link(100)
    assert link.episodes == (91, 92) and link.steps == (10, 11, 12, 13, 14)
    note = "\n".join(view.recordings_for(12))
    assert "《91》、《92》" in note and "《93》" not in note
    assert "2. 与哲谈谈 → **3. 与哲谈谈** → 4. 与哲谈谈" in note
    assert "与铃" not in note and "解锁条件不能确定" in note
    page = "\n".join(parent_page(view, link))
    assert page.count("与哲谈谈") == 5 and "### 91" in page and "### 92" in page
    view.side, view.detail = "M", True
    assert "与铃谈谈 `12`" in "\n".join(view.recordings_for(12))
    view.context, view.detail = False, False
    assert not view.recordings_for(12)


@pytest.mark.parametrize("damage", [
    "split", "gap", "other_owner", "pack", "different_key", "fork", "mixed_tape", "boundary", "different_objective",
])
def test_parent_gate_refuses_incomplete_or_inconsistent_chains(damage):
    view = _parent_view()
    steps = view.index.steps
    if damage == "split":
        steps[16] = dict(steps[10], chain=16)
    elif damage == "gap":
        steps[11]["offset"] = 4
    elif damage == "other_owner":
        steps[93]["subquests"] = [dict(id=13)]
    elif damage == "pack":
        steps[12]["resource_groups"] = [8]
    elif damage == "different_key":
        view.index.episodes[91]["name_key"] = "QuestName_200"
    elif damage == "fork":
        view.quests[11]["next"] = [12, 13]
    elif damage == "boundary":
        steps[12]["open_end"] = True
    elif damage == "different_objective":
        steps[12]["city_path"]["label_key"] = view.quests[12]["target_key"] = "QuestTarget_13"
    else:
        view.index.episodes[92]["tape_id"] = 8
    assert not parent_gates(view.index, view.quests)


def test_missing_activation_or_mixed_conditions_do_not_extend_another_episode():
    view = _parent_view()
    view.index.steps[91]["activation"]["terms"][0]["state"] = 1
    assert parent_gates(view.index, view.quests)[100].episodes == (92,)
    rule = view.index.steps[92]["completion"]
    rule["expression"] += "&71"
    view.index.steps[92]["activation"] = rule
    assert not parent_gates(view.index, view.quests)


def _call_view():
    view = _parent_view()
    i = view.index
    i.episodes[91]["entries"] = [dict(media="perform:40")]
    nodes = [dict(id=1, kind="StartGal", inputs=dict(PerformList=[40]), calls=["perform:40"]),
             dict(id=2, kind="SwitchToSuite", inputs=dict(SuiteIndex=3), to_suite=3)]
    paths = [dict(nodes=[1, 2], edges=[[1, "OnStartFadeOut", 2, "In"]], route=r) for r in ("F", "M")]
    i.flows = {"f": dict(group=7, nodes=nodes, paths=paths)}
    term = dict(id=51, kind=3537, group=7, suite=3, arguments="GroupID:7|SuiteDisk:3",
                incoming=[dict(flow="f", path=p) for p in (0, 1)])
    i.steps[12]["completion"] = dict(logic="single", terms=[term], expression="51")
    return view


def test_replay_caller_requires_the_same_call_and_callback_on_all_incoming_paths():
    view = _call_view()
    assert replay_calls(view.index) == {"perform:40": ReplayCall(12, 51, "OnStartFadeOut", 2)}
    assert "第 3 步" in call_note(view, "perform:40")
    view.detail = True
    note = call_note(view, "perform:40", neighbors=True)
    assert "**3. 与哲谈谈 `12`**" in note and "OnStartFadeOut" in note and "2 条路径" in note
    view.index.steps[12]["completion"]["terms"][0].update(
        kind=3416, arguments="GroupID:7|Var:1", variable=1)
    view.index.flows["f"]["nodes"][1] = dict(id=2, kind="WriteGroupStateNode", to_variable=1,
                                             inputs=dict(Key="Quest_DefaultVar", Value=1))
    assert replay_calls(view.index)["perform:40"].condition == 51


@pytest.mark.parametrize("damage", ["route", "repeat", "other_step", "callback", "opaque", "target", "input", "archive"])
def test_reused_or_partial_paths_are_not_unique_replay_callers(damage):
    i = _call_view().index
    flow = i.flows["f"]
    rule = i.steps[12]["completion"]
    if damage == "route":
        rule["terms"][0]["incoming"].pop()
    elif damage == "repeat":
        flow["nodes"][0].update(inputs=dict(PerformId=40, PerformList=[40, 40]), calls=["perform:40"] * 2)
    elif damage == "other_step":
        i.steps[13]["completion"] = dict(rule, logic="any")
    elif damage == "callback":
        flow["paths"][1]["edges"][0][1] = "OnFinish"
    elif damage == "opaque":
        flow["paths"][0]["opaque"] = [1]
    elif damage == "target":
        flow["nodes"][1]["to_suite"] = 2
    elif damage == "input":
        flow["nodes"][0]["inputs"]["PerformList"] = [42]
    else:
        i.episodes[93]["entries"] = i.episodes[91]["entries"]
    assert not replay_calls(i)


def test_navigation_uses_earliest_tied_goal_and_keeps_both_replay_references():
    idx = _book()
    plan = SimpleNamespace(episodes=[91, 92, 93], keys=lambda _: [14, 10, 11, 12, 13])
    points = progress(idx, 7)
    assert _by_replay(plan, idx, points) == [10, 11, 12, 13, 14]
    book = SimpleNamespace(plan=plan)
    view = SimpleNamespace(index=idx, title=lambda _: "完成要求 · 找到钥匙 · 拿到录像带")
    catalog = [
        {"sources": [{"step": k, "progress": points[k], "actions": [{"display_name": "储物柜"}]}]}
        for k in (11, 12)
    ]
    links = _replay_links(view, book, catalog)
    assert links[91] == links[92] and links[91]["目标之后"] == links[93]["目标之前"]
    assert links[91]["同一目标"] == ["[储物柜（找到钥匙）](#step-11)"]


def test_use_only_nearest_goals_without_breaking_ties():
    idx = _book()
    notes = progress(idx, 7)
    assert notes == {
        10: {"before": [91, 92]},
        11: {"at": [91, 92]},
        12: {"after": [91, 92], "before": [93]},
        13: {"at": [93]},
        14: {"after": [93]},
    }
    assert reference(idx, notes[10]) == "本步在《91》、《92》的解锁目标之前"
    assert reference(idx, notes[11], links=True).count("](#episode-") == 2
    assert "之间" in reference(idx, notes[12], detail=True)
    assert "之后" in reference(idx, notes[14])
    assert not progress(idx, 8)
    idx.steps[92]["completion"]["terms"][0]["state"] = 1
    idx.steps[93]["completion"]["terms"][0]["kind"] = 3000
    assert progress(idx, 7)[12] == {"after": [91]}
    idx.steps[91]["completion"]["logic"] = "multi"
    assert not progress(idx, 7)


@pytest.mark.parametrize(
    "change", ["branch", "gap", "scope", "cycle", "unfinished", "start", "children", "wrong_parent", "wrong_order"]
)
def test_incomplete_chains_or_backwards_replay_do_not_supply_a_timeline(change):
    idx = _book()
    if change == "branch":
        idx.steps[11]["city_path"]["next"].append(13)
    if change == "gap":
        idx.steps[12]["offset"] = 3
    if change == "scope":
        idx.steps[14]["resource_groups"] = [7]
    if change == "cycle":
        idx.steps[10]["city_path"]["previous"] = [14]
    if change == "unfinished":
        idx.steps[14]["open_end"] = False
    if change == "start":
        idx.steps[10]["open_start"] = False
    if change == "children":
        idx.steps[10]["subquests"] = [12]
    if change == "wrong_parent":
        idx.steps[13]["parent"] = 101
    if change == "wrong_order":
        idx.steps[93]["completion"]["terms"][0]["quest"] = 10
    assert not progress(idx, 7)


@pytest.mark.parametrize(("scope", "target"), [("parent", 100), ("step", 14)])
def test_continue_checks_are_independent_of_start_and_replay(scope, target):
    idx = _book()
    point = dict(scope=scope, target=target, next=17)
    idx.steps[16] = dict(
        parent=200,
        resource_groups=[9],
        chain=16,
        offset=0,
        open_start=True,
        open_end=True,
        city_path=dict(previous=[], next=[]),
        subquests=[],
        city_resume=dict(segments=[[10, 11, 12, 13, 14]], **point),
    )
    notes = progress(idx, 7)
    assert notes[12]["resume"] == dict(step=16, **point)
    assert notes[10]["before"] == [91, 92]
    assert "after" not in notes[10]
    idx.steps[18] = {**idx.steps[16], "chain": 18}
    assert "resume" not in progress(idx, 7)[12]
    idx.steps[16]["resource_groups"] = [8]
    assert progress(idx, 7)[12]["resume"]["step"] == 18
