"""What a city dialogue actually does, distinct from the event that opened it."""

from __future__ import annotations

import re
from collections import Counter, defaultdict

from ..sources.city_ui import ui_positions
from ..sources.playback_tables import Condition
from .chat_timelines import timeline_effects
from .city_games import game_path, result_writes
from .city_repairs import repair_pairs
from .city_tracking import tracking_branches, tracking_target
from .dialogue_graph import control_graph, reverse_order
from .legacy_journey import reward_step
from .older_catalog import source_chapters
from .outcomes import choice_text, choices_for_nodes

_SIDES = ("M", "F")
_CHOICE_KEYS = {
    "TalkChoosen", "TalkChoosen1", "TalkChoosen2", "TalkChoosen3", "IsAccept",
    "TimeGroup", "dialogwait", "EnterHallGame", "EnterMainQuest", "EnterHollowQuest",
}


def _is_positive(value):
    return type(value) is int and value > 0


def check_interfaces(index, tables):
    """Verify table identities even when an action is not shared by both routes."""
    sources = index.diagnostics.get("dialogue", {}).get("city_ui", {})
    assets = index.diagnostics.get("data", {}).get("tables", {})
    seen = {}
    text = {}
    for item in index.media.values():
        for proof in item.get("dialogue", {}).values():
            if "city_ui" not in proof:
                continue
            if item["kind"] != "Chat" or not source_chapters(item) or not index.legacy:
                raise ValueError("界面操作缺少主城演出")
            for action in ui_positions(proof).values():
                kind = action["kind"]
                if kind == "journey":
                    continue
                key = kind, action[kind]
                value = action.get({"game": "config", "post": "article", "item": "attachment"}[kind])
                if seen.setdefault(key, value) != value:
                    raise ValueError("主城界面配置相互矛盾")
                if value is None:
                    continue
                table = {"game": "MainCityGameConfig", "post": "InterknotConfig", "item": "Item"}[kind]
                meta = sources.get(table, {})
                source = meta.get("source")
                if (
                    meta.get("status") != "checked"
                    or not source
                    or assets.get(table) != source
                    or not source.get("block")
                    or not source.get("cab")
                    or not re.fullmatch("[0-9a-f]{64}", source.get("sha256", ""))
                ):
                    raise ValueError("主城界面配置缺少资源出处")
                if kind == "game":
                    if value.keys() != {"type", "level"} or not all(map(_is_positive, value.values())):
                        raise ValueError("主城玩法配置无效")
                    continue
                if kind == "item":
                    stem = f"MessageItem_{action['item']}_"
                    if set(value) != {"keys", "title", "body"} or value["keys"] != {
                        "title": stem + "title",
                        "body": stem + "detail",
                    }:
                        raise ValueError("主城附件与物品编号不符")
                for field in ("title", "body") if kind == "item" else ("author", "title", "body"):
                    name = value["keys"][field]
                    raw = value[field]
                    if (
                        not isinstance(name, str)
                        or not name
                        or not isinstance(raw, str)
                        or not raw.strip()
                        or text.setdefault(name, raw) != raw
                    ):
                        raise ValueError("主城附件或绳网帖子原文无效")
                if "condition" in value:
                    test = value["condition"]
                    if not _is_positive(test["id"]) or not _is_positive(test["quest"]):
                        raise ValueError("绳网帖子条件无效")
                    expected = Condition(3014, f"ID:{test['quest']}|State:3")
                    if tables.conditions.setdefault(test["id"], expected) != expected:
                        raise ValueError("绳网帖子与任务条件矛盾")


