"""Record incomplete or unregistered scripts separately from playable dialogue.

These references never enter media.lines, route projections, or a task's calls.
Retain exact addresses and source hashes. Do not publish raw non-key strings.
"""

from __future__ import annotations

import re
from collections import defaultdict

from ..sources.dialogue_nodes import scan_dialogues
from .dialogue_graph import control_graph, reverse_order
from .special_scope import folder_for

_BASE = "Data/ScriptConfig/Perform/Data/Chat/"
_CHAPTER = re.compile(_BASE + r"(Chapter[0-9]+)/((MainChat|SideChat)_\1_([0-9]+))\.asset")
_FIELDS = ("block", "cab", "object", "sha256")
_KINDS = {
    ("MainCityChatPlayStoryNode", "dialogueKey", False, False): "speech",
    ("MainCityChatTransitionDisplayItem", "textKey", True, False): "option",
    ("TransitionWithActionsCfg", "DialogueKey", False, True): "narration",
    ("MainCityChatBlackScreenNode", "dialogueKeys", False, True): "narration",
}


def _candidate(item):
    if not (item.get("registry_only") and item["kind"] == "Chat" and item["lines"]):
        return None
    paths = item["assets"]
    main = paths["M"] or ""
    if not (_CHAPTER.fullmatch(main) or item.get("special_tape") and folder_for(item)):
        return None
    alternate = main[:-6] + "F.asset"
    if paths["F"] not in (main, alternate):
        return None
    if item.get("dialogue_gap") in {"missing_text", "invalid_binding"} and _CHAPTER.fullmatch(main):
        return set(paths.values())
    if "dialogue" in item and paths["F"] == main:
        return {alternate}
    return None


def _document(script):
    """Keep unindexed development prose out of the bundle, even as a key."""
    result = {k: script[k] for k in _FIELDS}
    groups = []
    for i, group in enumerate(script["sections"]):
        nodes = []
        for j, node in enumerate(group):
            if "say" in node and any(not re.fullmatch(r"[A-Za-z0-9_&]+", k) for k in node["say"]):
                if len(node["say"]) != 1:
                    raise ValueError("ambiguous_literal")
                result.setdefault("masked", []).append([i, j])
                node = {"say": ["_unpublished_"]}
            nodes.append(node)
        groups.append(nodes)
    result["sections"] = groups
    return result


def _addresses(proof, side):
    nodes, links = control_graph(proof["sections"], side)
    active = set(reverse_order(links))
    for addr, node in nodes.items():
        if addr not in active:
            continue
        for key in node.get("say", ()):
            yield addr, key, False
        for key, _ in node.get("options", ()):
            yield addr, key, True


def _role(occ):
    return _KINDS.get(tuple(occ.get(k) for k in ("node_type", "text_field", "is_option", "is_narration")))


def _event(key, script, at, option):
    hits = [o for o in script["occurrences"].get(key, ()) if (o["section"], o["node"]) == at]
    if len(hits) != 1 or not (role := _role(hits[0])) or option != (role == "option"):
        raise ValueError("invalid_note_occurrence")
    return role


def _identity(item, row):
    if match := _CHAPTER.fullmatch(item["assets"]["M"]):
        chapter, stem, family, number = match.groups()
        return (
            family == "MainChat"
            and row.get("chapter") == chapter
            and row.get("scene") == number
            and row.get("family") == family
            and any(
                s["chapter"] == chapter and s["scene"] == number and s["family"] == family for s in item["scenes"]
            )
            and re.fullmatch(re.escape(stem) + r"_[0-9]+F?", row["source_key"])
        )
    folder = folder_for(item)
    stem = item["assets"]["M"].rsplit("/", 1)[1][:-6]
    return (
        folder
        and row.get("chapter") == "companion." + folder
        and row.get("domain") == "companion"
        and re.fullmatch(re.escape(stem) + r"_[0-9]+F?", row["source_key"])
    )


def _unregistered_rows(item, proof, sources, used, *, script=None):
    rows = []
    for at, key, option in _addresses(proof, "F"):
        matches = sources.get(key, ())
        if len(matches) != 1:
            continue
        row = matches[0]
        if (
            row["line_id"] in used
            or row.get("perform")
            or row.get("selected_variant") not in (None, "F")
            or not _identity(item, row)
        ):
            continue
        role = "option" if option else "speech" if row.get("speaker") else "narration"
        if script is not None and role != _event(key, script, at, option):
            raise ValueError("conflicting_note_role")
        rows.append({"line": row["line_id"], "at": list(at), "role": role})
    return rows


def _alternate(item, path, script, sources, used):
    proof = _document(script)
    rows = _unregistered_rows(item, proof, sources, used, script=script)
    if rows:
        return dict(kind="unregistered", scripts={path: proof}, rows={"F": rows})
    return None


