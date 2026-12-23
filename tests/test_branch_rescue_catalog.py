"""Regression checks for the separate rescue route, recordings, scripts and missing lines."""

from copy import deepcopy

import pytest

from scripts.branch_history import digest, load_history
from scripts.branch_rescue import (
    ARCHIVE,
    ENTRIES,
    RESCUE_ROUTE,
    _route_edges,
    check_archive,
    level_checks,
    replay_checks,
)
from scripts.branch_rescue_catalog import (
    LUNCH_GAP,
    PROJECTION,
    _script_keys,
    attach_catalog,
    projection,
    reviewed_catalog,
)
from scripts.build_branch_history import render


def _manifest():
    sources = reviewed_catalog()["sources"]
    data = dict(revision=sources["revision"], tables={n: dict(sha256=h) for n, h in sources["tables"].items()})
    return dict(language="CHS", source_version="3.4.0", files={k: dict(sha256=v) for k, v in sources["files"].items()},
                playback=dict(diagnostics=dict(data=data, rescue_city=dict(track=True))))


def test_rescue_catalog_is_stable_and_keeps_tape_membership_separate():
    proof = reviewed_catalog()
    _, history, _, _ = load_history()
    assert digest(proof) == history["rescue_catalog_sha256"]
    assert render(proof) == PROJECTION.read_text(encoding="utf8")
    assert proof["tape"] == dict(id=5, episode=1100201, entries=ENTRIES, missing_registrations=[108032012, 108032014])
    assert [r["title"] for r in proof["registrations"].values()] == ["伴生灾害", "寻人启事"]
    assert proof["comparison"]["missing"] == ["Chat_ChapterTGS_25_11", LUNCH_GAP]
    assert not proof["comparison"]["trigger_verified"]
    assert projection(_manifest()) == proof
    proof["tape"]["entries"].reverse()
    with pytest.raises(ValueError, match="历史版本不符"):
        attach_catalog(None, {}, proof, {}, {}, history)


def test_rescue_sources_cannot_be_missing_or_changed():
    manifest = _manifest()
    assert projection(dict(source_version="other")) == {}
    for source in [manifest["files"], manifest["playback"]["diagnostics"]["data"]["tables"]]:
        for name in list(source):
            original = source.pop(name)
            with pytest.raises(ValueError, match="版本不同"):
                projection(manifest)
            source[name] = dict(sha256="0" * 64)
            with pytest.raises(ValueError, match="版本不同"):
                projection(manifest)
            source[name] = original
    manifest["playback"]["diagnostics"]["rescue_source_check"] = dict(reverified_block=335937019, xxh64="1")
    with pytest.raises(ValueError, match="资源块"):
        projection(manifest)


def test_every_replay_owner_and_position_is_checked_including_unrelated_tapes():
    perform = {k: [v] for k, v in ARCHIVE.items()}
    files = {1100201: [5, ENTRIES]}
    check_archive(files, perform, later=False)
    files[12222201] = [10018, ENTRIES]
    check_archive(files, perform, later=True)
    with pytest.raises(ValueError, match="另有位置"):
        check_archive({**files, 999: [10019, [108032012]]}, perform, later=True)
    with pytest.raises(ValueError, match="另有登记"):
        check_archive(files, {**perform, 999: [1019002]}, later=True)
    with pytest.raises(ValueError, match="另有位置"):
        check_archive({**files, 1100201: [5, ENTRIES[::-1]]}, perform, later=True)


def test_lunch_has_one_option_then_a_gap_and_the_search_has_two_distinct_routes():
    proof = reviewed_catalog()["contexts"]
    assert proof["3019027"]["missing"] == [LUNCH_GAP]
    assert not proof["3019028"]["missing"]
    for n, expected in ((3019027, [3]), (3019028, [5, 6])):
        item = proof[str(n)]
        assert not item["call_verified"] and not item["tape_entry_verified"]
        assert [len(_script_keys(n, path, script)) for path, script in item["scripts"].items()] == expected
        for path, script in item["scripts"].items():
            bad = deepcopy(script)
            bad["sections"][0][-1]["options"][0][1] = [0, 1]
            with pytest.raises(ValueError, match="跳转"):
                _script_keys(n, path, bad)


def test_join_is_not_the_old_replay_gate_and_missing_reverse_edges_cannot_be_filled():
    _, source, snapshots, _ = load_history()
    old, new = replay_checks(source)
    assert (old["step"], new["step"]) == (10020266, 1203670116)
    assert (len(old["versions"]), len(new["versions"])) == (12, 7)
    assert RESCUE_ROUTE[-1] == 10020280
    for v, sample in snapshots.items():
        rows = deepcopy(sample["tasks"])
        _route_edges(rows, v == "2.5")
        rows[10020262][0] = []
        with pytest.raises(ValueError, match="前后关系"):
            _route_edges(rows, v == "2.5")
    source["state_checks"]["replays"][0]["data"]["1100201"]["checks"][0][1] = 10020280
    with pytest.raises(ValueError, match="解锁条件"):
        replay_checks(source)


def test_second_search_requires_both_the_callback_and_the_macro():
    token = "perform:3019019"
    row = dict(media=token, area=0, node=81, predecessors=[], macro_interaction=True, interaction=True,
               interaction_gates=[dict(node=23, kind="LDAddInteract", port="OnInteract")])
    battle = dict(mission=10019811, event=106030808, condition=30100172, state=3, calls=[row],
                  current_call_verified=True, historical_call_verified=False, trigger_verified=False)
    ref = dict(media=token, area=0, node=81, mission=10019811, category="level_call", current_call_verified=True)
    playback = dict(battles=[battle], references=[ref])
    assert level_checks(10020264, playback) == [token]
    for target, key, value in (
        (row, "macro_interaction", False), (row, "interaction_gates", []), (ref, "area", 1),
        (battle, "state", 2), (ref, "current_call_verified", False), (battle, "trigger_verified", True),
    ):
        original, target[key] = target[key], value
        with pytest.raises(ValueError, match="搜救关卡"):
            level_checks(10020264, playback)
        target[key] = original
