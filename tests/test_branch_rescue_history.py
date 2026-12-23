"""Rescue evidence must survive a missing field without inventing a task or message trigger."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from scripts.branch_history import load_history
from scripts.branch_rescue import replay_checks
from scripts.branch_rescue_catalog import reviewed_catalog
from scripts.branch_rescue_checks import _coverage, _family
from scripts.branch_rescue_history import (
    DETACHED,
    PARENT,
    ROUTE,
    UNLINKED,
    _state,
    achievement,
    compare_current,
)
from scripts.branch_rescue_messages import _TERMINAL, compare_scripts


def _sources():
    refs, data, snapshots, _ = load_history()
    source = dict(snapshots=refs, counts=snapshots, state_checks=data["state_checks"],
                  rescue_route=dict(replays=replay_checks(data)))
    return source, reviewed_catalog()["client"]


def test_known_absent_columns_remain_distinguishable_from_empty_conditions():
    source, client = _sources()
    samples = _coverage(source, client)
    assert samples["text"] == ["1.1", "1.3", "1.4", "1.7", "2.0", "2.4", "2.5"]
    assert samples["old_description"] == samples["text"][:-1]
    assert samples["alternate"] == ["2.5", "2.6", "2.7", "2.8", "3.0", "3.1", "3.2"]
    assert len(samples["defaults_checked"]) == len(samples["graph_checked"]) == 13
    assert set(samples["defaults_checked"]) & set(samples["alternate"]) == {"2.5"}
    assert client["letters"]["registrations"]["20907"]["gate"] == ""
    assert client["letters"]["registrations"]["10903"]["gate"] == "1040140041"
    copy = deepcopy(client["letters"])
    for item in copy["registrations"].values():
        item["gate"] = None
    compare_current(client["city"], copy, None, client)
    copy["registrations"]["10903"]["gate"] = ""
    with pytest.raises(ValueError, match="私信"):
        compare_current(client["city"], copy, None, client)
    source["state_checks"]["rescue_history"][-1]["data"]["menu"]["gate"] = samples["menu"]["gate"]
    with pytest.raises(ValueError, match="缺失"):
        _coverage(source, client)


def test_achievement_targets_cannot_be_substituted_for_the_menu_or_tape():
    source, _ = _sources()
    info = _family(SimpleNamespace(diagnostics={}), source)
    assert not info["current_checked"] and [r["logic"] for r in info["variants"]] == ["single", "any"]
    rules = {1140140039: [3014, "ID:10020266|State:3", 1, 2], 1640006702: [3014, "ID:1203670116|State:3", 1, 2]}
    keys = ["AchievementName_1005003", "AchievementDes_1005003"]
    assert achievement([*keys, "1140140039|1640006702"], rules, later=True)["logic"] == "any"
    with pytest.raises(ValueError, match="家人"):
        achievement([*keys, "1140140039&1640006702"], rules, later=True)
    rules[1140140039][1] = "ID:10020280|State:3"
    with pytest.raises(ValueError, match="家人"):
        achievement([*keys, "1140140039|1640006702"], rules, later=True)


def _quests():
    _, data, snapshots, _ = load_history()
    _, client = _sources()
    city = client["city"]
    quests = {}
    for name in ("original", "alternate"):
        for key, row in city[name]["tasks"].items():
            quests[int(key)] = ["", 5, "", "", [], [], row["activation"], row["completion"]]
    for k in (PARENT, 10030250):
        quests[k] = ["", 4, "", "", [], [], "", ""]
    for k, entry in snapshots["2.5"]["tasks"].items():
        if k in quests or k in (10021174, 10021185):
            quests.setdefault(k, ["", 5, "", "", [], [], "", ""])[4:6] = deepcopy(entry[:2])
    for i, k in enumerate(ROUTE):
        quests[k][4:6] = [list(ROUTE[max(0, i - 1):i]), list(ROUTE[i + 1:i + 2])]
    rules = {int(k): v for k, v in data["conditions"].items()}
    rules.update({1040890013: [3089, "", 4, 2], 1020149909: [3014, "ID:10019810|State:2", 1, 2],
                  1020149910: [3014, "ID:10019811|State:2", 1, 2]})
    return quests, rules


def test_no_sequencing_by_quest_number_or_mission_reuse():
    quests, rules = _quests()
    _state(quests, rules, later=True)
    for key in (*DETACHED, UNLINKED, 1203670109):
        bad = deepcopy(quests)
        bad[key][4] = [key - 1]
        with pytest.raises(ValueError):
            _state(bad, rules, later=True)
    rules[1020149909][1] = "ID:10019810|State:3"
    with pytest.raises(ValueError, match="秘闻委托"):
        _state(quests, rules, later=True)


def _threads():
    result = {}
    for groups, length, choices in (((10904, 10901, 20905, 20908), 22, 3), ((10902, 20906), 12, 2),
                                    ((10903, 20907), 11, 1)):
        for n in groups:
            rows = []
            for i in range(1, length + 1):
                sender = 10023 if n in (10902, 20906) else 999
                if i == length:
                    sender = 10040 if n < 20000 else 10157
                if i <= choices:
                    row = [0, 0, i, 1, 0, i + 1, i + 1, "", "yes", "long", "no", ""]
                else:
                    row = [sender, sender, choices + 1, 0, 0, 0, 0, f"key{i}", "", "", "", ""]
                rows.append([n * 100 + i, *row])
            result[n] = rows
    result[10901].append(list(_TERMINAL))
    return result


def test_reused_threads_compare_both_senders_all_reply_keys_joins_and_the_silent_terminal():
    groups = _threads()
    assert compare_scripts(groups, later=True)["10901"]["visible"] == 25
    assert compare_scripts({n: r for n, r in groups.items() if n < 20000}, later=False)["10903"]["joins"] == [2]
    for n, i, col, value in ((10901, -1, 8, "speech"), (20905, 0, 10, "different"), (20906, 0, 6, 1),
                             (20907, -1, 2, 10040), (20908, -1, 0, 2090821)):
        changed = deepcopy(groups)
        changed[n][i][col] = value
        with pytest.raises(ValueError):
            compare_scripts(changed, later=True)
    with pytest.raises(ValueError):
        compare_scripts(groups, later=False)