def _games_and_rewards(proof: dict, side: str) -> dict:
    nodes, edges = control_graph(proof["sections"], side)
    active = set(reverse_order(edges))
    found = defaultdict(list)
    for addr, row in ui_positions(proof).items():
        if addr not in active:
            continue
        if row["kind"] == "journey":
            key = ("journey", row["start"], row["end"])
        elif row["kind"] == "game" and "config" in row:
            # Neither the NPC tag nor a generic UI branch is sufficient.
            outcomes = [nodes[c].get("set", {}).get("GameCompleted") for c in edges[addr]]
            if sorted(v for v in outcomes if v is not None) != [0, 1]:
                continue
            key = ("game", row["game"], row["npc"], row["store"])
        else:
            continue
        found[key].append(list(addr))
    return found


def _reward_candidate(index, reward: dict, keys: set[int]) -> tuple[int, dict] | None:
    """Parent-level evidence only suggests the end of the last commission chain."""
    via = index.steps[reward["via"]]
    if reward["via"] not in keys:
        return None
    if exact := reward_step(index, reward):
        if exact not in keys:
            return None
        key, scope = exact, "step"
    else:
        if reward["quest"] in index.steps or reward["quest"] != via["parent"]:
            return None
        tail = [v for v in index.steps.values() if v["chain"] == via["chain"] and v["offset"] >= via["offset"]]
        if not tail or any(v["id"] not in keys or v["parent"] != via["parent"] for v in tail):
            return None
        end = max(tail, key=lambda v: v["offset"])
        if not end["open_end"] or end["id"] == via["id"]:
            return None
        key, scope = end["id"], "parent"
    matches = [r for t, r in index.legacy.items() if t.startswith("object:") and key in r.get("sole", ())]
    if len(matches) != 1:
        return None
    obj = matches[0]
    return key, {
        "action": "journey",
        "value": reward["end"],
        "scope": scope,
        **reward,
        "target": int(obj["id"].split(":")[1]),
        "position": obj["position"],
        "alternate": obj["alternate"],
    }


def interface_candidates(index, item, reward: dict | None, keys: set[int]) -> dict[int, list]:
    """Retain only identical typed requests actually reachable on both protagonists."""
    proofs = {side: item["dialogue"][item["assets"][side]] for side in _SIDES}
    if not all("city_ui" in proof for proof in proofs.values()):
        return {}
    actions = {side: _games_and_rewards(p, side) for side, p in proofs.items()}
    found = defaultdict(list)
    for spec in sorted(actions["M"].keys() & actions["F"].keys()):
        nodes = {side: actions[side][spec] for side in _SIDES}
        answers = {side: choices_for_nodes(proofs[side], side, nodes[side]) for side in _SIDES}
        if not all(answers.values()):
            continue
        paths = {"nodes": nodes, "conditional": [s for s, v in answers.items() if v != ((),)]}
        if spec[0] == "journey":
            if not reward or spec[1:] != (reward["start"], reward["end"]):
                continue
            if match := _reward_candidate(index, reward, keys):
                key, mark = match
                found[key].append({**mark, **paths})
        else:
            _, game, npc, store = spec
            if not (obj := index.legacy.get(f"object:{npc}")):
                continue
            candidates = sorted(keys.intersection(obj["owners"]))
            if not candidates or len({index.steps[k]["parent"] for k in candidates}) != 1:
                continue
            for key in candidates:
                found[key].append(
                    {
                        "action": "game",
                        "value": game,
                        "npc": npc,
                        "store": store,
                        "position": obj["position"],
                        "candidates": candidates,
                        **paths,
                    }
                )
    return dict(found)


