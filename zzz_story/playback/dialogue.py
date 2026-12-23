"""Follow GalGame and MainCityChat branches inside one verified performance."""

from __future__ import annotations

import re
from collections import Counter

from ..sources.city_ui import bind_ui, ui_positions
from ..sources.dialogue_nodes import scan_dialogues
from ..sources.gameplay import DataAssets
from ..sources.playback_resources import Resources
from ..sources.rescue_chat import rescue_path
from ..sources.transition_text import bind_transitions
from ..speakers import SpeakerIndex
from ..textmap import TextMap
from .ambient import connect_bubbles
from .chat_timelines import bind_chat_timelines, timeline_effects
from .city_games import game_labels, game_path, interaction_calls
from .city_tracking import tracked_ids
from .dialogue_graph import control_graph, reunions
from .dialogue_loops import Address
from .evidence import Evidence
from .gal_staging import entrances_at
from .legacy import legacy_tokens
from .level_dialogue import task_dialogue
from .loading import attach_sources, tip_positions
from .older_catalog import attach_speakers, check_catalog_variants, source_chapters
from .recovery import extend_media, recover, relocations, shared_rows
from .roles import project_roles
from .special_routes import project_special

_SIDES = {"M", "F"}
_KINDS = {"GalGame", "Chat"}


def _text_by_address(item: dict, rows: dict, side: str, path: str) -> dict:
    lookup = {}
    moved = item.get("relocated", {}).get(path, {})
    for key in item["lines"]:
        row = rows.get(key)
        if not row or row.get("selected_variant") not in (None, side):
            continue
        for occ in (row.get("perform") or {}).get("occurrences", ()):
            if occ["asset"] == path:
                address = (occ["section"], occ["node"])
                if change := moved.get(row["source_key"]):
                    if list(address) != change["from"] or change["option"] != occ["is_option"]:
                        raise ValueError("invalid_relocation")
                    address = tuple(change["to"])
                slot = address, row["source_key"], occ["is_option"]
                if slot in lookup and lookup[slot]["line_id"] != key:
                    raise ValueError("ambiguous_text")
                lookup[slot] = row
    return lookup


