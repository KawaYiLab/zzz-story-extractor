"""Recover text only from a verified, still referenced dialogue instruction."""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict

from ..content import ContentKey
from ..extras import extract_extras
from ..sources.rescue_chat import rescue_line, rescue_path, rescue_speaker
from ..sources.rescue_excerpts import excerpt_key, registered
from ..sources.rescue_gal import rescue_gal_line
from ..speakers import SpeakerIndex
from ..story.model import SceneKey
from ..textmap import TextMap
from .city_games import game_opening, game_path

CHAPTER = "legacy.Perform"
_CITY_SPEECH = re.compile(r"(?:DefaultChat_\w+|Subway_\w+_Chat|MainChat_StoreNPC_\w+)_\d+")
_CITY_NARRATION = re.compile(r"Quest_Transition_\d+_\d+")
_SCENE_CHAT = re.compile(r"Chat_SceneObject\d+_\d+_\d+")
_LOADING = re.compile(r"LoadingQuest\d+")


def _shared_key(key: str, link: dict) -> bool:
    """Only non-voiced interactions with a consistent role on every use."""
    if not link.get("occurrences") or any(
        link.get(k) for k in ("voice_keys", "avatars", "explicit_gender", "paired_key", "copy_of")
    ):
        return False
    if _LOADING.fullmatch(key):
        expected = (
            "TransitionWithActionsCfg",
            "MainCityChatTransitionWithActionsNode",
            "DialogueKey",
            True,
            False,
        )
    elif _SCENE_CHAT.fullmatch(key):
        if link.get("is_option"):
            expected = ("MainCityChatTransitionDisplayItem", "MainCityChatTransitionNode", "textKey", False, True)
        else:
            expected = ("MainCityChatPlayStoryNode", "MainCityChatPlayStoryNode", "dialogueKey", False, False)
    else:
        return False
    fields = ("node_type", "parent_node_type", "text_field", "is_narration", "is_option")
    return all(tuple(v.get(field) for field in fields) == expected for v in link["occurrences"])


def _city_key(key: str, link: dict) -> bool:
    if _CITY_NARRATION.fullmatch(key):
        expected = ("MainCityChatBlackScreenNode", "dialogueKeys", True)
    elif _CITY_SPEECH.fullmatch(key):
        expected = ("MainCityChatPlayStoryNode", "dialogueKey", False)
    else:
        return False
    return bool(link.get("occurrences")) and all(
        (v.get("node_type"), v.get("text_field"), v.get("is_narration")) == expected
        and v.get("is_option") is False
        for v in link["occurrences"]
    )


def _slots(proof: dict) -> dict[str, set[tuple]]:
    slots = defaultdict(set)
    for path, script in proof.items():
        for i, section in enumerate(script["sections"]):
            for j, node in enumerate(section):
                for key in node.get("say", ()):
                    slots[key].add((path, i, j, False))
                for key, _ in node.get("options", ()):
                    slots[key].add((path, i, j, True))
    return dict(slots)


def _occurrences(link: dict) -> set[tuple]:
    return {(v["asset"], v["section"], v["node"], v["is_option"]) for v in link.get("occurrences", ())}


def relocations(item: dict, rows: dict) -> dict:
    """Allow an address change only for one occurrence of the same key, kind and asset."""
    current = _slots(item["dialogue"])
    prior = defaultdict(set)
    for line in item["lines"]:
        row = rows[line]
        for path, section, node, option in _occurrences(row.get("perform") or {}):
            if path in item["dialogue"]:
                prior[path, row["source_key"]].add((section, node, option))
    changes = defaultdict(dict)
    for (path, key), old in prior.items():
        new = {(s, n, option) for p, s, n, option in current.get(key, ()) if p == path}
        if len(old) == len(new) == 1 and old != new:
            ((a, b, was_option),) = old
            ((c, d, option),) = new
            if option == was_option:
                changes[path][key] = {"from": [a, b], "to": [c, d], "option": option}
    return dict(changes)


