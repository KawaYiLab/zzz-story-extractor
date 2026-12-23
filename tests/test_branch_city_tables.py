"""Check history coverage, omitted fields and the two independent Serena paths."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from scripts.branch_assets import ONGOING
from scripts.branch_city_samples import _registration_samples, _samples
from scripts.branch_city_tables import (
    SEARCH,
    catalog,
    check_search,
    registration_changes,
    tip_rows,
)
from scripts.branch_history import digest, load_history
from zzz_story.playback.rescue_city import missing_rescue_scenes


def _fixture():
    proof = catalog()
    city = SimpleNamespace(
        tasks={k: [3, f"QuestTarget_{k}", 106, 40702, [], []] for k in SEARCH},
        graphs={g: ["", "", [k], [106], f"Chapter070_{k}"] for k, (g, _) in SEARCH.items()},
        modes={g: [2, [g], [106]] for g, _ in SEARCH.values()},
        sections={},
        tips={(int(n), p): row for n, values in proof["tips"].items() for p, *row in values},
    )
    quests = {k: [None] * 4 + [[], [], "", str(rule)] for k, (_, rule) in SEARCH.items()}
    quests[4070205][4:6] = [[4070204], [4070207]]
    rules = {n: [3311, f"hall_game_id:{g}", 1, 2] for g, n in SEARCH.values()}
    return city, quests, rules, {4070206, 4025208}


def test_all_city_tables_count_only_present_tasks_and_available_columns():
    refs, data, snapshots, _ = load_history()
    proof = catalog()
    assert digest(proof) == data["city_catalog_sha256"]
    src = dict(snapshots=refs, state_checks=data["state_checks"], counts=snapshots,
               quest_equivalence=data["quest_equivalence"])
    summary, present = _samples(src, snapshots, proof)
    assert (summary["task_rows"], summary["targeted_rows"]) == (2954, 2053)
    assert (summary["steps"], summary["targeted"], summary["objects"], summary["poses"]) == (167, 112, 79, 29)
    assert summary["graphs"] == present[4070206] == list(refs)[6:]
    assert summary["defaults"] == list(refs)[:13]
    assert len(present[4025212]) == 7 and len(present[4025208]) == 19
    assert all({"MainCityGameplayMode", "OngoingTipsConfig"}.issubset(refs[v]["sha256"])
               for v in summary["graphs"])
    assert proof["tasks"]["10020252"][-1] == [2162]
    assert proof["sections"]["10020252"][1] == [220104, 1001]
    src["state_checks"]["city_samples"][-1]["data"]["mentions"] = {}
    with pytest.raises(ValueError, match="覆盖不符"):
        _samples(src, snapshots, proof)


def test_no_missing_ongoing_claim_or_new_path_from_same_registration_number():
    scripts = {1: [digest([3, "a", "b"])], 2: ["unknown"], **{n: ["missing"] for n in ONGOING}}
    assert registration_changes(scripts, {1: [3, "a", "a"]}, {}) == dict(
        absent=[2], changed={"1": [3, "a", "a"]}, unavailable=sorted(ONGOING), same=0,
    )
    _, data, _, _ = load_history()
    groups = data["state_checks"]["scene_registrations"]
    assert [g["data"]["same"] for g in groups] == [157, 165, 168, 184]
    assert [len(g["data"]["absent"]) for g in groups] == [22, 15, 14, 0]
    assert set(groups[0]["data"]["changed"]) == {"3010045", "30100141", "30200048"}


def test_older_export_can_lack_optional_scenes_but_not_claim_or_replace_them():
    group = dict(versions=["2.5"], data=dict(absent=[], changed={}, unavailable=[], same=2))
    source = dict(snapshots={"2.5": {"sha256": {"OngoingTipsConfig": "hash"}}},
                  state_checks=dict(scene_registrations=[group]), counts={})
    index = SimpleNamespace(diagnostics={"rescue_city": {"media": []}}, media={})
    row = dict(media="perform:1", matching_registration_and_text=["2.5"],
               different_text={}, different_registration={})
    scripts = dict.fromkeys([1, 3019002])
    omitted = missing_rescue_scenes(index)
    _registration_samples(source, {"perform:1": row}, scripts, omitted)
    assert row["matching_registration"] == ["2.5"]
    with pytest.raises(ValueError, match="清单与当前语料不符"):
        _registration_samples(source, {"perform:2": row}, scripts, omitted)
    index.diagnostics["rescue_city"]["media"].append("perform:3019002")
    with pytest.raises(ValueError, match="清单与演出索引不符"):
        missing_rescue_scenes(index)


def test_serena_comparison_accepts_omitted_mode_area_only_on_reduced_layout():
    city, quests, rules, outside = _fixture()
    result = check_search(city, quests, rules, outside)
    assert sum(len(x) for x in result.values()) == 29
    reduced = deepcopy(city)
    reduced.sections = None
    with pytest.raises(ValueError, match="玩法"):
        check_search(reduced, quests, rules, outside)
    for row in reduced.modes.values():
        row.pop()
    assert result == check_search(reduced, quests, rules, outside)
    del city.tips[110701047, 3]
    with pytest.raises(ValueError, match="对白位置"):
        tip_rows(city.tips)


@pytest.mark.parametrize("change", ["mode", "graph", "script", "link", "gate"])
def test_serena_comparison_rejects_unrelated_owner_or_synthetic_join(change):
    city, quests, rules, outside = _fixture()
    if change == "mode":
        city.modes[9] = [2, [407024], [106]]
    elif change == "graph":
        city.graphs[9] = ["", "", [4025208], [106], "Chapter025_X"]
    elif change == "script":
        city.graphs[9] = ["", "", [890000], [106], "Chapter070_4070205"]
    elif change == "link":
        quests[4070206][4] = [4070205]
    else:
        rules[1303110016][1] = "hall_game_id:407022"
    with pytest.raises(ValueError, match="运行图|完成条件"):
        check_search(city, quests, rules, outside)