def script_reading(item: dict, rows: dict[str, dict], side: str) -> list[dict]:
    """Project text at actual node occurrences. Only the view gets choice annotations."""
    rows = project_special(item, rows)
    path = item["assets"][side]
    proof = item["dialogue"][path]
    nodes, links = control_graph(proof["sections"], side)
    stages = entrances_at(item, proof, nodes, links)
    tips = tip_positions(proof)
    interfaces = ui_positions(proof)
    timelines = timeline_effects(proof, links)
    if timelines and (
        item["kind"] != "Chat"
        or timelines.keys() & (tips.keys() | interfaces.keys())
        or any((s, n) in timelines for s, n, *_ in proof.get("city_marks", ()))
    ):
        raise ValueError("invalid_chat_timeline")
    tracking = {
        at: ids
        for at, node in nodes.items()
        if "track" in node and item["kind"] == "Chat" and (ids := tracked_ids(node, links[at], nodes))
    }
    joins, silent, partial, exits = reunions(
        nodes, links, annotations=tips.keys() | interfaces.keys() | tracking.keys() | timelines.keys()
    )
    lookup = _text_by_address(item, rows, side, path)
    ordered = []
    opening = []
    visited = set()
    menus = {node["return"] for node in nodes.values() if "return" in node}
    numbers = {}

    def emit(address: Address, key: str, depth: int, option: int | None = None):
        row = lookup.get((address, key, option is not None))
        if not row:
            raise ValueError("missing_text")
        ordered.append({**row, "_depth": depth, "_choice": option, "_address": address})
        if stage := stages.pop(address, None):
            ordered[-1]["_stage"] = stage
        if opening:
            ordered[-1]["_before"] = opening.copy()
            opening.clear()
        if actor := item.get("catalog_speakers", {}).get(row["line_id"], {}).get(side):
            if not row.get("speaker") and actor["at"] == list(address) and option is None:
                ordered[-1]["speaker"] = actor["name"]
        if address in menus and address not in numbers:
            numbers[address] = len(numbers) + 1
            ordered[-1]["_gates"] = [(depth, f"可重复提问 · 第 {numbers[address]} 组")]

    def gated_walk(child, end, depth, label_depth, label, *, mark_silent=False):
        # A branch may contain only a transition, message or return. Its label
        # must precede that note, even if it contributes no new dialogue line.
        start = len(ordered)
        previous = ordered[-1] if ordered else {}
        offset = len(previous.get("_after", ()))
        walk(child, end, depth)
        if len(previous.get("_after", ())) > offset:
            previous["_after"].insert(offset, (label_depth, label))
        elif len(ordered) > start:
            ordered[start].setdefault("_gates", []).insert(0, (label_depth, label))
        elif previous and mark_silent:
            previous.setdefault("_after", []).append((label_depth, label + "，本段没有后续对白"))
        elif previous and isinstance(label, dict) and "track" in label:
            # A branch that writes TrackQuest and then ends has no spoken reply.
            previous.setdefault("_after", []).append((label_depth, label))

    def choices(current: Address, stop: Address | None, depth: int) -> Address | None:
        node, children = nodes[current], links[current]
        join = joins[current] if len(children) > 1 else children[0]
        exit_child = exits.get(current) if join is None else None
        # Some city choices lead to a confirmation popup. Cancelling
        # it follows the other option exactly. Match actual targets
        # rather than duplicating the shared reply under both arms.
        if (
            len(children) == 2
            and "confirm" in nodes[children[0]]
            and links[children[0]][1] == children[1]
            and children[1] not in (join, (-1, -1))
            and children[1] not in silent
        ):
            popup, cancel = children
            accept = links[popup][0]
            if popup in visited:
                raise ValueError("crossing_branches")
            visited.add(popup)
            for number, branch, label in (
                (1, accept, "选项 1 确认后"),
                (2, cancel, "选项 2 或选项 1 取消确认后"),
            ):
                emit(current, node["options"][number - 1][0], depth, number)
                gated_walk(branch, join, depth + 1, depth + 1, label)
            return join
        groups = partial.get(current, ())
        for number, ((label, _), child) in enumerate(zip(node["options"], children), 1):
            emit(current, label, depth, number)
            if child == (-1, -1):
                ordered[-1]["_unbound"] = True
            branch_end = next((point for group, point in groups if number in group), join)
            if child == exit_child:
                branch_end = stop
            if child != branch_end:
                walk(child, branch_end, depth + 1)
        for choices, point in groups:
            end = next((target for group, target in groups if choices < group), join)
            label = "选项 " + "、".join(map(str, sorted(choices))) + " 的共同后续"
            gated_walk(point, end, depth + 1, depth + 1, label)
        return stop if exit_child is not None else join

    def interaction(current: Address, stop: Address | None, depth: int) -> Address | None:
        node, children = nodes[current], links[current]
        # Keep prompts as stage directions, not additional source
        # dialogue. Do not guess which UI outcome means success.
        labels = ("确认后", "取消后") if "confirm" in node else ("界面分支 1", "界面分支 2")
        if "track" in node:
            labels = tuple(f"任务追踪分支 {j + 1}" for j in range(len(children)))
            if ids := tracking.get(current):
                labels = tuple({"track": key, "number": j} for j, key in enumerate(ids, 1))
        if "message" in node:
            if not ordered or ordered[-1]["_address"][0] != current[0]:
                raise ValueError("missing_message_anchor")
            ordered[-1].setdefault("_after", []).append((depth, {"message": node["message"][0]}))
        outcomes = ()
        if action := interfaces.get(current):
            notes = ordered[-1].setdefault("_after", []) if ordered else opening
            notes.append((depth, {"city_ui": action}))
            if outcomes := game_labels(proof, action):
                labels = outcomes
        join = joins[current] if len(children) > 1 else stop
        for label, child in zip(labels, children):
            if len(children) == 1 and "track" not in node:
                label = "查看短信后" if "message" in node else "界面操作后"
            gated_walk(child, join, depth + 1, depth, label, mark_silent=bool(outcomes))
        return join

    def walk(current: Address | None, stop: Address | None, depth: int):
        if depth > 32:
            raise ValueError("deep_nesting")
        while current != stop:
            if (tail := item.get("special_missing_tail")) and current == (0, tail["node"]):
                return
            if current in silent:
                return
            if current is None or current in visited:
                # Overlapping arms cannot be represented by nested quotations.
                raise ValueError("crossing_branches")
            visited.add(current)
            node = nodes[current]
            children = links[current]
            if "return" in node or "boundary" in node:
                if not ordered or ("return" in node and node["return"] not in numbers):
                    raise ValueError("unknown_target")
                label = node.get("boundary")
                if not label:
                    label = f"返回第 {numbers[node['return']]} 组开头"
                ordered[-1].setdefault("_after", []).append((depth, label))
                return
            if timeline := timelines.get(current):
                # The player can already be in the animation before the first line.
                notes = ordered[-1].setdefault("_after", []) if ordered else opening
                notes.append((depth, {"timeline": timeline}))
            elif tip := tips.get(current):
                if not ordered:
                    raise ValueError("missing_transition_anchor")
                note = {"loading": tip}
                if rows.get(tip.get("lines", {}).get(side), {}).get("_focus"):
                    note["_focus"] = True
                ordered[-1].setdefault("_after", []).append((depth, note))
            else:
                for key in node.get("say", ()):
                    emit(current, key, depth)
            if "options" in node:
                current = choices(current, stop, depth)
            elif node.keys() & {"confirm", "ui", "message", "track"}:
                current = interaction(current, stop, depth)
            else:
                current = children[0] if children else None

    walk((0, 0), None, 0)
    project_roles(item.get("kind"), path, ordered)
    return ordered


