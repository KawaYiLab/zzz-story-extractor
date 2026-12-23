"""The Chapter 03 review distinguishes script order, archive order and quest-state checks."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from scripts.branch_assets import comic_marks, reviewed, token_for
from scripts.branch_chapter3 import CHAPTER3_MEDIA, _independent_audio, _replay, _route
from scripts.branch_history import load_history
from scripts.branch_tower import _checkpoint_writes


def test_archives_and_registration_dates_do_not_imply_historical_script_execution():
    refs, data, snapshots, _ = load_history()
    assert len(CHAPTER3_MEDIA) == len(set(CHAPTER3_MEDIA)) == 16
    assert set(CHAPTER3_MEDIA) <= reviewed().keys()
    groups = data["state_checks"]["chapter3"]
    assert [v for g in groups for v in g["versions"]] == list(refs)
    assert [g["data"]["10020304"]["previous"] for g in groups] == [[4025210], [4025210], [4025210, 4025212]]
    assert all(not g["data"]["10020304"]["next"] and not g["data"]["10020305"]["previous"] for g in groups)
    for g in data["state_checks"]["replays"]:
        assert g["data"]["12210312"]["checks"] == [[1140140088, 10020327, 3]]
    for v, sample in snapshots.items():
        assert reviewed()[30300033] == reviewed()[30310033]
        assert sample["scenes"][30300033] == sample["scenes"][30310033] == {}
        assert (61000032 in sample["scenes"]) == (v not in ("1.1", "1.3"))
        assert (80000005 in sample["scenes"]) == (v in ("2.0", "2.4", "2.5"))
        assert sample["catalog"][10020332]["description"] == sample["catalog"][10020326]["target"]
        assert sample["catalog"][10020332]["target"] == sample["catalog"][10020327]["description"]


def test_independent_audio_needs_the_actual_objectives_and_window():
    row = dict(step=10020332, parent=40305, city_path=dict(previous=[], next=[]), city_scripts=[],
               text_overlap=dict(relation="text_overlap", steps=[10020326, 10020327], episode=12210312,
                                 condition=1140140088),
               window=dict(after=10020400, active=4030102, activation=1040140380, completion=1040140381))
    replay = dict(route_steps=[10020324, 10020325, 10020326, 10020327], episode=12210312,
                  condition=1140140088, replay_gate=10020327)
    result = _independent_audio(row, replay)
    assert result["replay_gate"] == 10020327 and not result["repeated_playback_verified"]
    for field in ("window", "text_overlap"):
        absent = deepcopy(row)
        del absent[field]
        with pytest.raises(ValueError):
            _independent_audio(absent, replay)
    for change in (dict(city_scripts=[{}]), dict(city_path=dict(previous=[10020400], next=[])),
                   dict(window=dict(row["window"], after=10020327)),
                   dict(text_overlap=dict(row["text_overlap"], steps=[10020327]))):
        with pytest.raises(ValueError):
            _independent_audio({**row, **change}, replay)


def test_route_window_refuses_gaps_and_extra_inbound_edges():
    keys = list(range(10020324, 10020328))
    tasks = [dict(step=k, parent=5, city_path=dict(previous=[k-1], next=[k+1])) for k in keys]
    route = dict(step=keys[0], steps=keys, tasks=tasks)
    assert _route({"Chapter03": [route]}, 10020327) is route
    tasks[2]["city_path"]["previous"].append(10020332)
    with pytest.raises(ValueError, match="汇合"):
        _route({"Chapter03": [route]}, 10020327)
    tasks.pop(2)
    with pytest.raises(ValueError, match="窗口"):
        _route({"Chapter03": [route]}, 10020327)


def test_chapter3_replay_checks_exact_gate_catalog_and_media_identity():
    _, data, _, _ = load_history()
    groups = data["state_checks"]["replays"]
    episode, key = 12210301, 10020304
    media, resources, scenes, entries = {}, {}, [], []
    for pos, (archive, n) in enumerate(groups[0]["data"][str(episode)]["entries"]):
        token = token_for(n)
        media[token] = dict(kind="Comic" if pos == 1 else "GalGame", lines=["line"])
        resources[token] = dict(matching_registration_and_text=["2.5"], comic=dict(name="test", markers=[[11, 0]]))
        entry = dict(archive_id=archive, media=token, name=str(n))
        entries.append(entry)
        fact = dict(episode=episode, replay_gate=key, position=pos, entry=entry)
        scenes.append(dict(media=token, facts=dict(replay=fact)))
    step = dict(parent=40252, city_path=dict(previous=[4025210, 4025212], next=[]), city_events=[],
                activation=dict(expression=""), completion=dict(expression=""))
    index = SimpleNamespace(media=media, steps={key: step}, episodes={episode: dict(name="test", entries=entries, tape_id=10)})
    route = dict(steps=[key], tasks=[dict(**step, step=key, city_scripts=[])], position=1, blocks=[dict(scenes=scenes)])

    def check():
        return _replay(index, route, key, groups, resources)

    result = check()
    assert result["entries"][1]["comic"]["marker_count"] == 1
    assert not result["route_transition"]["runtime_status_write_verified"]
    scenes.reverse()
    with pytest.raises(ValueError, match="回放顺序"):
        check()
    scenes.reverse()
    scenes[0]["media"] = "ongoing:10300010"
    with pytest.raises(ValueError, match="回放顺序"):
        check()
    scenes[0]["media"] = entries[0]["media"]
    groups[0]["data"][str(episode)]["checks"][0][1] = 4025210
    with pytest.raises(ValueError, match="门槛"):
        check()


def test_comic_timeline_needs_one_owner_unique_markers_and_monotonic_times():
    item = dict(binding="comic_marker", assets={"M": "abc", "F": "abc"}, lines=[1, 2])
    lines = [dict(line_id=i, source_key=str(i), comic_context=[dict(
        asset="abc", text_key=str(i), evidence="comic_config_owned_timeline_bubble_uuid",
        pointer_resolution="external_cab_name_and_path_id", marker_path_id=i, marker_time=float(i),
        timeline_bundle="abc", timeline_path_id=1, timeline="C03",
    )]) for i in item["lines"]]
    assert comic_marks(item, lines)["markers"] == [[1, 1.0], [2, 2.0]]
    for change in (dict(marker_time=1), dict(marker_time=float("nan")), dict(marker_path_id=1),
                   dict(timeline_path_id=2), dict(asset="another"), dict(text_key="other")):
        bad = deepcopy(lines)
        bad[1]["comic_context"][0].update(change)
        with pytest.raises(ValueError, match="漫画"):
            comic_marks(item, bad)


def test_checkpoint_activation_cannot_bypass_the_write():
    guard = SimpleNamespace(bypass=lambda node, port: {55})
    point = dict(previous_area=504030101, activation=dict(write=54, path=[54, 55], ports=["Out"]))
    with pytest.raises(ValueError, match="不经过区域变量写入"):
        _checkpoint_writes(SimpleNamespace(guards={504030101: guard}), [{}, point])
