"""Find conversations facing objects that appear on the completed game branch.

Object identity links scenes, not control flow. No caller, chronology or new
task association is produced, even when there is exactly one match.
"""

from __future__ import annotations

from collections import defaultdict

from ..sources.city_ui import ui_positions
from .city_games import result_writes
from .older_catalog import source_chapters
from .outcomes import choices_for_nodes


def _marks(proof):
    return proof.get("game_changes", proof.get("city_marks", ()))


def _change(proof, side):
    games = [a for a in ui_positions(proof).values() if a["kind"] == "game"]
    if len(games) != 1 or "config" not in games[0]:
        return None
    game = games[0]
    writes = result_writes(proof, game)
    if not writes or not choices_for_nodes(proof, side, [game["at"]]):
        return None
    section, node, _ = next(w for w in writes if w[2] == 1)
    # A repair swaps the original actor(s) for an equal number of distinct
    # actors on the same transition as the success text. Reject other marks.
    marks = _marks(proof)
    groups = defaultdict(set)
    for s, n, op, tag in marks:
        if (s, n) != (section, 0) or op not in {"hide", "show"} or type(tag) is not int or tag <= 0:
            return None
        groups[op].add(tag)
    hidden, shown = groups["hide"], groups["show"]
    if (
        game["npc"] not in hidden
        or len(hidden) != len(shown)
        or len(marks) != 2 * len(hidden)
        or hidden & shown
        or node <= 0
        or not proof["sections"][section][0].get("say")
    ):
        return None
    return dict(
        game=game["game"],
        at=game["at"],
        success=[section, node],
        change=[section, 0],
        hidden=sorted(hidden),
        shown=sorted(shown),
    )


def _opening(proof, shown):
    """Look cues must precede all dialogue and choices on the shared opening path."""
    poses = [(s, n, tag) for s, n, op, tag in _marks(proof) if op == "look"]
    if len(poses) != len(shown) or sorted(t for _, _, t in poses) != shown:
        return None
    first = proof["sections"][0]
    if any(s != 0 or not 0 <= n < len(first) for s, n, _ in poses):
        return None
    if any(node != {"say": []} for node in first[: 1 + max(p[1] for p in poses)]):
        return None
    return [{"object": tag, "at": [s, n]} for s, n, tag in sorted(poses)]


def _eligible(item):
    return (
        item.get("registry_only")
        and item.get("kind") == "Chat"
        and not item.get("special_tape")
        and len(source_chapters(item)) == 1
        and set(item.get("assets", {})) == {"F", "M"}
        and all(p in item.get("dialogue", {}) for p in item["assets"].values())
    )


def repair_pairs(media):
    """A second producer, viewer or unmatched member invalidates the whole pair."""
    shows, looks = defaultdict(set), defaultdict(set)
    games = set()
    for token, item in media.items():
        for proof in item.get("dialogue", {}).values():
            for _, _, op, tag in _marks(proof):
                if op == "look":
                    looks[tag].add(token)
                elif op == "show":
                    shows[tag].add(token)
                    if any(a["kind"] == "game" for a in proof.get("city_ui", ())):
                        games.add(token)
    pairs = {}
    for token in sorted(games):
        item = media[token]
        if not _eligible(item):
            continue
        changes = [_change(item["dialogue"][p], side) for side, p in item["assets"].items()]
        change = changes[0]
        if not change or changes[1] != change:
            continue
        tags = change["shown"]
        contacts = set().union(*(looks[t] for t in tags))
        if len(contacts) != 1 or token in contacts or any(shows[t] != {token} for t in tags):
            continue
        (other,) = contacts
        reply = media[other]
        if not _eligible(reply) or source_chapters(reply) != source_chapters(item):
            continue
        evidence = {side: _opening(reply["dialogue"][p], tags) for side, p in reply["assets"].items()}
        if all(evidence.values()):
            pairs[token] = {**change, "media": other, "look": evidence, "context_only": True}
    return pairs