def validate_dialogue(item: dict, rows: dict[str, dict]) -> None:
    assets = item.get("assets", {})
    scripts = item["dialogue"]
    if (
        item["kind"] not in _KINDS
        or assets.keys() != _SIDES
        or not all(assets.values())
        or not isinstance(scripts, dict)
        or set(assets.values()) != scripts.keys()
    ):
        raise ValueError("invalid_binding")
    for data in scripts.values():
        if (
            not isinstance(data, dict)
            or "sections" not in data
            or type(data.get("block")) is not int
            or type(data.get("object")) is not int
            or not isinstance(data.get("cab"), str)
            or not data["cab"]
            or not isinstance(data.get("sha256"), str)
            or not re.fullmatch("[a-f0-9]{64}", data["sha256"])
        ):
            raise ValueError("invalid_source")
    if "relocated" in item and item["relocated"] != relocations(item, rows):
        raise ValueError("invalid_relocation")
    check_catalog_variants(item, rows)
    covered = {r["line_id"] for side in ("M", "F") for r in script_reading(item, rows, side)}
    if not covered or covered != set(item["lines"]):
        raise ValueError("unreachable_text")


def _validated(item: dict, proof: dict, rows: dict) -> dict:
    candidate = {**item, "dialogue": proof}
    try:
        validate_dialogue(candidate, rows)
    except ValueError as exc:
        if str(exc) != "missing_text" or not (changes := relocations(candidate, rows)):
            raise
        candidate["relocated"] = changes
        validate_dialogue(candidate, rows)
    return candidate


def _with_optional_loading(item, proof, rows):
    """Retry a readable route without annotations, never strip a pending script.

    A missing shared option can prevent the initial projection. On recovery
    the complete script, including its original exit request, must be tried
    again. Only the successful candidate owns the fallback copy.
    """
    try:
        return _validated(item, proof, rows)
    except ValueError:
        if not any("loading" in script for script in proof.values()):
            raise
    plain = {p: {k: v for k, v in s.items() if k != "loading"} for p, s in proof.items()}
    return _validated(item, plain, rows)


