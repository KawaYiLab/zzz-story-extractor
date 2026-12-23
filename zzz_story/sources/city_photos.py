"""Confirm a single photo subject through the explicit PhotoData group list."""

from __future__ import annotations

import re
import struct
from collections import defaultdict

from .legacy_tables import _table

_TABLES = {"ConditionConfig", "MainCityQuest", "MainCityObject", "PhotoQuest", "PhotoData"}


def _photo_ref(step):
    rule = step.get("completion", {})
    terms = rule.get("terms", ())
    if not step.get("parent") or rule.get("logic") != "single" or len(terms) != 1:
        return None
    term = terms[0]
    if term.get("kind") == 3088 and (match := re.fullmatch(r"PhotoID:([1-9]\d*)", term.get("arguments", ""))):
        return term["id"], int(match[1])
    return None


def _photos(index, data, text):
    owners = _table(data, "MainCityQuest")
    conditions = _table(data, "ConditionConfig")
    objects = _table(data, "MainCityObject")
    quests = _table(data, "PhotoQuest")
    targets = defaultdict(list)
    for number, row in _table(data, "PhotoData").items():
        for group in row.numbers(13):
            targets[group].append((number, row))
    result = {}
    for key, step in index.steps.items():
        if not (ref := _photo_ref(step)):
            continue
        cid, group = ref
        if key not in owners or group not in quests or cid not in conditions or len(targets[group]) != 1:
            continue
        number, subject = targets[group][0]
        target = subject.number(3)
        if (
            conditions[cid].number(4) != 3088
            or conditions[cid].number(5) != 1
            or conditions[cid].text(1) != f"PhotoID:{group}"
            or quests[group].number(1) != 1
            or quests[group].number(3) != 1
            or subject.number(2) != 1
            or not (point := subject.text(4))
            or subject.numbers(13) != (group,)
            or owners[key].numbers(38) != (target,)
            or step.get("city_targets") != [target]
            or not (obj := objects.get(target))
            or not (position := obj.text(2))
        ):
            continue
        value = dict(condition=cid, group=group, record=number, target=target, point=point, position=position)
        if (name_key := obj.text(4)) and (name := text.get(name_key)) and name.strip():
            value.update(name_key=name_key, name=name)
        result[key] = value
    return result


def connect_photos(index, data, text):
    if not _TABLES.issubset(data.tables):
        return
    try:
        values = _photos(index, data, text)
    except (ValueError, KeyError, IndexError, TypeError, struct.error) as exc:
        index.diagnostics["city_photos"] = {"status": "unavailable", "reason": type(exc).__name__}
        return
    if values:
        for key, photo in values.items():
            index.steps[key]["city_photo"] = photo
        index.diagnostics["city_photos"] = {"steps": len(values)}


def check_photos(index):
    photos = {k: s["city_photo"] for k, s in index.steps.items() if "city_photo" in s}
    if len(photos) != index.diagnostics.get("city_photos", {}).get("steps", 0):
        raise ValueError("主城拍照步骤与清单不符")
    identities, records, targets = {}, {}, {}
    for key, photo in photos.items():
        step = index.steps[key]
        group, record, target = (photo[k] for k in ("group", "record", "target"))
        identity = (photo["position"], photo.get("name_key"), photo.get("name"))
        if (
            not _TABLES.issubset(index.diagnostics.get("data", {}).get("tables", {}))
            or not all(type(n) is int and n > 0 for n in (group, record, target, photo["condition"]))
            or _photo_ref(step) != (photo["condition"], group)
            or [target] != step.get("city_targets")
            or not all(isinstance(photo.get(k), str) and photo[k].strip() for k in ("position", "point"))
            or ("name_key" in photo) != ("name" in photo)
            or "name" in photo
            and not all(isinstance(v, str) and v.strip() for v in identity)
            or identities.setdefault(group, record) != record
            or records.setdefault(record, (group, target, photo["point"])) != (group, target, photo["point"])
            or targets.setdefault(target, identity) != identity
        ):
            raise ValueError(f"主城拍照任务的条件或目标不符 {key}")
