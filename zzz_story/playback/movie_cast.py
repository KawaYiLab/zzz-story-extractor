"""Attribute a movie subtitle only to an unambiguous character on its own voice clip."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import PurePosixPath

from ..filecfg import AvatarFields, field_value, table_rows
from ..textmap import TextMap

_VOICE = re.compile(r"Play_vo_C\d+_E[A-Za-z0-9_]+_([A-Za-z][A-Za-z0-9]+)_\d+")


def voice_actor(clip: dict) -> str | None:
    if clip.get("kind") != "WwiseAudioClip" or clip.get("channel") not in {"CH", "CN"}:
        return None
    match = _VOICE.fullmatch(clip.get("voice", ""))
    return match[1].casefold() if match else None


def cast_table(avatars, text: TextMap, tracks: dict) -> dict:
    """Do not use fuzzy names or strip prefixes that could designate another actor."""
    wanted = {name for t in tracks.values() for clip in t["cues"] if (name := voice_actor(clip))}
    candidates = defaultdict(dict)

    def add(alias, key, source):
        if not isinstance(alias, str) or alias.casefold() not in wanted or not isinstance(key, str):
            return
        name = text.get(key)
        if (
            name
            and len(name) <= 24
            and not any(c in name for c in "{}<>\n\r")
            and name not in ("选项", "旁白", "？？？", "???")
        ):
            candidates[alias.casefold()].setdefault(name, {"source": source, "key": key, "name": name})

    for row in table_rows(avatars):
        for field in (AvatarFields.CODE, AvatarFields.ALIAS):
            add(field_value(row, field), field_value(row, AvatarFields.NAME_KEY), "AvatarBase")
    for key in text.keys():
        if key.startswith("GalNPC"):
            add(key[6:], key, "GalNPC")
    return {alias: next(iter(names.values())) for alias, names in sorted(candidates.items()) if len(names) == 1}


def movie_speakers(item: dict, cast: dict) -> dict:
    """Keep the selected timeline for each protagonist. A subtitle-only clip has no actor."""
    result = {}
    movie = item["movie"]
    for side, asset in item["assets"].items():
        path = movie["configs"][PurePosixPath(asset).stem]["paths"][side]
        owners = defaultdict(set)
        for clip in movie["tracks"][path]["cues"]:
            owners[clip["source_key"]].add(voice_actor(clip))
        labels = {}
        for key, aliases in owners.items():
            if len(aliases) != 1 or (alias := next(iter(aliases))) not in cast:
                continue
            proof = cast[alias]
            if not proof["name"] or not proof["key"] or proof["source"] not in ("AvatarBase", "GalNPC"):
                raise ValueError("影片角色缺少名字依据")
            if proof["source"] == "GalNPC" and proof["key"].casefold() != "galnpc" + alias:
                raise ValueError("影片角色别名与原文键不符")
            labels[key] = proof["name"]
        if labels:
            result[side] = labels
    return result


def with_movie_speaker(row: dict, labels: dict, side: str | None) -> dict:
    if not labels or row.get("speaker") or row.get("family") != "CS":
        return row
    names = {labels.get(route, {}).get(row["source_key"]) for route in ([side] if side else ("M", "F"))}
    if len(names) != 1 or None in names:
        return row
    return {**row, "speaker": names.pop(), "speaker_source": "movie_voice"}
