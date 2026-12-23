"""Recover route-specific staging only from original, visible speech occurrences."""

from __future__ import annotations

import re
from collections import Counter, defaultdict


def contact_scenes(rows, contacts):
    """Reject a display name that also speaks in a different scene in this chapter."""
    scenes = defaultdict(set)
    if contacts and rows:
        for row in rows.values():
            name = row.get("speaker")
            if name in contacts and row.get("chapter") == contacts[name][1]["chapter"]:
                scenes[name].add((row.get("family"), row.get("scene")))
    return scenes


def contact_cast(index, item, actors, rows, contacts, scenes):
    """A shared script may use a local name and zero for both object and speaker."""
    if (
        not contacts
        or item["assets"]["F"] != item["assets"]["M"]
        or len(item.get("scenes", ())) != 1
        or not (actor := actors.get("F"))
        or actor != actors.get("M")
        or actor["object"] != 0
        or actor["speaker"] != 0
        or "speech_name_key" in actor
    ):
        return None
    line = _speaker(item, rows, "F", actor["speech"], allow_zero=True)
    if (
        not line
        or line != _speaker(item, rows, "M", actor["speech"], allow_zero=True)
        or any(line[k] != actor[k] for k in ("name_key", "source_key", "speaker"))
        or line["name"] not in contacts
    ):
        return None
    tag, profile = contacts[line["name"]]
    chapter = profile["chapter"]
    step = profile["step"]
    scene = item["scenes"][0]
    number = scene["scene"]
    if scene["chapter"] != chapter or scenes.get(line["name"]) != {(scene["family"], number)}:
        return None
    if profile["action"] == "placed_actor":
        prefix = f"Main_Chat_{chapter}_{number}_"
        if (
            scene["family"] != "Chat"
            or item["id"] != f"perform:{number}"
            or actor["name_key"] != profile["key"]
            or not actor["name_key"].startswith(prefix + "Name_")
        ):
            return None
    else:
        prefix = f"MainChat_{chapter}_{number}_"
        if (
            scene["family"] != "MainChat"
            or not re.fullmatch(r"\d+", number)
            or not re.fullmatch(rf"{prefix}Name\d+", actor["name_key"])
        ):
            return None
    if not actor["source_key"].startswith(prefix):
        return None
    return step, dict(
        action=profile["action"],
        value=tag,
        position=index.legacy[f"object:{tag}"]["position"],
        name_key=line["name_key"],
        object_key=profile["key"],
        display_name=line["name"],
        speaker=0,
        nodes={s: [[0, 0], [0, actor["look"]], [0, actor["speech"]]] for s in ("M", "F")},
        conditional=[],
    )


def _paths(item):
    return {side: item["dialogue"][item["assets"][side]] for side in ("M", "F")}


def _speaker(item, rows, side, node, *, section=0, allow_zero=False):
    path = item["assets"][side]
    block = item["dialogue"][path]["sections"][section]
    if node >= len(block) or len(keys := block[node].get("say", ())) != 1:
        return None
    hits = []
    for key in item["lines"]:
        row = rows.get(key)
        if not row or row["source_key"] != keys[0] or row.get("selected_variant") not in (None, side):
            continue
        for occ in (row.get("perform") or {}).get("occurrences", ()):
            if occ.get("asset") == path and (occ.get("section"), occ.get("node")) == (section, node):
                hits.append((row, occ))
    if len(hits) != 1:
        return None
    row, occ = hits[0]
    if (
        row.get("speaker_status") != "resolved"
        or row.get("speaker_source") != "perform"
        or not row.get("speaker")
        or occ.get("node_type") != "MainCityChatPlayStoryNode"
        or occ.get("text_field") != "dialogueKey"
        or occ.get("hide_name") is not False
        or occ.get("is_narration") is not False
        or occ.get("is_option") is not False
        or type(occ.get("actor_id")) is not int
        or occ["actor_id"] < (0 if allow_zero else 1)
        or not isinstance(occ.get("avatar"), str)
        or not occ["avatar"]
    ):
        return None
    return dict(speaker=occ["actor_id"], name_key=occ["avatar"], name=row["speaker"], source_key=keys[0])


def _pair(item):
    if item["assets"]["M"] == item["assets"]["F"]:
        return None
    pair = []
    for side in ("M", "F"):
        proof = item["dialogue"][item["assets"][side]]
        marks = proof.get("city_marks", ())
        if len(marks) < 3 or proof["sections"][0][:2] != [{"say": []}, {"say": []}]:
            return None
        obj = marks[0][3]
        if marks[:3] != [[0, 0, "enter", obj], [0, 1, "look", obj], [0, 2, "speaker", obj]]:
            return None
        pair.append(obj)
    return tuple(pair) if pair[0] != pair[1] else None