def _effects(proof: dict, side: str):
    """Expose reachable writes and calls. No inferred caller, branch success or chronology."""
    exits = {(s, n): value for s, n, op, value in proof.get("city_marks", ()) if op == "exit"}
    if (
        not exits
        and not proof.get("city_ui")
        and not proof.get("timeline_calls")
        and not any(n.keys() & {"message", "track", "set"} for group in proof["sections"] for n in group)
    ):
        return
    interfaces = ui_positions(proof)
    nodes, edges = control_graph(proof["sections"], side)
    active = set(reverse_order(edges))
    timelines = timeline_effects(proof, edges)
    # A completion message can precede the result write. Preserve its actual
    # address and avoid presenting the delayed value as an unrelated event.
    by_game = {}
    game_writes = set()
    for addr, action in interfaces.items():
        if addr not in active or action["kind"] != "game":
            continue
        writes = result_writes(proof, action) or [
            (*child, nodes[child]["set"]["GameCompleted"])
            for child in edges[addr]
            if "GameCompleted" in nodes[child].get("set", {})
        ]
        by_game[addr] = [{"at": [s, n], "value": v} for s, n, v in writes]
        # Retain the separate action at a later node, with its branch path.
        game_writes.update(edges[addr])
    for addr in sorted(active):
        node = nodes[addr]
        if addr in timelines:
            yield timelines[addr]
        if addr in exits:
            yield {"at": list(addr), "kind": "exit", "transition": exits[addr]}
        if addr in interfaces:
            effect = interfaces[addr].copy()
            if outcomes := by_game.get(addr):
                effect["writes"] = outcomes
            yield effect
        if "message" in node:
            yield {"at": list(addr), "kind": "message", "group": node["message"][0]}
        if "track" in node:
            menu = {"at": list(addr), "kind": "track", "branches": node["track"]}
            if targets := tracking_branches(proof, addr, nodes, edges, exits):
                menu["targets"] = targets
            yield menu
        for name, value in node.get("set", {}).items():
            if name != "GameCompleted" or addr not in game_writes:
                yield {"at": list(addr), "kind": "write", "name": name, "value": value}


def actions_for(item: dict, side: str, rows: dict | None = None):
    if item.get("kind") != "Chat" or not item.get("dialogue"):
        return
    path = item["assets"][side]
    proof = item["dialogue"][path]
    for event in _effects(proof, side):
        answer = choices_for_nodes(proof, side, [event["at"]])
        row = {"side": side, "asset": path, **event, "conditional": None if answer is None else answer != ((),)}
        if answer and row["conditional"]:
            row["paths"] = [[{"at": list(at), "branch": pos} for at, pos in alternative] for alternative in answer]
            if rows is not None:
                row["when"] = choice_text(item, rows, side, answer)
                if event["kind"] == "exit":
                    other = choices_for_nodes(proof, side, [event["at"]], avoid=True)
                    if other and other != ((),):
                        row["otherwise"] = choice_text(item, rows, side, other)
        yield row


def reading_decision(item, side, cue=None):
    """Project one binary choice, optionally followed by a separate confirmation.

    Prove both arms independently. An exit request may precede the local
    write in the script. Neither action names the next scene in the book.
    """
    if not side or item.get("kind") != "Chat" or not item.get("dialogue"):
        return None
    proof = item["dialogue"][item["assets"][side]]
    effects = list(_effects(proof, side))
    exits = [e for e in effects if e["kind"] == "exit"]
    writes = [e for e in effects if e["kind"] == "write"]
    if len(exits) > 1 or (not exits and not writes) or any(e["name"] not in _CHOICE_KEYS for e in writes):
        return None
    yes, no = exits.copy(), []
    if writes:
        if (len(writes) != 2 or len({e["name"] for e in writes}) != 1
                or not all(type(e["value"]) is int for e in writes)
                or {e["value"] for e in writes} != {0, 1}):
            return None
        for event in writes:
            (yes if event["value"] else no).append(event)
    to = choices_for_nodes(proof, side, [yes[0]["at"]])
    if not to or len(to) != 1 or len(to[0]) not in (1, 2):
        return None
    path, = to
    nodes, links = control_graph(proof["sections"], side)
    kinds = tuple(next(iter(nodes[at])) for at, _ in path)
    if (kinds not in (("options",), ("confirm",), ("options", "confirm"))
            or any(len(links[at]) != 2 for at, _ in path)
            or any(branch for (at, branch), kind in zip(path, kinds) if kind == "confirm")):
        return None
    # Each alternative first deviates at one fork. Sort by the branch at
    # that fork, since option two can also be the one that opens a prompt.
    other = tuple(sorted((*path[:j], (at, 1 - branch)) for j, (at, branch) in enumerate(path)))
    if (choices_for_nodes(proof, side, [yes[0]["at"]], avoid=True) != other
            or any(choices_for_nodes(proof, side, [e["at"]]) != to for e in yes[1:])
            or any(choices_for_nodes(proof, side, [e["at"]]) != other for e in no)):
        return None
    # reverse_order is successor-first. Only compare nodes on the same arm.
    order = {at: n for n, at in enumerate(reverse_order(links))}
    yes.sort(key=lambda e: -order[tuple(e["at"])])
    result = dict(selected=yes, alternative=no, next_call_verified=False)
    if cue and (test := cue.get("choice") or cue.get("macro", {}).get("choice")):
        if (len(yes) == len(no) == 1 and writes and writes[0]["name"] == test["key"]
                and cue.get("tokens", [cue.get("media")]) == [item["id"]]):
            result["level_check"] = dict(area=cue["area"], source=cue["node"], **test)
    for (at, branch), kind in zip(path, kinds):
        if kind == "confirm":
            result["confirm"] = list(at)
        else:
            result["option"] = dict(at=list(at), choice=branch + 1, source_key=nodes[at]["options"][branch][0])
            if links[at][1 - branch][0] < 0:
                result["alternative_unbound"] = True
    return result