def _confirmation(parts, stem, side):
    # This is a terminal menu, not two newly recovered lines of dialogue.
    opening = stem + ("_01" if side == "M" else "_Name01F")
    return parts == [
        [{"say": []}, {"say": []}, {"say": [opening]}, {"options": [[stem + "_02", [1, 0]]]}],
        [
            {"say": [stem + "_03"]},
            {"say": [stem + "_04"]},
            {"say": []},
            {"options": [["确认", [2, 0]], ["取消", [3, 0]]]},
        ],
        [{"set": {"TalkChoosen1": 1}}],
        [{"set": {"TalkChoosen1": 0}}],
    ]


def _shape(item, proofs):
    """Recognise only gaps that can be separated from every published address."""
    paths = item["assets"]
    main = paths["M"]
    if main not in proofs:
        return None
    _, stem, family, _ = _CHAPTER.fullmatch(main).groups()
    first = proofs[main]
    if family == "SideChat" and paths["F"] == main:
        if first.get("masked") == [[0, 1], [0, 3]] and len(first["sections"]) == 1:
            part = first["sections"][0]
            if len(part) == 4 and part[0] == {"say": []} and len(part[2].get("say", ())) == 1:
                return "literal"
        return None
    if family != "MainChat" or main == paths["F"] or any(p.get("masked") for p in proofs.values()):
        return None
    if paths["F"] not in proofs:
        if len(first["sections"]) == 1 and all(set(n) == {"say"} for n in first["sections"][0]):
            return "missing_asset"
    elif all(_confirmation(proofs[p]["sections"], stem, side) for side, p in paths.items()):
        return "name_slot"
    return None


def _partial_rows(item, proofs, kind, sources, family):
    routes = {}
    observed = set()
    for side, path in item["assets"].items():
        if path not in proofs:
            continue
        rows = []
        script = proofs[path]
        for at, key, option in _addresses(script, side):
            if kind == "literal" and key == "_unpublished_":
                continue
            if kind == "name_slot" and (key in {"确认", "取消"} or side == "F" and at == (0, 2)):
                continue
            matches = [r for r in sources.get(key, ()) if r.get("selected_variant") in (None, side)]
            if len(matches) != 1:
                return None
            row = matches[0]
            line = row["line_id"]
            if line not in item["lines"]:
                # A previously recovered loading prompt may have occurrences
                # only for the script(s) that passed both sides originally.
                if (
                    kind != "missing_asset"
                    or not re.fullmatch(r"LoadingQuest[0-9]+", key)
                    or not row.get("recovered_from")
                    or row.get("domain") != "legacy"
                    or script.get("transition") != [*at, key]
                    or option
                ):
                    return None
                rows.append(dict(line=line, at=list(at), role="narration"))
                continue
            hits = [
                o
                for o in (row.get("perform") or {}).get("occurrences", ())
                if o["asset"] == path and (o["section"], o["node"]) == at
            ]
            if len(hits) != 1 or not (role := _role(hits[0])) or option != (role == "option"):
                return None
            record = dict(line=line, at=list(at), role=role)
            if kind == "name_slot" and role == "speech":
                actor = hits[0].get("avatar")
                expected = item["assets"]["M"].rsplit("/", 1)[1][:-6] + "_Name01" + ("F" if side == "F" else "")
                if (
                    actor != expected
                    or hits[0].get("hide_name") is not False
                    or not (name := family.get(side, {}).get("name"))
                    or script.get("actor") != [actor, name]
                ):
                    return None
                record["speaker"] = name
            rows.append(record)
            observed.add(line)
        if not rows:
            return None
        routes[side] = rows
    if observed == set(item["lines"]):
        return routes
    return None


def _excerpt(item, scripts, sources, family, text):
    proofs = {p: _document(scripts[p]) for p in sorted(set(item["assets"].values())) if p in scripts}
    if not (kind := _shape(item, proofs)):
        return None
    for side, path in item["assets"].items():
        if path not in proofs:
            continue
        proof = proofs[path]
        if kind == "name_slot":
            name = item["assets"]["M"].rsplit("/", 1)[1][:-6] + "_Name01" + ("F" if side == "F" else "")
            proof["actor"] = [name, text.get(name)]
        for at, key, option in _addresses(proof, side):
            if key == "_unpublished_":
                continue
            role = _event(key, scripts[path], at, option)
            if re.fullmatch(r"LoadingQuest[0-9]+", key):
                if role != "narration" or "transition" in proof:
                    return None
                proof["transition"] = [*at, key]
    if rows := _partial_rows(item, proofs, kind, sources, family):
        return dict(kind=kind, scripts=proofs, rows=rows)
    return None


def _family(index):
    return index.diagnostics.get("legacy", {}).get("locations", {}).get("siblings", {})