def recover(
    item: dict,
    proof: dict,
    known: set[str],
    speakers: SpeakerIndex,
    text: TextMap,
    offset: int,
    *,
    shared: bool = False,
    rescue: bool = False,
    game: bool = False,
) -> list[dict]:
    """A spelling pattern alone must never make a test, name or UI label publishable."""
    family = item["kind"]
    city = "rescue_context" in item
    excerpt = registered(item)
    if family not in ("GalGame", "Chat") or not proof or set(item["assets"].values()) != proof.keys():
        return []
    if excerpt:
        if shared or game or rescue or item.get("lines") or item.get("scenes"):
            return []
    elif game:
        if shared or rescue or not game_path(item) or not item.get("lines"):
            return []
    elif rescue:
        if shared or not rescue_path(item, city=city) or (item.get("lines") and not city) or item.get("scenes"):
            return []
    elif family == "Chat" and not (item.get("registry_only") and item.get("lines") and item.get("scenes")):
        return []
    scene = item["id"].removeprefix("perform:")
    candidates = []
    for key, slots in _slots(proof).items():
        if key in known:
            if excerpt or rescue and not city:
                return []
            continue
        info = speakers.lookup(key)
        link = info.perform if info else None
        if not link or link.get("copy_of") or not text.get(key):
            return []
        if excerpt:
            if info.has_voice or not excerpt_key(item, key, link):
                return []
        elif game:
            if info.has_voice or not game_opening(item, proof, key, link):
                return []
        elif rescue:
            if not rescue_line(item, key, link, city=city):
                return []
        elif shared:
            if family != "Chat" or info.speaker or info.has_voice or not _shared_key(key, link):
                return []
        elif family == "Chat" and not _city_key(key, link):
            return []
        if family == "GalGame" and not (key.startswith(("GalGame_", "Galgame_")) or rescue_gal_line(item, key)):
            return []
        found = _occurrences(link)
        assets = set(link["assets"])
        if shared or excerpt:
            found = {v for v in found if v[0] in proof}
            assets.intersection_update(proof)
        if found != slots or assets != {s[0] for s in slots}:
            return []
        option = all(s[-1] for s in slots)
        if option != bool(link.get("is_option")) or any(s[-1] != option for s in slots):
            return []
        candidates.append(
            ContentKey(key, "legacy", family, "Perform", scene, "line", len(candidates) + 1, option=option)
        )
    if not candidates:
        return []
    # A description before a quoted note is not a speaker, e.g. the writing
    # found in the cassette box. These excerpts only use script identities.
    additions, _ = extract_extras(text, speaker_index=speakers, candidates=candidates, allow_inline_speaker=not excerpt)
    if {r["source_key"] for r in additions} != {c.key for c in candidates}:
        return []
    for pos, row in enumerate(additions, 1):
        if (rescue or excerpt) and not row.get("speaker") and row["line_type"] != "option":
            name = rescue_speaker(proof[item["assets"]["M"]], row["source_key"], row["perform"])
            if name:
                row.update(
                    speaker=name, speaker_status="inferred", speaker_source="scene_alias", line_type="dialogue"
                )
                row.pop("speaker_gap_reason", None)
                row.pop("speaker_confidence", None)
        row.update(
            order=offset + pos,
            chapter_label="旧版剧情 · 演出补录",
            order_source="perform_node",
            context_status="resource_linked",
            recovered_from=item["id"],
        )
        if title := item.get("title"):
            row["scene_title"] = title.strip("「」")
    return additions


def shared_rows(proposals: list[tuple[dict, list[dict]]], offset: int) -> list[dict]:
    """One row per text identity, restricted to the scripts that passed both route checks."""
    grouped = defaultdict(list)
    for item, additions in proposals:
        for row in additions:
            grouped[row["line_id"]].append((item, row))
    result = []
    for position, owners in enumerate(grouped.values(), 1):
        first = owners[0][1]
        fields = ("source_key", "text", "line_type", "selected_variant", "text_variants", "perform")
        if any(any(row.get(k) != first.get(k) for k in fields) for _, row in owners):
            raise ValueError("共用对白的原文或演出证据冲突")
        paths = {p for item, _ in owners for p in item["assets"].values()}
        link = first["perform"]
        bound = {
            **link,
            "assets": [p for p in link["assets"] if p in paths],
            "occurrences": [o for o in link["occurrences"] if o["asset"] in paths],
        }
        result.append(
            {
                **first,
                "order": offset + position,
                "perform": bound,
                "recovered_also": [m["id"] for m, _ in owners[1:]],
            }
        )
    return result


