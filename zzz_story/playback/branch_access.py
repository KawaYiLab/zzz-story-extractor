"""Project typed state readers, preserving mixed conditions as unparsed references."""

from __future__ import annotations

from collections import defaultdict

from .branch_progress import _single, _state, _terms
from .city_goals import linear_objectives, matches_objective
from .city_travel import _adjacent


def _related_track(index, quests, item):
    """Match the start and end of a separate chain against both fields of the same object."""
    checks = item["checks"]
    if len(checks) != 2 or [c["slots"] for c in checks] != [[1], [2]]:
        return []
    start = checks[0]["rule"]
    if not (gate := _state(_single(checks[1], "rule"))):
        return []
    parent = gate["step"]
    if gate["kind"] != 3014 or gate["state"] != 3 or parent in index.steps:
        return []
    members = [k for k, step in index.steps.items() if step.get("parent") == parent]
    track = linear_objectives(index, members)
    if (len(track) < 2 or not item["name"] or index.steps[track[-1]].get("city_targets") != [item["tag"]]
            or any(index.steps[k].get("resource_groups") != index.steps[track[0]].get("resource_groups") for k in track)
            or any(not matches_objective(index, quests, k) or not quests[k].get("target") for k in track)
            or any(child["id"] in track for s in index.steps.values() for child in s.get("subquests", ()))):
        return []
    first = index.steps[track[0]].get("activation")
    if start["logic"] == "mixed":
        # The planner leaves mixed expressions unparsed. Recheck all operands,
        # including repeated ones, against the independent task projection.
        access = index.diagnostics.get("season_access", {})
        if access.get("status") != "checked" or not any(
            g["reader"] == track[0] and g["field"] == "activation" and g["rule"] == start
            for g in access.get("mixed_tasks", ())
        ):
            return []
        start = dict(expression=start["expression"], logic="unknown", terms=[])
    elif not _terms(start):
        return []
    return track if first == start else []


def _next_target(index, quests, item, key):
    """Only a complete OR of finished objectives or one such objective can corroborate a handoff."""
    if len(item["checks"]) != 1:
        return None
    rule = item["checks"][0]["rule"]
    states = [_state(t) for t in _terms(rule)]
    if (rule["logic"] not in ("any", "single") or not states
            or not all(s and s["kind"] == 3014 and s["state"] == 3 for s in states)
            or len({s["step"] for s in states}) != len(states)):
        return None
    nxt = _adjacent(index.steps, key)
    if (nxt and index.steps[nxt].get("city_targets") == [item["tag"]]
            and all(matches_objective(index, quests, k, legacy=True) and quests[k].get("target") for k in (key, nxt))):
        return nxt


def object_progress(index, quests, keys):
    """Relate default object predicates to readers and to the targets of adjacent objectives."""
    data = index.diagnostics.get("season_conditions", {})
    defaults = data.get("defaults", ())
    result = defaultdict(list)
    if not defaults:
        return result
    targets = defaultdict(set)
    for key in keys:
        for tag in index.steps[key].get("city_targets", ()):
            targets[tag].add(key)
    operands = {o["id"]: o for o in data["operands"]}
    for item in defaults:
        tag = item["tag"]
        terms = [t for c in item["checks"] for t in c["rule"]["terms"]]
        readers = {t["quest"] for t in terms if t.get("quest") in keys}
        track = _related_track(index, quests, item)
        for key in sorted(readers | targets[tag] | (keys & set(track))):
            entry = dict(**item, target=key in targets[tag], reads=key in readers, trigger_verified=False)
            entry["parameters"] = [operands[i] for i in dict.fromkeys(t["id"] for t in terms if t["kind"] != 3014)]
            if track and (key in readers or key in track):
                entry["related_track"] = track
            if key in readers and (nxt := _next_target(index, quests, item, key)):
                entry["next_target"] = nxt
            result[key].append(entry)
    return result


def branch_access(index, keys, checks):
    """Attach non-object readers from optional client UI tables."""
    source = index.diagnostics.get("season_access", {})
    if source.get("status") != "checked":
        return
    parameters = {r["id"]: r for r in source["operands"]}
    for item in source["gates"]:
        rule = item["rule"]
        mixed = rule["logic"] == "mixed"
        # Positional terms are retained even when operator precedence is unknown.
        for pos, term in enumerate(rule["terms"]):
            match = _state(term)
            if not match or match["kind"] != 3014 or match["step"] not in keys:
                continue
            other = [
                t["quest"] for t in rule["terms"]
                if t.get("kind") == 3014 and t.get("state") == 3 and t["quest"] != match["step"]
            ]
            entry = dict(
                **item, **match, ordinal=pos, mixed=mixed, trigger_verified=False,
                parameters=[parameters[t["id"]] for t in rule["terms"] if t["kind"] != 3014],
            )
            if (
                rule["logic"] == "any" and len(other) == len(rule["terms"]) - 1
                and match["state"] == 3 and len(set(other)) == len(other)
            ):
                entry["alternatives"] = other
            checks[match["step"]].setdefault("access_checks", []).append(entry)
    for ref in source["references"]:
        for key in ref["steps"]:
            if key in keys:
                checks[key].setdefault("menu_references", []).append(ref)