def _shared_chats(candidates: list, speakers, text, rows: dict, known: set[str], offset: int) -> list[dict]:
    """Require complete routes for each participant before sharing a text identity."""
    proposals = []
    for item, proof in candidates:
        additions = recover(item, proof, known, speakers, text, offset, shared=True)
        if not additions:
            continue
        bound = {k: rows[k] for k in item["lines"]}
        bound.update((r["line_id"], r) for r in additions)
        try:
            validated = _with_optional_loading(extend_media(item, additions), proof, bound)
        except ValueError:
            continue
        proposals.append((item, validated["dialogue"], additions))
    shared = shared_rows([(m, new) for m, _, new in proposals], offset)
    # Restrict the final script bindings to the accepted participants and
    # validate again against their combined, de-duplicated occurrences.
    rows.update((r["line_id"], r) for r in shared)
    for item, proof, additions in proposals:
        ids = {r["line_id"] for r in additions}
        candidate = extend_media(item, [r for r in shared if r["line_id"] in ids])
        item.update(_validated(candidate, proof, rows))
        del item["dialogue_gap"]
    return shared


def _append_validated(candidates, speakers, text, rows, known, offset, *, rescue=False, game=False):
    """Append only after earlier published recovery passes, regardless of chapter."""
    accepted = []
    for item, proof in candidates:
        additions = recover(item, proof, known, speakers, text, offset + len(accepted), rescue=rescue, game=game)
        if not additions:
            continue
        bound = {k: rows[k] for k in item["lines"]}
        bound.update((r["line_id"], r) for r in additions)
        try:
            candidate = _with_optional_loading(extend_media(item, additions), proof, bound)
        except ValueError:
            continue
        if game:
            candidate["dialogue"] = {
                path: {**entry, "game_changes": entry["city_marks"]} for path, entry in candidate["dialogue"].items()
            }
        item.update(candidate)
        del item["dialogue_gap"]
        known.update(r["source_key"] for r in additions)
        accepted.extend(additions)
    return accepted


def rescue_calls(index):
    candidates = {token for token, item in index.media.items() if rescue_path(item)}
    if not candidates:
        return set()
    return {
        cue["media"]
        for cue in task_dialogue(index, list(index.steps))
        if "macro" in cue and cue["media"] in candidates
    }


