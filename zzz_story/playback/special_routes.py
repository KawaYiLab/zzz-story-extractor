"""Read an OVA's second script without changing historical corpus rows.

Some snapshots carry only one route's occurrences, including for options used
by both scripts. Recover the missing addresses from the other configured asset
and keep them local to this performance. A text key alone never adds a route.
"""

from __future__ import annotations

from collections import defaultdict

_TYPES = {
    "MainCityChatPlayStoryNode": ("dialogueKey", False, False),
    "MainCityChatTransitionDisplayItem": ("textKey", True, False),
    "MainCityChatBlackScreenNode": ("dialogueKeys", False, True),
    "GalBubbleStoryNode": ("Text", False, False),
}
_FIELDS = (
    "section",
    "node",
    "node_type",
    "text_field",
    "is_option",
    "is_narration",
    "hide_name",
    "avatar",
    "actor_id",
    "start_time",
    "end_time",
)


def _matches(occ, key, path_proof):
    i, j, kind = occ["section"], occ["node"], occ["node_type"]
    if (
        type(i) is not int
        or i < 0
        or type(j) is not int
        or j < 0
        or kind not in _TYPES
        or type(occ["is_option"]) is not bool
        or type(occ["is_narration"]) is not bool
        or _TYPES[kind] != (occ["text_field"], occ["is_option"], occ["is_narration"])
        or occ["hide_name"] is not False
        and not (occ["hide_name"] is True and kind == "MainCityChatPlayStoryNode" and occ["actor_id"] == 0)
    ):
        return False
    if kind == "GalBubbleStoryNode":
        cues = path_proof.get("cues", ())
        return i == 0 and 0 < j <= len(cues) and cues[j - 1] == [key, occ["start_time"], occ["end_time"]]
    sections = path_proof.get("sections", ())
    if i >= len(sections) or j >= len(sections[i]):
        return False
    node = sections[i][j]
    if occ["is_option"]:
        return sum(k == key for k, _ in node.get("options", ())) == 1
    if kind == "MainCityChatPlayStoryNode" and (
        type(occ["actor_id"]) is not int or occ["actor_id"] < 0 or not occ["avatar"]
    ):
        return False
    return node.get("say", ()).count(key) == 1


def _same_role(old, event, side, family):
    if any(old.get(k) != event[k] for k in ("node_type", "text_field", "is_option", "is_narration", "hide_name")):
        return False
    if not event["hide_name"]:
        return old.get("avatar") == event["avatar"]
    # The sibling table names the *other* protagonist for each selected side.
    opposite = "M" if side == "F" else "F"
    return (
        event["node_type"] == "MainCityChatPlayStoryNode"
        and type(old.get("actor_id")) is int
        and old["actor_id"] == event["actor_id"] == 0
        and bool(old.get("avatar"))
        and old.get("avatar") == family.get(side, {}).get("key")
        and event["avatar"] == family.get(opposite, {}).get("key")
        and old.get("avatar") != event["avatar"]
    )


def _extra(key, row, side, item, events, path_proof, family):
    path = item["assets"][side]
    if (
        not events
        or any(not _matches(e, key, path_proof) for e in events)
        or (row.get("perform") or {}).get("copy_of")
        or row["source_key"] != key
        or not row["text"].strip()
    ):
        raise ValueError("invalid_special_occurrence")
    old = (row.get("perform") or {}).get("occurrences", ())
    if any(o.get("asset") == path for o in old):
        raise ValueError("duplicate_special_occurrence")
    if row.get("selected_variant") not in (None, side) or any(e["hide_name"] for e in events):
        # A published one-sided choice is shared only when both assets
        # explicitly read this key with the same role.
        other = item["assets"]["M" if side == "F" else "F"]
        for e in events:
            if not any(o["asset"] == other and _same_role(o, e, side, family) for o in old):
                raise ValueError("conflicting_special_route")
    result = dict(line=row["line_id"], source_key=key, side=side, occurrences=events)
    role = family.get(side)
    if (
        role
        and not row.get("speaker")
        and all(
            e["node_type"] == "MainCityChatPlayStoryNode"
            and e["actor_id"] == role["id"]
            and e["avatar"] == role["key"]
            for e in events
        )
    ):
        result["speaker"] = role["name"]
    return result


def supplements(item, proof, occurrences, sources, family):
    """Only an otherwise complete pair of configured scripts can add an address."""
    additions = []
    paths = item["assets"]
    if paths["F"] == paths["M"] or proof.keys() != set(paths.values()):
        return additions
    for side, path in paths.items():
        for key, events in sorted(occurrences.get(path, {}).items()):
            matches = sources.get(key, ())
            if len(matches) != 1:
                continue
            row = matches[0]
            if any(o["asset"] == path for o in (row.get("perform") or {}).get("occurrences", ())):
                continue
            compact = [{k: ev[k] for k in _FIELDS} for ev in events]
            additions.append(_extra(key, row, side, item, compact, proof[path], family))
    return additions


def extend_special(item, additions):
    if not additions:
        return item
    keys = list(dict.fromkeys([*item["lines"], *(a["line"] for a in additions)]))
    return {**item, "lines": keys, "special_bindings": additions}


def verify_supplements(item, base, sources, family):
    result = {}
    proof = item.get("dialogue") or item.get("bubble", {})
    added = item.get("special_bindings", ())
    if not added:
        return result
    if not item.get("special_tape") or item["assets"]["M"] == item["assets"]["F"]:
        raise ValueError("独家视界补充地址缺少双视角脚本")
    seen = set()
    for entry in added:
        key, side = entry["source_key"], entry["side"]
        hits = sources.get(key, ())
        path = item["assets"][side]
        if len(hits) != 1 or (key, side) in seen or path not in proof:
            raise ValueError("独家视界补充原文无法唯一定位")
        events = entry["occurrences"]
        if (
            any(set(e) != set(_FIELDS) for e in events)
            or len({(e["section"], e["node"]) for e in events}) != len(events)
            or _extra(key, hits[0], side, item, events, proof[path], family) != entry
        ):
            raise ValueError("独家视界补充地址、原文或署名不符")
        seen.add((key, side))
        result[entry["line"]] = hits[0]
    base["lines"] = extend_special(base, added)["lines"]
    return result


def project_special(item, rows):
    """Overlay occurrences for this reading only, preserving any line-lookup highlights."""
    if not (added := item.get("special_bindings")):
        return rows
    merged = {k: rows[k] for k in item["lines"] if k in rows}
    sides = defaultdict(set)
    for entry in added:
        key = entry["line"]
        if key not in merged:
            continue
        row = merged[key]
        side = entry["side"]
        sides[key].add(side)
        path = item["assets"][side]
        old = row.get("perform") or {}
        for occ in old.get("occurrences", ()):
            sides[key].update(s for s, asset in item["assets"].items() if occ["asset"] == asset)
        occurrences = [*old.get("occurrences", ()), *({**e, "asset": path} for e in entry["occurrences"])]
        merged[key] = {
            **row,
            **({"speaker": entry["speaker"], "line_type": "dialogue"} if "speaker" in entry else {}),
            **(
                {"speaker": None, "line_type": "unknown"}
                if any(e["hide_name"] for e in entry["occurrences"])
                else {}
            ),
            "selected_variant": side if len(sides[key]) == 1 else None,
            "perform": {**old, "assets": sorted({o["asset"] for o in occurrences}), "occurrences": occurrences},
        }
    return merged
