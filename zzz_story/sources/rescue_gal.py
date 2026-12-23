"""Reviewed registrations of the old ChapterTGS GalGame scripts."""

from __future__ import annotations

import re

PREFIX = "TGSGalGame_Chapter"
MISSING = "Chat_ChapterTGS_25_11"
BLOCK = 783151136
BLOCK_HASH = "8527877894518468640"
# The third asset refers to a missing Chat key. Asset 04 uses Chapter03.
# Each digest covers the entire scan, including source, branches, jump
# targets, voice cues and the typed occurrence of each original text key.
SCANS = {
    "perform:1019001": ("01", "01", "341086fe67b49c6f2785096538c766ac751b4d908146b2869475629355828154"),
    "perform:1019002": ("02", "02", "b587a7760b6977095853604b4a6164978dd84cfaddecc6799070d8b92f696964"),
    "perform:1019003": ("03", None, "84deaa5d0d2dd0a876de524c637b3cf3820707d129290ef87cd4707b94e27c32"),
    "perform:1019004": ("04", "03", "a247fadd6839335af0b750c5e8d57f3dd471318c4fa28cdd732b04172fc66af4"),
}
GAP = "perform:1019003"
READABLE = tuple(token for token in SCANS if token != GAP)
TEXT_SHA256 = "c9b2ddf7d0585f971316b618d79a66cab9c9eb9d670426638d6fe2f474fbedac"


def asset_path(token):
    name = SCANS[token][0]
    return f"Data/ScriptConfig/Perform/Data/GalGame/ChapterTGS/GalGame_ChapterTGS_{name}.asset"


def registration(item):
    token = item.get("id")
    return (
        token in SCANS and item.get("registry_only") is True and item.get("rescue_dialogue") is True
        and item.get("kind") == "GalGame" and item.get("type_id") == 1
        and item.get("binding") == "perform_asset" and item.get("title_key") == "Title_" + token.split(":")[1]
        and item.get("assets") == dict.fromkeys(("M", "F"), asset_path(token))
    )


def rescue_gal_line(item, key):
    if not registration(item) or item["id"] not in READABLE:
        return False
    chapter = SCANS[item["id"]][1]
    return bool(re.fullmatch(rf"{PREFIX}{chapter}_\d{{2}}(?:_\d{{2}})?", key))
