"""Cross-version checks on the original scene registrations, without inferring callers."""

from __future__ import annotations

import json
import re

from scripts.branch_history import DATA, digest
from zzz_story.clean import clean_text
from zzz_story.playback.city_route import require
from zzz_story.playback.voice import reading

SIDES = ("F", "M")
# Only include the two simultaneous registrations here. The second has no
# complete, verified pair of scripts and must never be shown as the next chat.
ALTERNATE = 3019026
ONGOING = (110701044, 110701018)
# Stage directions with no indexed dialogue. Preserve the original type and paths only.
STAGE_CUES = (61000031, 61000032, 61000033, 61000034, 80000005)
# Exits on reviewed paths without a matching step number in the destination.
EXITS = (1004, 1020, 1025, 1032, 10142, 10162, 10165, 10210, 10222, 10225, 10228, 10232, 10292, 10323, 10325, 10328)


def reviewed():
    return {int(k): row for k, row in json.loads((DATA / "scenes.json").read_bytes()).items()}


def token_for(number):
    return f"ongoing:{number}" if number in ONGOING else f"perform:{number}"


def text_signature(rows):
    return digest([[key, value.strip()] for key, value in rows])


def paragraph_signature(rows):
    """Only fold repeated line breaks, retaining every other character."""
    return text_signature((key, re.sub(r"\n{2,}", "\n", value)) for key, value in rows)


def comic_marks(item, lines):
    """Only retain comics with one ordered, unambiguous sequence of owned text markers."""
    markers = []
    owners = set()
    seen = set()
    require(item["binding"] == "comic_marker" and item["assets"]["M"] == item["assets"]["F"]
            and lines and [r["line_id"] for r in lines] == item["lines"], "漫画文本或双视角资源不同")
    for line in lines:
        contexts = [r for r in line["comic_context"] if r["asset"] == item["assets"]["M"]]
        require(len(contexts) == 1, "漫画气泡不在唯一的目标时间轴上")
        mark = contexts[0]
        point, when = mark["marker_path_id"], mark["marker_time"]
        require(mark["text_key"] == line["source_key"] and mark["evidence"] == "comic_config_owned_timeline_bubble_uuid"
                and mark["pointer_resolution"] == "external_cab_name_and_path_id"
                and type(point) is int and point not in seen and point != 0
                and type(when) in (int, float) and 0 <= when < float("inf")
                and (not markers or markers[-1][1] < when), "漫画气泡编号、归属或时间顺序有变")
        seen.add(point)
        owners.add((mark["timeline_bundle"], mark["timeline_path_id"], mark["timeline"]))
        markers.append([point, when])
    require(len(owners) == 1, "核对漫画包含不同的时间轴")
    bundle, path, name = owners.pop()
    return dict(bundle=bundle, timeline=path, name=name, markers=markers)


def scene_record(item, routes):
    """Pin both script payloads, their projected control flow and every routed line.

    An optional loading-page annotation is checked separately. Earlier packages
    did not retain this annotation when options had to be recovered.
    """
    proof = dict(kind=item["kind"], binding=item["binding"])
    if item["kind"] in ("Chat", "GalGame", "Video", "Comic", "Bubble"):
        registration = [item["type_id"], item["assets"]["M"], item["assets"]["F"]]
        kind = {"Chat": 3, "GalGame": 1, "Video": 5, "Comic": 2, "Bubble": 4}[item["kind"]]
        require(registration[0] == kind and all(registration[1:]), "历史对照的演出登记不完整")
        if kind == 2:
            markers = [comic_marks(item, reading(item, routes[s], s)) for s in SIDES]
            require(markers[0] == markers[1], "漫画两条视角的时间轴标记不同")
            proof["comic"] = markers[0]
        elif kind == 4:
            field = "bubble" if "bubble" in item else "untimed"
            proof[field] = item[field]
        elif kind == 5:
            require(item["binding"] == "movie_timeline" and item["movie"]["tracks"], "回放影片缺少字幕轨")
            proof["movie"] = item["movie"]
        else:
            proof["scripts"] = {
                p: {k: v for k, v in item["dialogue"][p].items() if k != "loading"}
                for p in set(registration[1:])
            }
    else:
        require(item["kind"] == "Ongoing", "未知的历史资源类型")
        registration = list(zip(item["tip_positions"], item["source_keys"], strict=True))
    keys, text = {}, {}
    for side in SIDES:
        lines = reading(item, routes[side], side)
        require(lines, "历史对照缺少可读对白")
        keys[side] = [r["source_key"] for r in lines]
        text[side] = text_signature((r["source_key"], r["text"]) for r in lines)
        proof[side] = [[r["line_id"], r.get("line_type"), r.get("speaker"), r.get("_address")] for r in lines]
    return [digest(registration), digest(proof), keys, text]


def historical_scenes(city, text, scripts):
    """Compare both asset paths and all keys on each current route with one sample."""
    perform = city.perform
    ongoing = {}
    if city.graphs is not None:
        for (number, pos), (actor, key, _) in city.tips.items():
            if number in ONGOING:
                require(type(pos) is int and pos > 0 and actor and key, "沿途对白位置或署名不符")
                ongoing.setdefault(number, []).append([pos, key])
        for number in ONGOING:
            calls = sorted(ongoing[number])
            require([p for p, _ in calls] == list(range(1, len(calls) + 1)), "沿途对白位置重复或不完整")
            ongoing[number] = calls
    registrations = {**perform, **ongoing}
    # Keep the full pair when an alias or an older route would be hidden by
    # an ID-only match. An identical text key alone is never a script match.
    result = {}
    for number, (paths, _, keys, expected) in scripts.items():
        if number not in registrations:
            continue
        registration = registrations[number]
        if digest(registration) != paths:
            result[number] = dict(other_registration=registration)
            continue
        sides = {}
        for side in SIDES:
            missing = [key for key in keys[side] if not text.get(key)]
            if missing:
                sides[side] = dict(missing=missing)
                continue
            values = [(k, clean_text(text[k], side).text) for k in keys[side]]
            signature = text_signature(values)
            if signature != expected[side]:
                sides[side] = dict(other_text=signature, paragraphs=paragraph_signature(values))
        result[number] = sides
    for number in (ALTERNATE, *STAGE_CUES):
        if number in perform:
            result[number] = dict(registration_only=perform[number])
    return result


def transition_record(enabled, position, tip=None, source=None, text=None):
    require(type(enabled) is bool and isinstance(position, str), "转场位置类型不符")
    row = [enabled, position]
    if source:
        require(type(tip) is int and tip > 0 and text and text.strip(), "转场加载文字缺失")
        row.extend((tip, source, digest(text)))
    return row