def connect_script_notes(index, resources, tables, story, extra, text):
    if not index.legacy:
        return
    used = {line for item in index.media.values() for line in item["lines"]}
    registered = {p for spec in tables.perform.values() for p in (spec.wise, spec.belle) if p}
    sources = defaultdict(list)
    orphan_stems = set()
    for group in (story, extra):
        for row in group:
            key = row["source_key"]
            if key.startswith(("MainChat_Chapter", "Companion_Chat_Special", "LoadingQuest")):
                sources[key].append(row)
                if row["line_id"] not in used and not row.get("perform"):
                    orphan_stems.add(key.rsplit("_", 1)[0])
    candidates = {}
    for token, item in index.media.items():
        if not (paths := _candidate(item)):
            continue
        main = item["assets"]["M"]
        if main not in paths and (
            registered.intersection(paths) or main.rsplit("/", 1)[1][:-6] not in orphan_stems
        ):
            continue
        candidates[token] = paths
    if not candidates:
        return
    wanted = set().union(*candidates.values())
    located = set().union(*resources.locate(wanted).values())
    scripts, report = scan_dialogues(resources, located, text=text, retain_occurrences=located)
    for token, paths in candidates.items():
        item = index.media[token]
        if not (paths & located) <= scripts.keys():
            continue
        try:
            if "dialogue_gap" in item:
                note = _excerpt(item, scripts, sources, _family(index), text)
            else:
                (path,) = paths
                if path not in scripts:
                    continue
                note = _alternate(item, path, scripts[path], sources, used)
        except (KeyError, ValueError, TypeError, IndexError):
            continue
        if note:
            item["script_note"] = note
    index.diagnostics["script_notes"] = {
        "scan": report,
        "unlocated": sorted(wanted - located),
        "media": sorted(k for k, v in index.media.items() if "script_note" in v),
    }


def check_notes(index, sources):
    actual = {k: m for k, m in index.media.items() if "script_note" in m}
    report = index.diagnostics.get("script_notes", {})
    if sorted(actual) != report.get("media", []):
        raise ValueError("脚本核对清单不符")
    if not actual:
        return
    used = {line for item in index.media.values() for line in item["lines"]}
    registered = {p for item in index.media.values() for p in item.get("assets", {}).values()}
    for token, item in actual.items():
        note = item["script_note"]
        proofs = note["scripts"]
        wanted = _candidate(item)
        if not wanted or not proofs or proofs.keys() != wanted - set(report["unlocated"]):
            raise ValueError(f"脚本核对的视角资源不符 {token}")
        for doc in proofs.values():
            if (
                type(doc["block"]) is not int
                or type(doc["object"]) is not int
                or not doc["cab"]
                or not re.fullmatch(r"[a-f0-9]{64}", doc["sha256"])
            ):
                raise ValueError("脚本核对缺少原始资源")
            masked = [
                [i, j]
                for i, g in enumerate(doc["sections"])
                for j, n in enumerate(g)
                if n.get("say") == ["_unpublished_"]
            ]
            if masked != doc.get("masked", []):
                raise ValueError("脚本未收录文字的地址不符")
        if "dialogue_gap" in item:
            kind = _shape(item, proofs)
            rows = kind and _partial_rows(item, proofs, kind, sources, _family(index))
            if not rows or note["kind"] != kind or note["rows"] != rows:
                raise ValueError(f"部分脚本与已收录原文不符 {token}")
            continue
        if registered.intersection(proofs) or note["kind"] != "unregistered" or set(note["rows"]) != {"F"}:
            raise ValueError("未登记脚本不能覆盖现有演出")
        (doc,) = proofs.values()
        expected = _unregistered_rows(item, doc, sources, used)
        if not expected or note["rows"]["F"] != expected:
            raise ValueError(f"未登记脚本与未定位原文不符 {token}")


def note_ids(item):
    return {v["line"] for route in item.get("script_note", {}).get("rows", {}).values() for v in route}


def excerpt(item, rows, side):
    """Only the documented route. Never fall back to its missing counterpart."""
    parts = []
    for entry in item["script_note"]["rows"].get(side, ()):
        row = rows[entry["line"]]
        display = {**row, "_address": tuple(entry["at"]), "_choice": None, "_depth": 0}
        if entry.get("speaker"):
            display.update(speaker=entry["speaker"], line_type="dialogue")
        if entry["role"] == "option":
            display.update(line_type="option", _choice=1)
        if entry["role"] == "narration":
            display.update(line_type="narration", speaker=None)
        parts.append(display)
    return parts


def explanation(note, side=None):
    kind = note["kind"]
    if kind == "unregistered":
        return "两个视角都配置了同一份脚本。另有一份同名异稿未被演出表引用，不能据此改写铃视角。"
    if kind == "literal":
        return "仅能核实中间一句旁白。前后两段是未关联正式原文的说明文字，已略去。"
    if kind == "name_slot":
        if side == "M":
            return "开场和问答有原文。末尾的确认与取消只写入选择结果。"
        return "铃视角开场引用了角色名，未找到可核实的开场台词。下方从提问开始。"
    if kind == "missing_asset":
        if side == "M":
            return "只找到哲视角的脚本。中间的转场旁白由该脚本直接引用。"
        return "未找到铃视角的脚本，无法核实这一视角的对白和顺序。"
    raise ValueError("未知的脚本核对类型")