def _digest(row: dict) -> str:
    return hashlib.sha256(
        json.dumps(row, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()
    ).hexdigest()


def extend_media(item: dict, additions: list[dict]) -> dict:
    """The new rows form an append-only suffix, preserving all previously published IDs and positions."""
    ids = [r["line_id"] for r in additions]
    existing = [SceneKey.from_record(s) for s in item.get("legacy_scenes", [])]
    scenes = [s._asdict() for s in dict.fromkeys(existing + [SceneKey.from_record(r) for r in additions])]
    return {
        **item,
        "legacy_scenes": scenes,
        "status": "linked",
        "lines": item["lines"] + ids,
        "legacy_lines": item.get("legacy_lines", []) + ids,
        "recovered": {r["line_id"]: _digest(r) for r in additions},
    }


def check_recovered(media: dict, diagnostics: dict, extra: list[dict]) -> None:
    supplemental = [r for r in extra if "recovered_from" in r]
    reported = diagnostics.get("dialogue", {}).get("recovered", [])
    if reported != [r["line_id"] for r in supplemental] or (
        supplemental and extra[-len(supplemental) :] != supplemental
    ):
        raise ValueError("旧版补录行与清单不符")
    proofs = {}
    for row in supplemental:
        token = row["recovered_from"]
        item = media[token]
        key = row["source_key"]
        shared = "recovered_also" in row
        owners = [token, *row.get("recovered_also", ())]
        slots = set()
        if len(set(owners)) != len(owners):
            raise ValueError("共用对白的来源重复")
        for owner in owners:
            entry = media[owner]
            if owner not in proofs:
                proofs[owner] = _slots(entry["dialogue"])
            actual = proofs[owner].get(key)
            if (
                not actual
                or slots.intersection(actual)
                or row["line_id"] not in entry["lines"]
                or entry["recovered"].get(row["line_id"]) != _digest(row)
                or shared
                and not (entry["kind"] == "Chat" and entry.get("registry_only") and row["family"] == "Chat")
            ):
                raise ValueError(f"旧版补录原文与脚本不符 {key}")
            slots.update(actual)
        city = "rescue_context" in item
        rescue = not shared and rescue_line(item, key, row["perform"], city=city)
        if rescue:
            name = rescue_speaker(item["dialogue"][rescue_path(item, city=city)], key, row["perform"])
            if name or row.get("speaker_source") == "scene_alias":
                if not name or row.get("speaker") != name or row.get("speaker_status") != "inferred":
                    raise ValueError(f"关卡对白与角色出场记录不符 {key}")
        if not (
            slots
            and row["line_id"] in {"EX_" + key, "EX_" + key + ":F"}
            and row["chapter"] == CHAPTER
            and row["domain"] == "legacy"
            and (
                row["family"] == "GalGame"
                and (key.startswith(("GalGame_", "Galgame_")) or not shared and rescue_gal_line(item, key))
                or row["family"] == "Chat"
                and item.get("kind") == "Chat"
                and (
                    rescue
                    or excerpt_key(item, key, row["perform"])
                    or not shared
                    and game_opening(item, item["dialogue"], key, row["perform"])
                    or item.get("registry_only")
                    and (_shared_key(key, row["perform"]) if shared else _city_key(key, row["perform"]))
                )
            )
            and row["order_source"] == "perform_node"
            and token == "perform:" + row["scene"]
            and _occurrences(row["perform"]) == slots
            and (not shared or set(row["perform"]["assets"]) == {s[0] for s in slots})
            and all(is_option == (row["line_type"] == "option") for _, _, _, is_option in slots)
        ):
            raise ValueError(f"旧版补录原文与脚本不符 {key}")
