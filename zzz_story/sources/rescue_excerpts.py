"""Exact ChapterTGS registrations without a known caller, including two shared speech keys."""

from __future__ import annotations

BLOCKS = {335937019: "9534788794289880571", 2852926512: "8897635676960076848"}
# Full scan digests cover the asset, section graph, cast, camera and original occurrences.
SCANS = {
    "perform:3019004": "4e525023a3def50e0d485d4860927498d408b06561545c586df6122a2c960736",
    "perform:3019014": "81cf07f0b63d51c059b725251aa3822c7e9ddf6399617a6e918645c25211ba9c",
    "perform:3019018": "229b657ff46a0098aef39e96a8405181a596e87b978393d77a6fda558e058272",
    "perform:3019032": "1f1aec8e3a163a6268bc0adf2b9659d0ce2e20412c9cee2b4be483386574f9bb",
    "perform:3019035": "0207242854c37354eeeab47584032d5b7dc01e1d279a24462b8fa38ebf3db8c0",
    "perform:3019023": "df37c50eeb1f172e9d0454e718d008dde8e89a0c9f00f0f47cfc956c57091b63",
    "perform:3019029": "dd6f03b18f535f37df6fda36be2dd07a0111884e06b616a8c264f2f17177495a",
    "perform:3019034": "e67a6da7cf55e908a8833e7cd595b1548cdd5cba117ff321196a3f48e357ce4e",
}
NEW_TEXT = "8733b63798bd820995a4866012214e0cf371ed1104fc302a0fdb785107510534"
EXISTING_TEXT = "48efd41712b62d171dd662465ec6dc99f91fd64c2afc1f9f47703f35e7ef26c8"
NAMES = {
    "TGS_Chat14_01_Name01": "Fairy",
    "TGS_Chat14_01_Name02": "哲",
    "Chat_ChapterTGS_32_New_Name01": "Fairy",
    "Chat_ChapterTGS_07_Name1": "Fairy",
    "Chat_ChapterTGS_29_Name1": "铃",
}
NEW = {
    "perform:3019004": tuple(f"TGS_Chat04_{n:02}" for n in range(1, 10)),
    "perform:3019014": tuple(f"TGS_Chat14_{n:02}" for n in range(1, 6)),
    "perform:3019018": ("TGS_Chat18_01", "TGS_Chat18_02"),
    "perform:3019032": tuple(f"Chat_ChapterTGS_32_New_{n:02}" for n in range(1, 11)),
    "perform:3019035": tuple("TGS_Chat14_" + n for n in ("01", "02_01", "03", "04_01", "06")),
}
NEW_KEYS = frozenset(key for keys in NEW.values() for key in keys)
EXISTING = {
    "perform:3019023": ("Chat_ChapterTGS_23_02",),
    "perform:3019029": tuple(f"Chat_ChapterTGS_29_{n:02}" for n in (2, 3, 4, 5, 7, 8)),
    "perform:3019034": tuple(f"Chat_ChapterTGS_34_{n:02}" for n in range(1, 6)),
}
KEYS = {**NEW, **EXISTING}
ALL_KEYS = frozenset(key for keys in KEYS.values() for key in keys)


def asset_path(token):
    return f"Data/ScriptConfig/Perform/Data/Chat/ChapterTGS/Chat_ChapterTGS_{token[-2:]}.asset"


def registered(item):
    token = item.get("id")
    return (
        token in SCANS and item.get("rescue_excerpt") is True and item.get("registry_only") is True
        and item.get("kind") == "Chat" and item.get("type_id") == 3 and item.get("binding") == "perform_asset"
        and item.get("title_key") == "" and item.get("assets") == dict.fromkeys(("M", "F"), asset_path(token))
    )


def excerpt_key(item, key, link):
    if not registered(item) or key not in NEW.get(item["id"], ()):
        return False
    paths = {asset_path(t) for t, keys in NEW.items() if key in keys}
    return (
        link.get("sides") == ["F", "M"] and link.get("assets") == sorted(paths)
        and sorted(o["asset"] for o in link["occurrences"]) == sorted(paths)
        and not any(link.get(k) for k in ("copy_of", "paired_key", "explicit_gender", "voice_keys"))
    )