def effect_rows(index, chapters: set[str], routes: dict, quests: dict | None = None):
    targets = {}
    pairs = repair_pairs(index.media)
    for token, item in index.media.items():
        if item.get("special_tape"):
            continue
        owners = sorted(source_chapters(item))
        origin = {}
        if (path := game_path(item)) and item.get("recovered"):
            origin = {"shared_text_chapters": owners, "context_only": True}
            owners = [path.rsplit("/", 1)[-1].split("_")[2]]
        if chapters.isdisjoint(owners):
            continue
        for side, rows in routes.items():
            for effect in actions_for(item, side, rows):
                if effect["kind"] == "game" and token in pairs:
                    effect["repair"] = pairs[token]
                if quests is not None and "targets" in effect:
                    for target in effect["targets"]:
                        key = target["quest"]
                        if key not in targets:
                            targets[key] = tracking_target(index, quests, key)
                        target.update(targets[key])
                yield {"chapters": owners, "media": token, **origin, **effect}


def effect_counts(rows: list[dict]) -> dict:
    return {
        "media": len({r["media"] for r in rows}),
        "actions": dict(Counter(r["kind"] for r in rows)),
        "posts": len({r["post"] for r in rows if "article" in r}),
        "items": len({r["item"] for r in rows if "attachment" in r}),
        "games": len({r["game"] for r in rows if "config" in r}),
        "conditional": sum(r["conditional"] is True for r in rows),
    }


def timeline_counts(rows: list[dict]) -> dict:
    cues = [v for v in rows if v["kind"] == "timeline"]
    return {
        "media": len({v["media"] for v in cues}),
        "assets": len({v["asset"] for v in cues}),
        "verified_keys": sorted({v["timeline_key"] for v in cues if "binding" in v}),
        "plays": sum(v["op"] == "play" for v in cues),
        "stops": sum(v["op"] == "stop" for v in cues),
        "paired_stops": sum("play_at" in v for v in cues),
        "conditional_plays": sum(v["op"] == "play" and v["conditional"] is True for v in cues),
        "wait_for_finish": sum(v["op"] == "play" and v["wait"] for v in cues),
        "unresolved": sorted({v["timeline_key"] for v in cues if "binding" not in v}),
    }


def timeline_audit(index):
    return timeline_counts(
        [
            {"media": token, **event}
            for token, item in index.media.items()
            if any("timeline_calls" in p for p in item.get("dialogue", {}).values())
            for side in _SIDES
            for event in actions_for(item, side)
            if event["kind"] == "timeline"
        ]
    )
