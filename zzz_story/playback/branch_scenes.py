"""Independent city scene matches for steps outside the chosen reading."""

from __future__ import annotations

from collections import defaultdict

from ..story.routes import select_route
from . import branch_promotion
from .branch_outpost import outpost_order, outpost_sources
from .city_cast import _pair, _speaker
from .city_effects import actions_for
from .city_goals import matches_objective
from .city_route import require, sibling_targets
from .city_travel import _adjacent
from .dialogue_graph import control_graph, reunions, reverse_order
from .legacy_city import _resolve
from .legacy_letters import OUTPOST
from .message_threads import MESSAGES
from .reading_sources import source_scene


def shared_object_clues(index, tasks, keys, quests, routes):
    """An object used on two equivalent paths cannot identify a unique caller.

    Retain it only as a comparison when the entire, exclusive owner set,
    registered scene, on-screen actor and first spoken line all agree.
    """
    candidates = defaultdict(list)
    for item in index.media.values():
        assets = item.get("assets", {})
        if (
            item.get("kind") != "Chat" or item.get("registry_only") is not True
            or item.get("binding") != "perform_asset" or len(item.get("scenes", ())) != 1
            or item["scenes"][0]["family"] != "MainChat"
            or assets.keys() != {"F", "M"} or assets["F"] != assets["M"]
        ):
            continue
        proof = item.get("dialogue", {}).get(assets["F"], {})
        marks = proof.get("city_marks", ())
        if len(marks) < 3 or proof["sections"][0][:2] != [{"say": []}, {"say": []}]:
            continue
        tag = marks[0][3]
        if marks[:3] == [[0, 0, "enter", tag], [0, 1, "look", tag], [0, 2, "speaker", tag]]:
            candidates[tag].append(item)
    for tag, items in candidates.items():
        obj = index.legacy.get(f"object:{tag}", {})
        owners = obj.get("owners", ())
        if len(items) != 1 or len(owners) != 2 or len(matches := keys.intersection(owners)) != 1:
            continue
        key, = matches
        peers = set(owners) - {key}
        if len(peers) != 1 or not peers <= index.steps.keys() or not set(owners) <= quests.keys():
            continue
        peer, = peers
        item, = items
        step, other = index.steps[key], index.steps[peer]
        targets = step.get("city_objective", {}).get("objects", ())
        if (
            not step.get("parent") or not other.get("parent") or step["parent"] == other["parent"]
            or len(targets) != 1 or targets[0]["tag"] != tag or not obj.get("position")
            or targets[0]["position"] != obj["position"] or tasks[key].get("context_evidence")
            or step.get("city_targets") != [tag] or other.get("city_targets") != [tag]
            or any(not quests[key].get(f) or quests[key][f] != quests[peer].get(f) for f in ("name_key", "target"))
            or tasks[key]["chapter"] != item["scenes"][0]["chapter"]
        ):
            continue
        speech = _speaker(item, routes["F"], "F", 2)
        if (
            not speech or speech != _speaker(item, routes["M"], "M", 2)
            or speech["speaker"] != tag or speech["name"] != targets[0].get("name")
        ):
            continue
        yield key, dict(
            media=item["id"], target_values=[tag],
            actions=[dict(action="shared_actor", value=tag, position=obj["position"], speech=speech,
                          peer=peer, next=_adjacent(index.steps, key), peer_next=_adjacent(index.steps, peer),
                          nodes=[[0, 0], [0, 1], [0, 2]])],
        )


def _two_actors(item):
    """Both scripts start with a guest, then the player's sibling answers."""
    if (
        item.get("kind") != "Chat" or not item.get("registry_only") or not item.get("dialogue")
        or item.get("binding") != "perform_asset" or len(item.get("scenes", ())) != 1
        or item["scenes"][0]["family"] != "MainChat" or len(set(item["assets"].values())) != 2
    ):
        return None
    actors = {}
    for side in ("M", "F"):
        script = item["dialogue"][item["assets"][side]]
        marks = script.get("city_marks", ())
        if len(marks) < 5 or script["sections"][0][:2] != [{"say": []}, {"say": []}]:
            return None
        guest, sibling = marks[0][3], marks[1][3]
        if guest == sibling or marks[:5] != [
            [0, 0, "enter", guest], [0, 0, "enter", sibling], [0, 1, "look", guest],
            [0, 2, "speaker", guest], [0, 3, "speaker", sibling],
        ]:
            return None
        actors[side] = guest, sibling
    if actors["M"][0] != actors["F"][0] or actors["M"][1] == actors["F"][1]:
        return None
    return actors


