"""Project a single call's subtitle tracks. Do not infer a side from repeated wording."""

import re
from collections import defaultdict

from .ambient import bubble_reading
from .dialogue import script_reading
from .evidence import Evidence
from .movie_cast import with_movie_speaker
from .random_menu import menu_reading
from .script_notes import excerpt
from .special_routes import project_special

_PLAYER = re.compile(r"(.+)_(StudentWise|StudentBelle)_(\d+)")


def _owners(clips: list[dict]) -> dict[str, set[str]]:
    result = defaultdict(set)
    for clip in clips:
        result[clip["source_key"]].add(clip["resource"])
    return result


def _by_resource(item: dict, lines: list[dict], owners: dict[str, set[str]]) -> dict[str, str]:
    paths = item.get("assets", {})
    if not paths.get("M") or not paths.get("F") or paths["M"] == paths["F"]:
        return {}
    exclusive = {}
    observed = set()
    for line in lines:
        if item["kind"] in {"Chat", "GalGame", "Bubble"}:
            # Older assets split the entire script by protagonist. Require
            # the actual occurrence, not a key suffix or a similar sentence.
            perform = line.get("perform") or {}
            names = {o.get("asset") for o in perform.get("occurrences", ())}
            if perform.get("copy_of") or names != set(perform.get("assets", ())):
                continue
        elif item["kind"] == "ChatPlus":
            names = set((line.get("timeline") or {}).get("timelines", ()))
        else:
            names = owners.get(line["source_key"], set())
        sides = [key for key in ("M", "F") if paths[key] in names]
        observed.update(sides)
        if len(sides) == 1 and line.get("selected_variant") in (None, sides[0]):
            exclusive[line["line_id"]] = sides[0]
    return exclusive if len(observed) == 2 else {}


def voice_routes(item: dict, rows: dict[str, dict]) -> dict[str, str]:
    rows = project_special(item, rows)
    if item["kind"] in {"Chat", "GalGame", "Bubble"}:
        return _by_resource(item, [rows[k] for k in item["lines"]], {})
    if item["kind"] not in {"ChatPlus", "Timeline"}:
        return {}
    lines = [rows[k] for k in item["lines"]]
    clips = item.get("voice_clips", ())
    result = _by_resource(item, lines, _owners(clips))
    # A shared track can hold two clips at the same instant, or two
    # versions of the same voice cue whose recordings differ in timing.
    # Interpret the 3.4 flags only as a complementary pair.
    matched = defaultdict(set)
    slots = defaultdict(list)
    for clip in clips:
        if match := _PLAYER.fullmatch(clip["voice"]):
            expected = [1, 0] if match[2] == "StudentBelle" else [0, 1]
            if clip["flags"] == expected:
                slots[clip["resource"], match[1], match[3]].append(clip)
        else:
            slots[clip["resource"], clip["seconds"]].append(clip)
    for pair in slots.values():
        if len(pair) != 2 or {tuple(c["flags"]) for c in pair} != {(1, 0), (0, 1)}:
            continue
        for clip in pair:
            matched[clip["source_key"]].add("F" if clip["flags"][0] else "M")
    for line in lines:
        sides = matched.get(line["source_key"], set()).copy()
        if route := result.pop(line["line_id"], None):
            sides.add(route)
        if len(sides) == 1:
            result[line["line_id"]] = next(iter(sides))
    return result


def _parallel_routes(index: Evidence) -> dict[str, dict[str, str]]:
    """Constrain aliased Timeline stems only when both sides have recorded clips."""
    branches = defaultdict(set)
    for flow in index.flows.values():
        direct = {n["id"]: n["calls"] for n in flow["nodes"] if n["kind"] == "PlayParallelTimeLine"}
        if not direct:
            continue
        for path in flow["paths"]:
            if side := path.get("route"):
                for key in path["nodes"]:
                    for token in direct.get(key, ()):
                        branches[token].add(side)
    result = {}
    for token, sides in branches.items():
        if sides != {"M"} or not token.endswith("B"):
            continue
        peer = token[:-1] + "G"
        if branches.get(peer) != {"F"}:
            continue
        owners = defaultdict(set)
        for side, t in (("M", token), ("F", peer)):
            for clip in index.media[t].get("voice_clips", ()):
                owners[clip["source_key"]].add(side)
        if {s for values in owners.values() for s in values} == {"M", "F"}:
            result[token] = result[peer] = {k: next(iter(v)) for k, v in owners.items() if len(v) == 1}
    return result


def route_projections(index: Evidence, story: list[dict], extra: list[dict]):
    rows = {r["line_id"]: r for collection in (story, extra) for r in collection}
    parallel = _parallel_routes(index)
    for token, item in index.media.items():
        result = voice_routes(item, rows)
        if token in parallel:
            for key in item["lines"]:
                if side := parallel[token].get(rows[key]["source_key"]):
                    result[key] = side
        yield token, result


def same_dialogue(first: dict, other: dict) -> bool:
    """A shared line does not establish that two complete scripts are interchangeable."""
    return (
        bool(first.get("assets"))
        and bool(first.get("dialogue"))
        and all(
            first.get(field) == other.get(field)
            for field in (
                "kind",
                "assets",
                "dialogue",
                "lines",
                "relocated",
                "line_routes",
                "recovered",
                "catalog_speakers",
            )
        )
    )


def reading(item: dict, rows: dict[str, dict], side: str | None) -> list[dict]:
    if side and "script_note" in item and "dialogue_gap" in item:
        return excerpt(item, rows, side)
    if "random_menu" in item:
        return menu_reading(item, rows)
    if side and "bubble" in item:
        return bubble_reading(item, rows, side)
    if side and "dialogue" in item:
        return script_reading(item, rows, side)
    routes = item.get("line_routes", {})
    order = item.get("movie_lines", {}).get(side, item["lines"])
    keys = [key for key in order if key in rows and (not side or routes.get(key, side) == side)]
    labels = item.get("movie_speakers", {})
    return [with_movie_speaker(rows[k], labels, side) for k in keys]