def _access_checks(row, peer, kinds):
    return [
        item for item in row.get("access_checks", ())
        if item["source"] in kinds and item.get("alternatives") == [peer]
    ]


def _twin(index, data, key):
    peers = data.get(key, {}).get("parallel_tasks", ())
    if len(peers) != 1 or not peers[0]["same_targets"] or not peers[0]["same_completion"]:
        return None
    peer = peers[0]["peer"]
    if not index.steps[key].get("city_targets") or index.steps[key]["city_targets"] != index.steps[peer]["city_targets"]:
        return None
    return peer


def _evidence(rows):
    return [dict(source=r["source"], reader=r["reader"], expression=r["rule"]["expression"]) for r in rows]


def parallel_progress(index, data):
    """Match consecutive steps on *both* tracks against independent gate consumers."""
    for key, item in data.items():
        if not (peer := _twin(index, data, key)):
            continue
        second = _adjacent(index.steps, key)
        other = _adjacent(index.steps, peer)
        if not second or not other or _twin(index, data, second) != other:
            continue
        entry = _access_checks(item, peer, {"PopupWindowConfig"})
        following = _access_checks(data[second], other, {"PopupWindowConfig"})
        if entry and following:
            groups = [{r["group"] for r in records} for records in (entry, following)]
            if (
                all(len(g) == 1 for g in groups) and groups[0] != groups[1]
                and all(len({r["title"]["source_key"] for r in rows}) == 1 for rows in (entry, following))
                and entry[0]["title"]["source_key"] != following[0]["title"]["source_key"]
            ):
                yield key, dict(
                    kind="popup_progress", steps=[key, second], peers=[peer, other],
                    titles=[entry[0]["title"], following[0]["title"]], checks=_evidence(entry + following),
                    trigger_verified=False,
                )
        if not (access := _access_checks(item, peer, {"TeleportConfig", "NewAccessArrayConfig"})):
            continue
        end = _adjacent(index.steps, second)
        last = _adjacent(index.steps, other)
        if not end or not last or _twin(index, data, end) != last:
            continue
        before, middle, after = [index.steps[k] for k in (key, second, end)]
        term = _single(middle)
        if (
            before["city_targets"] == after["city_targets"] != middle["city_targets"]
            and len(before["city_targets"]) == len(middle["city_targets"]) == 1
            and term.get("kind") == 3012 and _single(index.steps[other]) == term
        ):
            yield key, dict(
                kind="return_to_actor", steps=[key, second, end], peers=[peer, other, last],
                completion=term, checks=_evidence(access), trigger_verified=False,
            )


def shared_mission_checks(index, key, peers):
    """Two tasks may list one mission but check different predicates."""
    city = index.legacy.get(f"city:{key}", {})
    if city.get("incomplete") or len(city.get("missions", ())) != 1:
        return
    mission, = city["missions"]
    for peer in peers:
        target = peer["peer"]
        other = index.legacy.get(f"city:{target}", {})
        if not peer["same_targets"] or peer["same_completion"] or other.get("incomplete") or other.get("missions") != [mission]:
            continue
        rule = index.steps[target]["completion"]
        if rule.get("logic") not in ("single", "any"):
            continue
        hits = [
            t for t in _terms(rule) if t.get("kind") == 3014 and t.get("state") == 3
            and t.get("quest") == mission and _state(t)
        ]
        if len(hits) == 1:
            yield dict(step=key, peer=target, mission=mission, condition=hits[0]["id"], rule=rule)


def parallel_differences(index, checks):
    """Expose a split or detour if only the *other* route joins two reviewed objectives."""
    owners = defaultdict(list)
    for key, row in checks.items():
        for item in row.get("parallel_tasks", ()):
            owners[item["peer"]].append(key)
    for peer, matches in owners.items():
        if len(matches) != 1 or (other := _adjacent(index.steps, peer)) not in owners or len(owners[other]) != 1:
            continue
        key, dest = matches[0], owners[other][0]
        if key == dest or index.steps[key]["parent"] != index.steps[dest]["parent"] or _adjacent(index.steps, key) == dest:
            continue
        path = [key]
        while (next_key := _adjacent(index.steps, path[-1])) and next_key not in path:
            path.append(next_key)
            if next_key == dest:
                break
        if path[-1] == dest:
            relation = "intervening_steps"
        elif len(path) == 1 and index.steps[key]["city_path"]["next"] == [] and (
            index.steps[key]["chain"] != index.steps[dest]["chain"]
        ):
            relation = "separate_chains"
        else:
            continue
        yield key, dict(
            relation=relation, steps=[key, dest], peer_steps=[peer, other],
            peer_parent=index.steps[peer]["parent"], between=path[1:-1],
            destination_previous=index.steps[dest]["city_path"]["previous"], trigger_verified=False,
        )


def shared_text_keys(index):
    """Keep generic actions. Flag recycled shop labels which name an unrelated location."""
    owners = defaultdict(set)
    for step in index.steps.values():
        for obj in step.get("city_objective", {}).get("objects", ()):
            for action in obj.get("interactions", ()):
                if action.get("key") in ("InteractDes_1040", "InteractDes_1041") and obj.get("name"):
                    owners[action["key"]].add(obj["name"])
    return {k for k, names in owners.items() if len(names) > 1}


def reused_label(obj, option, keys):
    return option.get("key") in keys and option.get("name") != obj.get("name")
