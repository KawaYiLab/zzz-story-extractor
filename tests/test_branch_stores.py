"""Historical portal conditions, shop registrations, and mandatory branch endings."""

from copy import deepcopy

import pytest

from scripts.branch_city_checks import _samples
from scripts.branch_history import load_history
from scripts.branch_older import required_stages
from scripts.branch_store_checks import (
    _check_details,
    _check_portals,
    _check_steps,
    _check_windows,
    _garage_journey,
    _garage_path,
    _ramen,
)
from scripts.branch_store_history import _readers


def test_repeated_lines_must_cover_each_exit_exactly_once():
    proof = {"sections": [
        [{"say": ["intro"]}, {"options": [["ask", [1, 0]], ["leave", [2, 0]]]}],
        [{"say": ["hello"]}, {"say": ["one"]}, {"jump": [3, 0]}],
        [{"say": ["two"]}, {"jump": [3, 0]}],
        [{"say": []}],
    ]}
    stages = [[(0, 0)], [(1, 1), (2, 0)], [(3, 0)]]
    required_stages(proof, "F", stages)
    required_stages(proof, "M", stages)
    for changes in ([(1, 1)], [(1, 0), (1, 1), (2, 0)], [(1, 1), (2, 0), (1, 1)],
                    [(1, 1), (2, 0), (0, 0)], [(1, 1), (2, 0), (4, 0)]):
        with pytest.raises(ValueError):
            required_stages(proof, "F", [stages[0], changes, stages[2]])
    proof["sections"][0][-1]["options"].append(["skip", [3, 0]])
    with pytest.raises(ValueError, match="绕开"):
        required_stages(proof, "F", stages)


def test_same_parameter_does_not_make_an_unused_condition_a_second_task():
    rules = {1: [3117, "ID:25", 1, 2], 2: [3117, "ID:25", 1, 2], 3: [3012, "ID:25", 1, 2]}
    readers = _readers({99: [None] * 6 + ["", "1|3"]}, rules)
    assert readers[1]["uses"] == [[99, "completion", "1|3"]]
    assert readers[2]["uses"] == [] and 3 not in readers


@pytest.fixture(scope="module")
def checks():
    _, data, _, _ = load_history()
    return {k: _samples(data["state_checks"][k])
            for k in ("store_history", "store_details", "defaults", "guide_history")}


def test_all_samples_retain_distinct_store_and_quest_checks(checks):
    assert len(checks["store_history"]) == 19
    assert len(checks["store_details"]) == 7
    for v, data in checks["store_history"].items():
        version = tuple(map(int, v.split(".")))
        _check_steps(data, version < (2, 5))
        _check_portals(data, version, checks["defaults"][v])
        _check_windows(data["windows"], checks["guide_history"][v], version)
    for v, data in checks["store_details"].items():
        assert _check_details(v, data) == (32 if v in ("2.4", "2.5") else 27)
        events = _ramen(v, data)
        assert events["actions"] == (17 if v in ("2.4", "2.5") else 15)
        assert events["voices"] == events["actions"] - 1
        assert events["meal_pose"] == (0 if v == "1.1" else 200301)
    assert checks["store_history"]["2.5"]["windows"]["guide_pages"]["149"] is None
    assert checks["store_history"]["2.6"]["windows"]["guide_pages"] == {"28": None}
    assert checks["store_history"]["1.1"]["windows"]["rows"]["999124201"]["path"].startswith("HD/")
    assert checks["store_details"]["1.1"]["pages"]["999124201"]["movies"] == []


def test_noodle_shop_completion_is_not_an_achievement_or_a_sound_effect(checks):
    for v, data in checks["store_history"].items():
        assert data["portals"]["3"]["store"] == (0 if v == "1.1" else 1011)
        assert data["readers"]["30120010"]["rule"] == data["readers"]["1203012002"]["rule"]
        assert not data["readers"]["1203012002"]["uses"]
        assert data["achievements"]["1001020"][2] == "1203012002"
    crossed = deepcopy(checks["store_history"]["2.5"])
    crossed["achievements"]["1001020"][2] = "30120010"
    with pytest.raises(ValueError, match="杂货店成就"):
        _check_steps(crossed, False)
    for field in ("poses", "actions", "interactions"):
        details = deepcopy(checks["store_details"]["2.5"])
        rows = details["ramen"][field]
        if field == "poses":
            rows["200301"][3] = "Trigger_InStore"
        elif field == "actions":
            rows["101142"][1] = 200304
        else:
            rows["1002"][3:] = rows["1003"][3:]
        with pytest.raises(ValueError):
            _ramen("2.5", details)


def test_garage_replacement_is_separate_and_the_two_old_conditions_are_not_interchangeable(checks):
    rows = checks["store_history"]
    for v, first in (("1.1", 10021160), ("1.4", 10021210), ("2.4", 10021210), ("2.5", 10021182)):
        result = _garage_path(rows[v]["tasks"], tuple(map(int, v.split("."))))
        assert result["steps"][0] == first and result["steps"][-3:] == [10020073, 10020102, 10020123]
    old = deepcopy(rows["2.4"]["tasks"])
    old["10020102"]["completion"] = "1091170042"
    with pytest.raises(ValueError, match="完成条件"):
        _garage_path(old, (2, 4))
    new = deepcopy(rows["2.5"]["tasks"])
    new["10020045"]["next"] = [10020073]
    with pytest.raises(ValueError, match="新旧入口"):
        _garage_path(new, (2, 5))


def test_garage_map_reversal_preserves_other_progress_and_rejects_added_incoming_edges():
    samples = _samples(load_history()[1]["state_checks"]["journey"])
    old = _garage_journey(samples["2.4"], True)
    current = _garage_journey(samples["2.5"], False)
    assert old["nodes"] == current["nodes"][::-1] == [1010311, 1010312]
    assert old["completion"][0] == "1040140563&1040140192"
    assert current["completion"][1] == "30070020&1040140212"
    samples["2.4"]["1010311"]["completion"] = "1040140192"
    with pytest.raises(ValueError, match="完整条件"):
        _garage_journey(samples["2.4"], True)
    samples["2.5"]["1010311"]["previous"].append(999)
    with pytest.raises(ValueError, match="旅程顺序"):
        _garage_journey(samples["2.5"], False)


@pytest.mark.parametrize("change", ["doubled", "gate", "stale", "other", "sound", "video", "fork", "voice"])
def test_projection_rejects_crossed_entrances_and_misattributed_media(checks, change):
    data = deepcopy(checks["store_history"]["2.5"])
    details = deepcopy(checks["store_details"]["2.5"])
    if change == "doubled":
        data["portals"]["1014"]["expression"] = "1040141005&1040140215"
    elif change == "gate":
        data["windows"]["gates"]["30120042"][1] = "ID:42"
    elif change == "stale":
        data["windows"]["guide_pages"]["149"] = "VideoshopPage"
    elif change == "other":
        data["windows"]["rows"]["30300001"]["fields"] = ["30120042", "30120042"]
    elif change == "sound":
        details["interactions"]["1035"][1] = 100302
    elif change == "video":
        details["pages"]["999140501"]["movies"] = [2]
    elif change == "fork":
        data["tasks"]["10021139"]["next"].append(225050105)
    else:
        details["voices"]["1032"][-1] = "NPC_Maincity_Asha_01"
    with pytest.raises(ValueError):
        _check_steps(data, False)
        _check_portals(data, (2, 5), checks["defaults"]["2.5"])
        _check_windows(data["windows"], checks["guide_history"]["2.5"], (2, 5))
        _check_details("2.5", details)
