from copy import deepcopy
from types import SimpleNamespace

import pytest

from zzz_story.playback.city_branches import extend_branches
from zzz_story.playback.city_resume import _group, _segments, check_resume
from zzz_story.playback.plan import Chapter
from zzz_story.playback.season_progress import progress
from zzz_story.playback.specials import specials


def _gate(*ids):
    return {
        "logic": "single" if len(ids) == 1 else "all" if ids else "unknown",
        "terms": [{"kind": 3014, "state": 3, "quest": n, "id": n + 90} for n in ids],
    }


def _chain(parent, ids, pack=7):
    return {
        k: {
            "id": k,
            "parent": parent,
            "parent_name": f"任务 {parent}",
            "resource_groups": [pack] if pack else [],
            "chain": ids[0],
            "offset": n,
            "open_start": n == 0,
            "open_end": n == len(ids) - 1,
            "city_path": {"previous": ids[max(0, n - 1) : n], "next": ids[n + 1 : n + 2], "label_key": f"key{k}"},
            "activation": _gate(),
            "completion": _gate(),
            "subquests": [],
        }
        for n, k in enumerate(ids)
    }


def _index(steps):
    return SimpleNamespace(
        steps=steps,
        legacy={"x": True},
        episodes={},
        diagnostics={"data": {"tables": {"QuestGUIDInteract": {}}}},
        incoming=lambda _: (),
    )


def _branch_index():
    data = {**_chain(70, [4, 3, 2]), **_chain(71, [8, 9], None), **_chain(72, [10, 11]), **_chain(74, [20])}
    data[3]["legacy"] = [{"mission": 1}]
    data[3]["completion"] = _gate(9)
    return _index(data)


def test_objective_ends_a_nested_track_without_splicing_its_actions():
    index = _branch_index()
    ss = index.steps
    proof = _segments(ss, 3, *_group(ss))
    assert proof["scope"] == "step" and proof["segments"] == [[8, 9]]
    assert (proof["previous"], proof["next"]) == (4, 2)
    ss[3]["city_resume"] = {
        **proof,
        "label": "继续主线剧情",
        "text_key": "QuestGuidMainQuest_MainStoryOVA",
        "guide": 43,
    }
    index.diagnostics["city_resume"] = {"steps": 1}
    check_resume(index)
    plan = Chapter([[4, 3, 2]], [], [])
    extend_branches(index, plan, _group(ss)[0], set())
    assert plan.tracks == [[4, 3, 2]] and plan.resumed == [[8, 9]]
    assert plan.keys(index) == [4, 3, 2, 8, 9]
    ss[3]["city_resume"]["target"] = 8
    with pytest.raises(ValueError, match="继续剧情"):
        check_resume(index)


@pytest.mark.parametrize(
    "issue",
    ["wrong_parent", "foreign_pack", "earlier_step", "missing_reverse", "two_terms", "self", "attached", "gap"],
)
def test_resume_rejects_unverified_or_ambiguous_endpoints(issue):
    index = _branch_index()
    s = index.steps
    if issue == "wrong_parent":
        s[8]["parent"] = 72
    elif issue == "foreign_pack":
        s[9]["resource_groups"] = [71]
    elif issue == "earlier_step":
        s[3]["completion"] = _gate(8)
    elif issue == "missing_reverse":
        s[9]["city_path"]["previous"] = []
    elif issue == "two_terms":
        s[3]["completion"] = _gate(9, 10)
    elif issue == "self":
        s[3]["completion"] = _gate(2)
    elif issue == "attached":
        s[8]["open_start"] = False
    else:
        s[8]["offset"] = 2
    assert not _segments(s, 3, *_group(s))


def test_parent_scope_preserves_separate_singleton_and_does_not_infer_last():
    data = _branch_index().steps
    data.update(_chain(72, [16]))
    data[3]["completion"] = _gate(72)
    info = _segments(data, 3, *_group(data))
    assert info["scope"] == "parent" and info["target"] == 72
    assert info["segments"] == [[10, 11], [16]]


def test_joins_and_an_unparented_leaf_remain_separate_from_tape_supplements():
    ss = {
        **_chain(70, [4, 5]),
        **_chain(70, [6]),
        **_chain(70, [7, 8]),
        **_chain(None, [9], None),
        **_chain(71, [10, 11]),
        **_chain(72, [12]),
        **_chain(80, [13], 9),
    }
    ss[4]["legacy"] = [{"mission": 1}]
    ss[5]["city_path"]["next"] = [7, 9]
    ss[6]["city_path"]["next"] = [7]
    ss[7]["city_path"]["previous"] = [5, 6]
    ss[9]["city_path"]["previous"] = [5]
    ss[13]["completion"] = _gate(12)
    index = _index(ss)
    index.episodes = {98: {"tape": {"resource_groups": [7]}}, 13: {"tape": {"resource_groups": [9]}}}
    plan = Chapter([[4, 5]], [], [98])
    extend_branches(index, plan, _group(ss)[0], set())
    assert plan.tracks == [[4, 5]]
    assert plan.supplements == [[10, 11]]
    assert sorted(plan.branches) == [[6], [7, 8], [9]]
    assert plan.junctions == [
        {"step": 5, "field": "next", "peers": [7, 9], "outside": 0},
        {"step": 7, "field": "previous", "peers": [5, 6], "outside": 0},
    ]
    assert not set(plan.keys(index)).intersection({12, 13})


def test_special_requires_both_sides_and_every_gate_must_be_in_its_pack():
    ss = {**_chain(70, [1]), **_chain(71, [2, 3], 8), **_chain(72, [4], 9), **_chain(73, [6], None)}
    ss[2]["activation"] = _gate(70)
    ss[4]["activation"] = _gate(73)
    ss[6]["activation"] = _gate(3)
    ss[98] = {**_chain(None, [98], None)[98], "completion": _gate(2)}
    i = _index(ss)
    i.episodes = {
        98: {"tape_id": 45, "tape": {"id": 45, "name": "视界", "name_key": "A_ova", "resource_groups": [8]}}
    }
    main = {"A": [1], "B": [4]}
    (book,) = specials(i, main)
    assert book.bridge == 6 and book.entry == [2] and book.exit == 4 and book.plan.tracks == [[2, 3]]
    assert not specials(i, {"A": [4], "B": [1]})
    for k, field in ((98, "completion"), (2, "activation"), (4, "activation"), (6, "activation")):
        bad = deepcopy(i)
        bad.steps[k][field] = _gate(88)
        assert not specials(bad, main)


def test_progress_exposes_both_terms_and_skips_partial_or_unknown_requirements():
    rows = [
        {**v, "title": str(k), "step": k, "chapter": "A"}
        for k, v in {**_chain(71, [2]), **_chain(72, [3])}.items()
    ]
    rows[-1]["activation"] = _gate(71, 2)
    assert [r["scope"] for r in progress(rows)[0]["requires"]] == ["parent", "step"]
    rows[-1]["activation"]["logic"] = "any"
    assert not progress(rows)
    rows[-1]["activation"] = _gate(2, 505)
    assert not progress(rows)
