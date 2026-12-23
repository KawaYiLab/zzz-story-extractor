"""Non-destructive protagonist views. The original mixed lines are always retained."""

from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from itertools import groupby

from .model import SceneKey


@dataclass(frozen=True, slots=True)
class RoutePair:
    wise: str
    belle: str
    evidence: str


def _peer(row: dict) -> str | None:
    perform = row.get("perform") or {}
    peer = perform.get("paired_key")
    if not perform.get("explicit_gender") or not peer or perform.get("copy_of"):
        return None
    if perform.get("paired_keys") and set(perform["paired_keys"]) != {peer}:
        return None
    if perform.get("sides") and set(perform["sides"]) != {row.get("selected_variant")}:
        return None
    return peer


def route_pairs(rows: list[dict]) -> Iterator[RoutePair]:
    """Pair by an identical source, or reciprocal and unambiguous Perform evidence."""
    groups: dict[tuple[SceneKey, str], list[dict]] = defaultdict(list)
    for row in rows:
        groups[SceneKey.from_record(row), row["source_key"]].append(row)
    for (scene, key), lines in groups.items():
        if len(lines) == 2:
            a, b = lines
            if {a.get("selected_variant"), b.get("selected_variant")} != {"M", "F"}:
                continue
            if a["selected_variant"] == "F":
                a, b = b, a
            yield RoutePair(a["line_id"], b["line_id"], "same_source")
        elif len(lines) == 1 and lines[0].get("selected_variant") == "M":
            a = lines[0]
            if (video := a.get("video")) and (peer := video.get("paired_key")):
                other = groups.get((scene, peer), [])
                if len(other) == 1 and other[0].get("selected_variant") == "F":
                    alternate = other[0].get("video") or {}
                    if (
                        alternate.get("paired_key") == key
                        and alternate.get("resource") == video["resource"]
                        and a["line_no"] == other[0]["line_no"]
                    ):
                        yield RoutePair(a["line_id"], other[0]["line_id"], "video_track")
                continue
            if not (peer := _peer(a)):
                continue
            other = groups.get((scene, peer), [])
            if len(other) == 1 and _peer(other[0]) == key and other[0].get("selected_variant") == "F":
                yield RoutePair(a["line_id"], other[0]["line_id"], "reciprocal_perform")


def select_route(rows: list[dict], side: str | None = None) -> list[dict]:
    """Only remove the opposite member of a proven pair. Unpaired sources remain visible."""
    if side is None:
        return list(rows)
    if side not in {"M", "F"}:
        raise ValueError("主角视角必须是 M（哲）或 F（铃）")
    hidden = {pair.belle if side == "M" else pair.wise for pair in route_pairs(rows)}
    return [row for row in rows if row["line_id"] not in hidden]


def _choice_node(row: dict) -> tuple | None:
    occurrences = (row.get("perform") or {}).get("occurrences") or []
    if row.get("line_type") != "option" or len(occurrences) != 1:
        return None
    event = occurrences[0]
    if not event.get("is_option") or not event.get("asset"):
        return None
    if event.get("section") is None or event.get("node") is None:
        return None
    return SceneKey.from_record(row), event["asset"], event["section"], event["node"]


def choice_groups(rows: Iterable[dict]) -> Iterator[list[str]]:
    """Adjacent options on one resource node. Branch destinations remain unknown."""
    for node, group in groupby(rows, key=_choice_node):
        if node is None:
            continue
        lines = list(group)
        if len({row["source_key"] for row in lines}) > 1:
            yield [row["line_id"] for row in lines]