def connect_dialogues(
    index: Evidence,
    resources: Resources,
    story: list[dict],
    extra: list[dict],
    *,
    speakers: SpeakerIndex | None = None,
    text: TextMap | None = None,
    data: DataAssets | None = None,
    message_items=None,
) -> dict:
    legacy = set()
    if speakers is not None and text is not None:
        legacy = legacy_tokens(index.legacy)
        legacy.update(e["media"] for episode in index.episodes.values() for e in episode["entries"] if e["media"])
    rescue = rescue_calls(index) if legacy else set()
    items = [
        m
        for m in index.media.values()
        if m["kind"] in _KINDS
        and (
            m["lines"]
            or m["id"] in rescue
            or (m["kind"] == "GalGame" and m["id"] in legacy and speakers is not None)
        )
    ]
    wanted = {p for m in items for p in m["assets"].values() if p and p.endswith(".asset")}
    bubbles = [m for m in index.media.values() if m["kind"] == "Bubble" and source_chapters(m) and m["lines"]]
    bubble_paths = {p for m in bubbles for p in m["assets"].values() if p and p.endswith(".asset")} - wanted
    scripts, report = scan_dialogues(resources, wanted | bubble_paths, bubble_paths, text)
    eligible_chats = {
        p for m in items if m["kind"] == "Chat" and source_chapters(m) for p in m["assets"].values() if p
    }
    if timelines := bind_chat_timelines(scripts, eligible_chats, resources):
        report["city_timelines"] = timelines
    if ui := bind_ui(
        scripts, data if data and index.legacy else None, text, eligible_chats, message_items=message_items
    ):
        report["city_ui"] = ui
    if transitions := bind_transitions(scripts, data if data and index.legacy else None, text, eligible_chats):
        report["loading"] = transitions
        attach_sources(scripts, story)
    rows = {r["line_id"]: r for collection in (story, extra) for r in collection}
    if bubbles:
        report["timed_bubbles"] = connect_bubbles(
            bubbles, {p: scripts[p] for p in bubble_paths & scripts.keys()}, rows
        )
    known = {r["source_key"] for r in rows.values()}
    owners = Counter(p for m in index.media.values() for p in set(m.get("assets", {}).values()) if p)
    recovered = []
    pending = []
    variants = []
    encounters = []
    games = []
    # Append city recoveries after the already published GalGame suffix.
    for item in sorted(items, key=lambda m: m["kind"] == "Chat"):
        paths = sorted(set(item["assets"].values()) & scripts.keys())
        proof = {path: scripts[path] for path in paths}
        additions = []
        eligible = (
            speakers is not None
            and text is not None
            and (item["id"] in legacy or (item["kind"] == "Chat" and item.get("registry_only") and index.legacy))
            and all(owners[p] == 1 for p in paths)
        )
        if eligible:
            if item["id"] in rescue and not item["lines"]:
                item["dialogue_gap"] = "missing_text"
                encounters.append((item, proof))
                continue
            additions = recover(item, proof, known, speakers, text, len(extra))
        candidate = extend_media(item, additions) if additions else item
        if additions:
            rows.update((r["line_id"], r) for r in additions)
        try:
            candidate = _with_optional_loading(candidate, proof, rows)
        except ValueError as exc:
            for row in additions:
                del rows[row["line_id"]]
            item["dialogue_gap"] = str(exc)
            if (
                str(exc) == "missing_text"
                and index.legacy
                and speakers is not None
                and text is not None
                and (path := game_path(item))
                and owners[path] == 1
            ):
                games.append((item, proof))
            if eligible and item["kind"] == "Chat" and str(exc) == "missing_text":
                pending.append((item, proof))
            if (
                str(exc) == "missing_text"
                and item.get("catalog_chapter")
                and item["kind"] == "GalGame"
                and speakers is not None
                and text is not None
                and len(paths) == 2
                and all(owners[p] == 1 for p in paths)
            ):
                variants.append((item, proof))
            continue
        if additions:
            extra.extend(additions)
            known.update(r["source_key"] for r in additions)
            recovered.extend(r["line_id"] for r in additions)
        item.update(candidate)
        attach_speakers(item, rows, text)
    shared = _shared_chats(pending, speakers, text, rows, known, len(extra))
    extra.extend(shared)
    recovered.extend(r["line_id"] for r in shared)
    known.update(r["source_key"] for r in shared)
    paired = _append_validated(variants, speakers, text, rows, known, len(extra))
    extra.extend(paired)
    recovered.extend(r["line_id"] for r in paired)
    additions = _append_validated(encounters, speakers, text, rows, known, len(extra), rescue=True)
    extra.extend(additions)
    recovered.extend(r["line_id"] for r in additions)
    if games:
        called = interaction_calls(index)
        games = [pair for pair in games if pair[0]["id"] in called]
        prompts = _append_validated(games, speakers, text, rows, known, len(extra), game=True)
        extra.extend(prompts)
        recovered.extend(r["line_id"] for r in prompts)
    skipped = Counter(item["dialogue_gap"] for item in items if "dialogue_gap" in item)
    index.diagnostics["dialogue"] = {
        **report,
        "eligible_media": len(items),
        "unprojected_media": dict(skipped),
        "recovered": recovered,
        "relocated_media": sum("relocated" in item for item in items),
    }
    # Some OVA scripts borrow main-story choices. Preserve the UI and timeline
    # evidence collected here for the later, tape-specific second-side pass.
    return {
        p: scripts[p]
        for item in items
        if item.get("dialogue_gap") == "missing_text" and item.get("registry_only")
        for p in item["assets"].values()
        if p in scripts and "/Special" in p
    }


def dialogue_counts(index: Evidence) -> dict:
    projected = [m for m in index.media.values() if "dialogue" in m]
    paths = {p: d for m in projected for p, d in m["dialogue"].items()}
    choices = [n["options"] for d in paths.values() for group in d["sections"] for n in group if "options" in n]
    return {
        "dialogue_media": len(projected),
        "dialogue_lines": len({line for m in projected for line in m["lines"]}),
        "dialogue_assets": len(paths),
        "dialogue_choices": len(choices),
        "dialogue_distinct_targets": sum(len({tuple(v[1]) for v in choice}) > 1 for choice in choices),
    }
