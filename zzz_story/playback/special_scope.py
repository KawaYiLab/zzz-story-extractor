"""Derive OVA folders from the paths in the replay catalog, in both directions."""

from __future__ import annotations

import re
from collections import defaultdict

from .archive import tape_groups

_BASE = "Data/ScriptConfig/Perform/Data/"
_FOLDER = r"(Special[1-9][0-9]*[A-Za-z&]+)"
_GAL = re.compile(_BASE + r"GalGame/" + _FOLDER + r"/(?:Companion_)?GalGame_\1_[0-9]+F?\.asset")
_CITY = re.compile(_BASE + r"(Chat|Bubble)/" + _FOLDER + r"/Companion_\1_\2_([0-9]+)\.asset")


def tape_folders(index):
    """Require a single folder per OVA and a single owner per replay folder."""
    owners = defaultdict(set)
    candidates = {}
    for tid, episodes in tape_groups(index).items():
        tape = index.episodes[episodes[0]]["tape"]
        folders = set()
        complete = True
        for eid in episodes:
            for entry in index.episodes[eid]["entries"]:
                media = index.media.get(entry["media"], {})
                if media.get("kind") != "GalGame":
                    continue
                for side in ("M", "F"):
                    path = media.get("assets", {}).get(side) or ""
                    if match := _GAL.fullmatch(path):
                        owners[match[1]].add(tid)
                        folders.add(match[1])
                    else:
                        complete = False
        if (
            complete
            and len(folders) == 1
            and tape.get("name_key", "").endswith("_ova")
            and tape.get("name")
            and len(tape.get("resource_groups", ())) == 1
        ):
            candidates[tid] = (folders.pop(), tape)
    return {folder: tape for tid, (folder, tape) in candidates.items() if owners[folder] == {tid}}


def folder_for(item):
    paths = item.get("assets", {})
    if set(paths) != {"M", "F"} or not (match := _CITY.fullmatch(paths["M"] or "")):
        return None
    if (
        item["id"] != "perform:" + match[3]
        or item["kind"] != match[1]
        or paths["F"] not in (paths["M"], paths["M"][:-6] + "F.asset")
    ):
        return None
    return match[2]


def borrowed_lines(item, rows):
    """Shared menu/black-screen keys must retain their original main-story addresses."""
    if not item["scenes"]:
        return []
    if len(item["scenes"]) != 1 or item["kind"] != "Chat" or item["assets"]["M"] == item["assets"]["F"]:
        raise ValueError("invalid_special_scope")
    scene = item["scenes"][0]
    chapter, number = scene["chapter"], scene["scene"]
    if scene["family"] != "MainChat" or not re.fullmatch(r"Chapter[0-9]+", chapter) or not number.isdigit():
        raise ValueError("invalid_special_origin")
    stem = f"MainChat_{chapter}_{number}"
    original = _BASE + f"Chat/{chapter}/{stem}"
    canonical = {original + suffix for suffix in (".asset", "F.asset")}
    allowed = {
        ("MainCityChatTransitionDisplayItem", "textKey", True, False),
        ("MainCityChatBlackScreenNode", "dialogueKeys", False, True),
    }
    keys = []
    for line in item["lines"]:
        row = rows[line]
        if "domain" in row:
            continue
        occurrences = (row.get("perform") or {}).get("occurrences", ())
        roles = {
            (o["node_type"], o["text_field"], o["is_option"], o["is_narration"])
            for o in occurrences
            if o["asset"] in canonical or o["asset"] in item["assets"].values()
        }
        if (
            not re.fullmatch(stem + r"_[0-9]+", row["source_key"])
            or any(row[k] != scene[k] for k in ("chapter", "family", "scene"))
            or not canonical.issubset(o["asset"] for o in occurrences)
            or not any(o["asset"] in item["assets"].values() for o in occurrences)
            or len(roles) != 1
            or not roles <= allowed
            or row.get("speaker")
        ):
            raise ValueError("invalid_special_origin")
        keys.append(line)
    if not keys or len(keys) == len(item["lines"]):
        raise ValueError("invalid_special_scope")
    return sorted(keys)
