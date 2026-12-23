from copy import deepcopy

import pytest

from zzz_story.story.routes import RoutePair, choice_groups, route_pairs, select_route


def line(key: str, side=None, peer=None, *, scene="01", chapter="Chapter120", family="GalGame", node=None):
    perform = {}
    if peer:
        perform.update(explicit_gender=True, paired_key=peer, paired_keys=[peer], sides=[side])
    if node is not None:
        perform["occurrences"] = [{"asset": "a", "section": 0, "node": node, "is_option": True}]
    return {
        "chapter": chapter,
        "family": family,
        "scene": scene,
        "source_key": key,
        "line_id": f"{key}:{side}",
        "selected_variant": side,
        "perform": perform,
        "text": "一句话",
        "line_type": "option" if node is not None else "dialogue",
    }


def test_route_view_retains_original_lines_unpaired_readings_and_repeats():
    rows = [
        line("001", "F", "002"),
        line("002", "M", "001"),
        line("003"),
        line("004"),
        line("005", "M"),
        line("005", "F"),
        line("006F", "F"),
    ]
    before = deepcopy(rows)
    assert list(route_pairs(rows)) == [
        RoutePair("002:M", "001:F", "reciprocal_perform"),
        RoutePair("005:M", "005:F", "same_source"),
    ]
    assert select_route(rows, "M") == [rows[i] for i in (1, 2, 3, 4, 6)]
    assert select_route(rows, "F") == [rows[i] for i in (0, 2, 3, 5, 6)]
    assert select_route(rows) == rows == before
    with pytest.raises(ValueError):
        select_route(rows, "x")


@pytest.mark.parametrize("overrides", [{"scene": "02"}, {"family": "Chat"}, {"chapter": "Chapter130"}])
def test_no_route_or_choice_link_across_scene_namespaces(overrides):
    rows = [line("001", "F", "002", node=0), line("002", "M", "001", node=0, **overrides)]
    assert not list(route_pairs(rows))
    assert not list(choice_groups(rows))
    assert not list(route_pairs([line("same", "F"), line("same", "M", **overrides)]))


@pytest.mark.parametrize(
    "changes",
    [
        {"explicit_gender": False},
        {"paired_key": "other"},
        {"copy_of": "001"},
        {"paired_keys": ["001", "003"]},
        {"sides": ["M", "F"]},
        {"sides": ["F"]},
    ],
)
def test_ambiguous_resource_evidence_never_hides_a_line(changes):
    rows = [line("001", "F", "002"), line("002", "M", "001")]
    rows[1]["perform"].update(changes)
    assert not list(route_pairs(rows))
    assert select_route(rows, "M") == select_route(rows, "F") == rows


def test_same_side_or_multiple_references_are_not_pairs():
    assert not list(route_pairs([line("a", "M", "b"), line("b", "M", "a")]))
    assert not list(route_pairs([line("a", "M", "b"), line("b", "F", "a"), line("b", "F")]))


def test_choices_need_same_consecutive_unique_resource_node():
    rows = [
        line("a", node=0),
        line("b", node=0),
        line("c"),
        line("d", node=0),
        line("e", node=1),
        line("f", node=1),
        line("g", node=1),
        line("h", "M", node=2),
        line("h", "F", node=2),
    ]
    rows[5]["perform"]["occurrences"] *= 2
    assert list(choice_groups(rows)) == [["a:None", "b:None"]]
    rows[5]["perform"]["occurrences"].pop()
    rows[6]["perform"]["occurrences"][0]["section"] = 1
    assert list(choice_groups(rows)) == [["a:None", "b:None"], ["e:None", "f:None"]]
