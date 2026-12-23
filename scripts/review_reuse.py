"""Find exact reuse of routed source IDs. Shared lines do not imply a playback edge."""

from __future__ import annotations

from collections import defaultdict
from difflib import SequenceMatcher
from itertools import combinations

from zzz_story.playback.voice import reading

from .city_review import SIDES


def shared_lines(left, right):
    """Store half-open, zero-based indices. Count repeated occurrences at most once per match."""
    result = {}
    for side in SIDES:
        a, b = left.get(side), right.get(side)
        if not a or not b:
            continue
        spans = []
        for i, j, n in SequenceMatcher(
            None, a, b, autojunk=False
        ).get_matching_blocks():
            if n:
                spans.append(
                    dict(left=i, right=j, count=n, first=a[i], last=a[i + n - 1])
                )
        if not spans:
            continue
        result[side] = dict(
            left=len(a),
            right=len(b),
            shared=sum(v["count"] for v in spans),
            spans=spans,
        )
    return result


def _covered(index, routes, locations, parents):
    """A short entry entirely covered by a city scene need not have its own appendix."""
    owner = defaultdict(set)
    for token in parents:
        for line in index.media[token]["lines"]:
            owner[line].add(token)
    for key, item in index.media.items():
        if (
            key in locations
            or item["kind"] != "Chat"
            or not item.get("registry_only")
            or not item.get("dialogue")
        ):
            continue
        if not (lines := item["lines"]) or lines[0] not in owner:
            continue
        matches = [
            token
            for token in owner[lines[0]]
            if set(lines) < set(index.media[token]["lines"])
        ]
        if len(matches) != 1:
            continue
        parent = matches[0]
        selected = {
            s: [r["line_id"] for r in reading(item, routes[s], s)] for s in SIDES
        }
        spans = shared_lines(parents[parent]["routes"], selected)
        if all(
            side in spans
            and len(spans[side]["spans"]) == 1
            and spans[side]["shared"] == len(selected[side])
            for side in SIDES
        ):
            yield parent, dict(media=key, routes=selected, overlap=spans)


def attach_reuse(rows, index, locations, routes):
    # Match actual routed line IDs, not numeric ranges, shared names or translations.
    items = {
        r["media"]: r
        for r in rows
        if r["record_type"] == "scene" and not r.get("route")
    }
    for token, covered in _covered(index, routes, locations, items):
        items[token].setdefault("contained_dialogues", []).append(covered)
    for row in rows:
        for comparison in row.get("comparisons", ()):
            for scene in comparison["scenes"]:
                items[scene["media"]] = scene
    sources = defaultdict(set)
    for token, entry in items.items():
        for side, keys in entry["routes"].items():
            for line in keys:
                sources[side, line].add(token)
    pairs = {
        pair for tokens in sources.values() for pair in combinations(sorted(tokens), 2)
    }
    for a, b in sorted(pairs):
        left, right = items[a], items[b]
        match = shared_lines(left["routes"], right["routes"])
        if match:
            left.setdefault("shared_dialogues", []).append(
                dict(media=b, links=right["links"], overlap=match)
            )