def _family_candidates(index):
    candidates = defaultdict(list)
    for item in index.media.values():
        if not (actors := _two_actors(item)):
            continue
        chapter = item["scenes"][0]["chapter"]
        resolved = {_resolve(index.legacy, "enter", actor, chapter) for guest, actor in actors.values()}
        if len(resolved) != 1 or None in resolved:
            continue
        (key, position), = resolved
        if key not in index.steps or index.steps[key].get("city_clues"):
            continue
        candidates[key].append((item, position, actors))
    for key, scenes in candidates.items():
        if len(scenes) != 1:
            continue
        item, position, actors = scenes[0]
        targets = index.steps[key].get("city_targets", ())
        objects = sibling_targets(index, index.steps[key].get("city_objective", {}).get("objects", ()))
        if not objects or sorted(targets) != sorted(s for g, s in actors.values()):
            continue
        yield key, item, actors, objects, position


def family_clues(index, routes):
    for key, item, actors, objects, position in _family_candidates(index):
        if routes.keys() != {"M", "F"}:
            continue
        roles = {}
        for side, (guest, sibling) in actors.items():
            first = _speaker(item, routes[side], side, 2)
            reply = _speaker(item, routes[side], side, 3)
            obj = objects[side]
            if (
                not first or not reply or not position or obj["position"] != position
                or first["speaker"] != guest or reply["speaker"] != sibling or obj["tag"] != sibling
                or obj["name"] != reply["name"]
            ):
                break
            roles[side] = dict(first=first, reply=reply)
        if (
            len(roles) == 2 and roles["M"]["first"] == roles["F"]["first"]
            and all(roles["M"]["reply"][k] != roles["F"]["reply"][k] for k in ("source_key", "name_key"))
        ):
            yield key, dict(
                media=item["id"], target_values=sorted(index.steps[key]["city_targets"]),
                actions=[dict(action="guest_and_sibling", roles=roles, position=position,
                              nodes=[[0, 0], [0, 1], [0, 2], [0, 3]])],
            )


def _followup(index, key):
    following = _adjacent(index.steps, key)
    if following:
        clues = index.steps[following].get("city_clues", ())
        if len(clues) == 1 and [a["action"] for a in clues[0]["actions"]] == ["tagged_family"]:
            return following, clues[0]
    return None, None


def family_sources(index, *, quest=None, token=None):
    """Collect raw rows for both viewpoints. The addresses and cast are checked after reading them."""
    if promotion := branch_promotion.sources(index, quest, token):
        return promotion
    season = index.diagnostics.get("season_one", {})
    if season.get("status") != "checked" or not season.get("entries"):
        return ()
    if quest is not None and index.steps.get(quest, {}).get("parent") not in season["entries"]:
        return ()
    if token and not index.media.get(token, {}).get("registry_only"):
        return ()
    for key, item, *_ in _family_candidates(index):
        other, clue = _followup(index, key)
        if clue:
            pair = (item["id"], clue["media"])
            if (quest is not None and quest in (key, other)) or token in pair:
                return pair
    return ()


def _conversation(item, rows, side, cast):
    """Check every spoken occurrence, including replies exclusive to one choice."""
    proof = item["dialogue"][item["assets"][side]]
    nodes, links = control_graph(proof["sections"], side)
    spoken = {}
    for s, n in reverse_order(links):
        node = nodes[s, n]
        if not node.keys() <= {"say", "options", "jump"}:
            return None
        if node.get("say"):
            line = _speaker(item, rows, side, n, section=s)
            if not line or cast.get(line["speaker"]) != line["name"]:
                return None
            spoken[s, n] = line["speaker"]
    return spoken, links, reunions(nodes, links)[0]


def _answer_joins(spoken, links, joins):
    """Two distinct answers reunite at a spoken line. A later pair shares its only reply."""
    if len(joins) != 2:
        return None
    ask, react = (p for p in reversed(reverse_order(links)) if p in joins)
    answer, ending = joins[ask], joins[react]
    if (len(links[ask]) != 2 or len(set(links[ask])) != 2 or not set(links[ask]) <= spoken.keys()
            or answer not in spoken or answer in links[ask] or links[answer] != [react]
            or ending not in spoken or links[react] != [ending, ending] or links[ending]):
        return None
    return [list(answer), list(ending)]