def unique_pairs(items):
    counts = Counter(pair for item in items if (pair := _pair(item)))
    return {pair for pair, n in counts.items() if n == 1}


def tagged_family(index, item, profiles, pairs, rows):
    """Before shared AvatarBase speakers, a chat could speak directly as its local NPC tag."""
    if not profiles or (pair := _pair(item)) not in pairs:
        return None
    objects = [index.legacy.get(f"object:{tag}") for tag in pair]
    if (
        not all(objects)
        or not objects[0]["position"]
        or objects[0]["position"] != objects[1]["position"]
        or len(objects[0]["owners"]) != 1
        or objects[0]["owners"] != objects[1]["owners"]
    ):
        return None
    step = objects[0]["owners"][0]
    record = index.steps.get(step, {})
    pos = objects[0]["position"]
    if (
        not record.get("parent")
        or sorted(record.get("city_targets", ())) != sorted(pair)
        or f"objective:{step}" in index.legacy
        or any(int(k) != step for k in re.findall(r"(?<!\d)([1-9]\d{6,9})(?!\d)", pos))
    ):
        return None
    speakers = {}
    for side, tag in zip(("M", "F"), pair):
        line = _speaker(item, rows, side, 2)
        if not line or line["speaker"] != tag or line["name"] != profiles[side]["name"]:
            return None
        speakers[side] = line
    if any(speakers["M"][k] == speakers["F"][k] for k in ("source_key", "name_key")):
        return None
    return step, dict(
        action="tagged_family",
        value=dict(M=pair[0], F=pair[1]),
        position=pos,
        roles=speakers,
        conditional=[],
        nodes={s: [[0, 0], [0, 1], [0, 2]] for s in ("F", "M")},
    )


def paired_cast(index, item, actors, rows):
    """One side names two objects. The other must reproduce both speakers and lines in order."""
    if (
        actors.keys() != {"M", "F"}
        or not all(actors.values())
        or any("speech_name_key" in a for a in actors.values())
    ):
        return None
    sides = [s for s, a in actors.items() if a["object"]]
    if len(sides) != 1:
        return None
    bound = sides[0]
    missing = "M" if bound == "F" else "F"
    lead, other = actors[bound], actors[missing]
    if any(lead[k] != other[k] for k in ("name_key", "source_key", "speaker")):
        return None
    tag = lead["object"]
    obj = index.legacy.get(f"object:{tag}")
    if not obj or len(obj["owners"]) != 1 or not obj["position"]:
        return None
    key = obj["owners"][0]
    step = index.steps.get(key, {})
    if not step.get("parent") or step.get("city_targets") != [tag] or f"objective:{key}" in index.legacy:
        return None
    paths = _paths(item)
    marks = paths[bound].get("city_marks", ())
    if len(marks) != 4 or paths[missing].get("city_marks"):
        return None
    second = marks[1][3]
    if (
        second == tag
        or second <= 0
        or marks[:2] != [[0, 0, "enter", tag], [0, 0, "enter", second]]
        or [m[2:] for m in marks[2:]] != [["look", tag], ["look", second]]
        or any(m[0] != 0 for m in marks)
        or not 0 < marks[2][1] < marks[3][1] < lead["speech"]
    ):
        return None
    cast = {}
    addresses = {}
    for side, a in actors.items():
        # No branch, option or intervening line may separate these two cues.
        block = paths[side]["sections"][0]
        pos = a["speech"] + 1
        while pos < len(block) and block[pos] == {"say": []}:
            pos += 1
        if pos == len(block):
            return None
        pair = [_speaker(item, rows, side, n) for n in (a["speech"], pos)]
        if not all(pair) or any(not line["name_key"].startswith("Avatar_") for line in pair):
            return None
        if any(pair[0][k] != a[k] for k in ("name_key", "source_key", "speaker")):
            return None
        cast[side] = pair
        addresses[side] = [[0, n] for n in range(pos + 1)]
    if cast[bound] != cast[missing] or any(cast[bound][0][k] == cast[bound][1][k] for k in cast[bound][0]):
        return None
    return key, dict(
        action="paired_cast",
        value=tag,
        second=second,
        position=obj["position"],
        bound_side=bound,
        roles=cast[bound],
        conditional=[],
        nodes=addresses,
    )