def family_order(index, quests, key, match, routes):
    """Adjacent objectives and two independent scenes, never a script-to-script call."""
    other, clue = _followup(index, key)
    season = index.diagnostics.get("season_one", {})
    if (not clue or season.get("status") != "checked" or index.steps[key]["parent"] not in season["entries"]
            or any(not matches_objective(index, quests, k, legacy=True) or index.steps[k].get("city_events")
                   or index.steps[k].get("subquests") for k in (key, other))):
        return None
    before, after = index.media[match["media"]], index.media[clue["media"]]
    first, last = match["actions"][0], clue["actions"][0]
    chapter = before["scenes"][0]["chapter"]
    objects = [index.steps[k].get("city_objective", {}) for k in (key, other)]
    families = [sibling_targets(index, obj.get("objects", ())) for obj in objects]
    if (not all(families) or not after.get("registry_only") or after.get("binding") != "perform_asset"
            or after.get("kind") != "Chat" or not after.get("dialogue")
            or len(after.get("scenes", ())) != 1 or after["scenes"][0]["chapter"] != chapter
            or after["scenes"][0]["family"] != "MainChat" or first["position"] == last["position"]
            or not objects[0].get("section") or objects[0]["section"] != objects[1].get("section")
            or _pair(after) != (last["value"]["M"], last["value"]["F"])
            or sorted(last["value"].values()) != sorted(index.steps[other].get("city_targets", ()))
            or set(match["target_values"]).intersection(last["value"].values())):
        return None
    roles, joins = {}, {}
    for side in ("F", "M"):
        guest = first["roles"][side]["first"]
        a, b = (f[side] for f in families)
        if (not a.get("npc") or a["npc"] != b.get("npc") or a["name"] != b["name"]
                or b["tag"] != last["value"][side] or b["position"] != last["position"]
                or _resolve(index.legacy, "enter", b["tag"], chapter) != (other, b["position"])
                or _speaker(after, routes[side], side, 2) != last["roles"][side]):
            return None
        lead = _conversation(before, routes[side], side, {a["tag"]: a["name"], guest["speaker"]: guest["name"]})
        reply = _conversation(after, routes[side], side, {b["tag"]: b["name"]})
        if not lead or not reply or lead[2]:
            return None
        endings = [addr for addr in lead[0] if not lead[1][addr]]
        if len(endings) != 1 or lead[0][endings[0]] != guest["speaker"]:
            return None
        joins[side] = _answer_joins(*reply)
        if not joins[side]:
            return None
        roles[side] = dict(name=a["name"], npc=a["npc"], tags=[a["tag"], b["tag"]])
    if joins["F"] != joins["M"]:
        return None
    return dict(steps=[key, other], media=[match["media"], clue["media"]], guest=guest["name"], roles=roles,
                positions=[first["position"], last["position"]], joins=joins["F"], trigger_verified=False)


def query_family(index, quests, rows, pair):
    if pair:
        routes = {s: {r["line_id"]: r for r in select_route(rows, s)} for s in ("F", "M")}
        if pair == branch_promotion.MEDIA:
            return branch_promotion.promotion_order(index, quests, routes)
        for key, match in family_clues(index, routes):
            if match["media"] == pair[0] and (order := family_order(index, quests, key, match, routes)):
                if tuple(order["media"]) == pair:
                    return order
    return None


def conversation_sources(index, *, quest=None, token=None):
    return outpost_sources(index, quest, token) or family_sources(index, quest=quest, token=token)


def query_conversation(reader, index, quests, rows, tokens):
    if not tokens or outpost_sources(index, token=tokens[0]) != tokens:
        return query_family(index, quests, rows, tokens)
    messages = defaultdict(list)
    if reader.has_member(MESSAGES):
        wanted = {str(k): k for k in OUTPOST}
        for row in reader.rows(MESSAGES):
            if row.get("thread_id") in wanted:
                messages[wanted[row["thread_id"]]].append(row)
    routes = {s: {r["line_id"]: r for r in select_route(rows, s)} for s in ("F", "M")}
    return outpost_order(index, quests, routes, tokens, messages)


def _game_state(index, token, action):
    """Retain the actual result ports and visibility writes, never infer a quest transition."""
    item = index.media[token]
    proof = {}
    for side in ("F", "M"):
        script = item["dialogue"][item["assets"][side]]
        matches = [
            row for row in actions_for(item, side)
            if row["kind"] == "game" and row["game"] == action["value"] and row["npc"] == action["npc"]
            and row["store"] == action["store"] and action["nodes"][side] == [row["at"]]
        ]
        if len(matches) != 1:
            return None
        event = matches[0]
        section, node = event["at"]
        arms = script["sections"][section][node].get("ui")
        if arms != [write["at"] for write in event["writes"]]:
            return None
        results = []
        for write in event["writes"]:
            s, n = write["at"]
            changes = [
                dict(at=[a, b], action=op, object=tag) for a, b, op, tag in script["city_marks"]
                if (a, b) == (s, n + 1) and op in ("hide", "show")
            ]
            results.append({**write, "visibility": changes})
        proof[side] = dict(game=event["game"], at=event["at"], store=event["store"], results=results)
    if proof["M"] == proof["F"]:
        return proof["M"]
    return None


def branch_scenes(index, row, routes, separate):
    step = row["step"]
    if separate:
        row["shared_scene"] = separate
        search = index.diagnostics.get("epilogue_sequence", {}).get("support", {}).get("search", {})
        if search.get("separate", {}).get("step") == step:
            row["search"] = search["separate"]
    scenes = []
    for match in row.get("context_evidence", ()):
        token = match["media"]
        facts = dict(step=step, context_only=True, trigger_verified=False, **match)
        for action in match["actions"]:
            if action["action"] == "game" and separate and token == separate["shared"]:
                if proof := _game_state(index, token, action):
                    facts["game_state"] = proof
        scene = source_scene(index, token, routes, {"city_context": facts})
        require(all(scene["routes"].values()), "独立场景缺少主角视角原文")
        scenes.append(scene)
    return scenes
