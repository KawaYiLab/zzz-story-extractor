"""Independent city assignments. Verify configuration edges separately from scene comparisons."""

from __future__ import annotations

from ..sources.season_detours import ROOTS, ROUTES, parent_info
from .archive import tape_groups
from .branch_archive import alternate_gates
from .branch_levels import level_routes
from .branch_progress import _single, _state, _terms, paired_check, state_readers
from .city_goals import linear_objectives, matches_objective
from .city_tracking import quest_name
from .city_travel import _adjacent

# Independent entrance, condition, subject, state and comparison scripts.
ENTRIES = {
    225020101: (1040150057, 10020280, 3, (30100304, 30100305)),
    225030101: (1040150057, 10020280, 3, (30100306,)),
    225040101: (1040140929, 10021181, 3, (30100307, 30100308, 30100309)),
    225050101: (1045400002, 10021137, 4, (30100310, 30100311)),
    225060101: (1040140934, 10021188, 3, (30100312, 30100313)),
    225070101: (1045400001, 4025205, 4, (30100314,)),
}

def configured_path(index, quests, parent):
    """Check both sets of task edges, even when a city caller has since been found."""
    root = ROOTS.get(parent)
    if not root or index.diagnostics.get("season_one", {}).get("status") != "checked":
        return []
    if (not quest_name(quests, parent) or any(quests[parent].get(f) != [] for f in ("previous", "next"))
            or parent in index.diagnostics["season_one"].get("entries", ())):
        return []
    members = [k for k, s in index.steps.items() if s.get("parent") == parent]
    if (len(members) != ROUTES[root][1] or root not in members
            or not all(matches_objective(index, quests, k, legacy=True) and isinstance(quests[k].get("target"), str)
                       and quests[k]["target"].strip() for k in members)):
        return []
    path = linear_objectives(index, members)
    if not path or path[0] != root or any(index.steps[k]["activation"]["expression"] for k in path[1:]):
        return []
    return path


def detour_path(index, quests, parent):
    """Only use the comparison reading when no graph takes precedence."""
    path = configured_path(index, quests, parent)
    if not path or any(index.steps[k].get("city_events") for k in path):
        return []
    if "season_detours" in index.diagnostics and not parent_info(index, path):
        return []
    return path


def menu_location(index, key):
    """Resolve AccessConfig only. Numbers from the choice and destination tables can collide."""
    if type(key) is not int or key <= 0:
        return None
    matches = [m for m in index.diagnostics.get("season_detours", {}).get("menus", ())
               if (m["source"] == "AccessConfig" and m["reader"] == key
                   or any(k == key for k, _ in m.get("menus", ())))]
    if len(matches) == 1:
        return matches[0]
    return None


def related_entries(index, quests, key):
    """Find independent first steps that actually check this quest or its promotion trial."""
    if key == 19900101 and quests.get(key, {}).get("kind") == 3:
        subject = 10020243
    elif key in index.steps and matches_objective(index, quests, key, legacy=True):
        subject = key
    else:
        return
    for root, (parent, _) in ROUTES.items():
        terms = _terms(index.steps.get(root, {}).get("activation", {}))
        if not any((gate := _state(t)) and gate["step"] == subject for t in terms):
            continue
        if path := detour_path(index, quests, parent):
            checks = entrance_checks(index, path)
            for check in checks:
                if check.get("step") == key or check.get("promotion", {}).get("quest") == key:
                    yield parent, root, checks
                    break


def _level(index, term):
    if term.get("kind") != 3007 or term.get("arguments") != "":
        return None
    values = [v["value"] for v in index.diagnostics.get("season_conditions", {}).get("operands", ())
              if v["id"] == term["id"] and v["kind"] == 3007 and v["mode"] == 2 and v["arguments"] == ""]
    if not values:
        values = [value for k, kind, args, value, mode in index.diagnostics.get("season_detours", {}).get("operands", ())
                  if k == term["id"] and (kind, args, mode) == (3007, "", 2)]
    return values[0] if len(values) == 1 and type(values[0]) is int and values[0] > 0 else None


def entrance_checks(index, path):
    """Only describe a full conjunction. Never derive a level from a condition ID."""
    root = path[0]
    condition, subject, state, _ = ENTRIES[root]
    rule = index.steps[root]["activation"]
    terms = _terms(rule)
    size = 2 if root in (225020101, 225030101) else 1 if root == 225060101 else 3
    if len(terms) != size or rule["logic"] not in ("all", "single"):
        return []
    checks = []
    for term in terms:
        if gate := _state(term):
            if gate["step"] not in index.steps:
                return []
            checks.append(gate)
        elif term.get("kind") == 3007 and term.get("arguments") == "":
            checks.append(dict(kind=3007, id=term["id"], level=_level(index, term)))
        else:
            return []
    if dict(step=subject, state=state, kind=3540 if state == 4 else 3014, id=condition) not in checks:
        return []
    if size == 3 and (sum(c["kind"] == 3007 for c in checks) != 1
                      or dict(step=10020243, state=3, kind=3014, id=1040141006) not in checks):
        return []
    if size == 2:
        other = (1040140927, 10020081) if root == 225020101 else (1040140928, 10021180)
        if dict(step=other[1], state=3, kind=3014, id=other[0]) not in checks:
            return []
    for check in checks:
        if check["kind"] != 3014:
            continue
        term = _single(index.steps[check["step"]])
        if _level(index, term) == 1:
            check["level_check"] = term["id"]
        if check["step"] == 10020243 and _state(term) == dict(kind=3014, step=19900101, id=1040140212, state=3):
            check["promotion"] = term
    return checks


def assessment_peers(index, quests, path):
    """Require matching objectives and reciprocal edges up to the two different exits."""
    if path[0] != 225040101 or len(path) != 14:
        return {}
    old = 10021200
    pairs = {}
    for key in path[4:]:
        if (old not in index.steps or index.steps[old].get("parent") != 100301001
                or not matches_objective(index, quests, old, legacy=True) or index.steps[old].get("city_events")
                or any(index.steps[key][f] != index.steps[old][f] for f in ("city_targets", "activation", "completion"))
                or any(quests[key][f] != quests[old][f] for f in ("target_key", "description_key", "target", "description"))):
            return {}
        pairs[key] = old
        old = _adjacent(index.steps, old)
    if old != 10021210 or not matches_objective(index, quests, old, legacy=True):
        return {}
    return pairs


def _assessment_exit(index, quests, path):
    pairs = assessment_peers(index, quests, path)
    if not pairs:
        return None
    parent = index.steps[path[0]]["parent"]
    other = _adjacent(index.steps, pairs[path[-1]])
    alternatives, mixed = [], []
    for row in state_readers(index, {parent}).get(parent, ()):
        if row["source"] != "step" or row["field"] != "activation" or row["kind"] != 3014 or row["state"] != 3:
            continue
        target = index.steps[row["reader"]]
        if not target.get("open_start") or target.get("city_path", {}).get("previous") != []:
            continue
        rule = row["rule"]
        checks = {gate["step"] for t in rule["terms"]
                  if (gate := _state(t)) and gate["kind"] == 3014 and gate["state"] == 3}
        if other not in checks or parent not in checks:
            continue
        entry = dict(reader=row["reader"], expression=rule["expression"])
        if rule["logic"] == "any" and len(rule["terms"]) == 2:
            alternatives.append(entry)
        elif row.get("mixed") and rule["expression"] == target["activation"]["expression"]:
            mixed.append(entry)
    return dict(pairs=list(pairs.items()), after_main=other, after_detour=None,
                alternatives=alternatives, mixed=mixed, trigger_verified=False)


def _opens(rule, key):
    return rule.get("logic") in ("any", "single") and any(
        (gate := _state(t)) and gate["kind"] == 3014 and gate["step"] == key and gate["state"] == 3
        for t in _terms(rule)
    )


def _objective_checks(index, quests, path):
    """Match named missions, independent unlocks and return checks by ID, never by shared text."""
    checks = {}
    for key in path:
        step = index.steps[key]
        if pair := paired_check(index, key):
            if pair["kind"] in ("quest", "visit"):
                checks[key] = pair
                if pair["kind"] == "visit":
                    checks[pair["previous"]] = dict(kind="invitation", quest=pair["quest"], gate=pair["gate"])
        if key in (225030105, 225040110):
            groups = step.get("city_tutorial", {}).get("groups", ())
            term = _single(step)
            if (len(groups) == 1 and term.get("kind") == 3080 and term["id"] == groups[0]["condition"]
                    and term["arguments"] == f"GroupID:{groups[0]['group']}"):
                checks[key] = dict(kind="tutorial", group=groups[0]["group"], page=groups[0]["page"])
        if key == 225050105 and _single(step) == dict(id=30120042, kind=3012, arguments="ID:43"):
            checks[key] = dict(kind="desk", condition=30120042)
        if key in (225020102, 225060103):
            rule = step["completion"]
            for term in _terms(rule):
                gate = _state(term)
                if (not gate or gate["kind"] != 3014 or gate["state"] != 3
                        or quests.get(gate["step"], {}).get("kind") != 3 or rule["logic"] not in ("single", "any")):
                    continue
                checks[key] = dict(kind="mission", quest=gate["step"], rule=rule)
    return checks


def _access(index, path):
    """Only include readers of this path. A satisfied reader does not call a scene."""
    data = index.diagnostics.get("season_conditions", {})
    readers = []
    for entry in (*data.get("gates", ()), *index.diagnostics.get("season_access", {}).get("gates", ())):
        if entry["source"] not in ("NewbieGroup", "PopupWindowConfig", "LockTipConfig"):
            continue
        for key in path:
            if _opens(entry["rule"], key):
                readers.append(dict(step=key, **entry))
    for obj in data.get("defaults", ()):
        for check in obj["checks"]:
            for key, following in zip(path, path[1:]):
                if index.steps[following]["city_targets"] == [obj["tag"]] and _opens(check["rule"], key):
                    readers.append(dict(step=key, following=following, source="object", reader=obj["tag"],
                                        rule=check["rule"], slots=check["slots"]))
    if 225040109 in path:
        rule = index.steps.get(122811201, {}).get("activation", {})
        if _opens(rule, 225040109):
            readers.append(dict(step=225040109, source="mission", reader=122811201, rule=rule))
    return readers


def object_evidence(index, path, client):
    """Join by the target tag and its exact binding. Default actions have a separate source."""
    targets = {tag for k in path for tag in index.steps[k]["city_targets"]}
    objects = {}
    for child in client.get("children", ()):
        for obj in child["objects"]:
            if objects.setdefault(obj["tag"], obj) != obj:
                raise ValueError(f"独立委托对象配置冲突 {obj['tag']}")
    defaults = {o["tag"]: o for o in index.diagnostics.get("season_conditions", {}).get("defaults", ())}
    bindings = {}
    for step in index.steps.values():
        for obj in step.get("city_objective", {}).get("objects", ()):
            tag = obj["tag"]
            if tag not in targets:
                continue
            entry = (obj["npc"], obj["position"], obj.get("interactions", []))
            if bindings.setdefault(tag, entry) != entry:
                raise ValueError(f"主城对象交互配置冲突 {tag}")
            objects.setdefault(tag, obj)
    for tag in sorted(targets):
        obj = objects.get(tag, {})
        fallback = index.legacy.get(f"object:{tag}", {})
        row = dict(tag=tag, name=obj.get("name"), position=obj.get("position", fallback.get("position")))
        if "npc" in obj:
            row["npc"] = obj["npc"]
        if tag in bindings:
            npc, position, actions = bindings[tag]
            if (obj["npc"], obj["position"]) != (npc, position):
                raise ValueError(f"独立委托的主城对象与共享对象不符 {tag}")
            row["interactions"] = actions
        if tag in defaults:
            row["defaults"] = defaults[tag]["actions"]
            row["checks"] = defaults[tag]["checks"]
        yield row


def interaction_checks(progress, objects):
    """The preceding step meets a default-object check. It never proves which action ran."""
    for entry in progress.get("access", ()):
        if entry["source"] != "object":
            continue
        obj = objects[entry["reader"]]
        for field, source in (("interactions", "MainCityObject"), ("defaults", "MainCityDefaultObject")):
            for action in obj.get(field, ()):
                yield dict(previous=entry["step"], step=entry["following"], tag=obj["tag"],
                           expression=entry["rule"]["expression"], slots=entry["slots"],
                           source=source, action=action["id"])


def _cargo_matches(quests, checks, cargo):
    # A shared word or a numerical prefix cannot link a hollow objective to a city task.
    if (checks.get(225020102, {}).get("quest") != cargo["mission"]
            or checks[225020102]["rule"]["logic"] != "single"):
        return False
    keys = [s["step"] for s in cargo["steps"]]
    for pos, key in enumerate(keys):
        q = quests.get(key, {})
        if (q.get("id") != key or q.get("kind") != 2 or q.get("name_key") != f"InHollowTarget_{key}"
                or not q.get("name") or q.get("previous") != keys[max(0, pos-1):pos]
                or q.get("next") != keys[pos+1:pos+2]):
            return False
    return True


def cargo_location(index, quests, *, quest=None, source=None):
    """Reverse an explicit mission or one of its objectives. Never use the numeric prefix or BattleID."""
    if (quest is None) == (source is None):
        return None
    for row in index.diagnostics.get("season_detours", {}).get("parents", ()):
        if not (cargo := row.get("cargo")):
            continue
        if quest is not None:
            if quest != cargo["mission"] and not any(quest == s["step"] for s in cargo["steps"]):
                continue
        elif not any(source.get("family") == "AutoEvent" and source.get("scene") == str(e["event"])
                     and source.get("source_key") in e["texts"]
                     and e["texts"][source["source_key"]] == source.get("text")
                     for e in cargo["steps"][0]["events"]):
            continue
        path = detour_path(index, quests, row["parent"])
        if path and _cargo_matches(quests, _objective_checks(index, quests, path), cargo):
            return path, 225020102
    return None


def linked_objective(index, quests, quest):
    """Resolve a nested commission only when its own gate agrees with the independent task."""
    row = quests.get(quest, {})
    if row.get("kind") == 2:
        return cargo_location(index, quests, quest=quest)
    if row.get("kind") in (4, 5):
        if quest != 10050062 and index.steps.get(quest, {}).get("parent") != 10050062:
            return None
        visit = paired_check(index, 225070103) if 225070103 in index.steps else None
        if (not visit or visit["kind"] != "visit" or quest not in (visit["quest"], *visit["steps"])
                or not quest_name(quests, visit["quest"])
                or not all(matches_objective(index, quests, k, legacy=True) for k in visit["steps"])):
            return None
        if (path := detour_path(index, quests, 2250701)) and visit["step"] in path:
            return path, visit["step"]
        return None
    if row.get("kind") != 3 or row.get("id") != quest or not row.get("name"):
        return None
    if cargo := cargo_location(index, quests, quest=quest):
        return cargo
    matches = [(p["parent"], c["step"]) for p in index.diagnostics.get("season_detours", {}).get("parents", ())
               for c in p["children"] if [m["id"] for m in c["listed"]] == [quest]]
    if len(matches) != 1:
        return None
    (parent, key), = matches
    path = detour_path(index, quests, parent)
    if key not in path:
        return None
    info = _objective_checks(index, quests, path).get(key, {})
    if info.get("kind") == "quest" and info["quest"] == quest:
        return path, key
    if (info.get("kind") == "mission" and info["quest"] == quest and info["rule"]["logic"] == "any"
            and any(r.get("optional_completion") == info["rule"] and r["mission"] == quest
                    for r in level_routes(index, key))):
        return path, key
    if (info.get("kind") == "tutorial" and info["group"] == 202 and path.index(key) > 0
            and _opens(index.steps.get(quest, {}).get("activation", {}), path[path.index(key) - 1])):
        return path, key
    return None


def _mission_entries(index, path, result):
    """An optional activity may open at the previous step but never be checked at this one."""
    peers = dict(result.get("assessment", {}).get("pairs", ()))
    listed = {r["step"]: r["listed"][0]["id"] for r in result.get("client", {}).get("children", ())
              if len(r["listed"]) == 1}
    for before, key in zip(path, path[1:]):
        if before not in peers or key not in listed:
            continue
        rule = index.steps.get(listed[key], {}).get("activation", {})
        terms = _terms(rule)
        if (rule.get("logic") == "any" and len(terms) == 2
                and _opens(rule, before) and _opens(rule, peers[before])):
            yield dict(step=key, mission=listed[key], rule=rule, before=before, peer=peers[before])


def _rally_targets(index, quests, path):
    """The two versions share their labels and diverge at the family conversation."""
    prior = [10021175, 10021176]
    if path != [225060101, 225060102, 225060103] or any(
        old not in index.steps or not matches_objective(index, quests, old, legacy=True)
        or index.steps[old].get("parent") != 100302000
        or any(quests[old].get(field) != quests[new].get(field) for field in ("target_key", "target"))
        for old, new in zip(prior, path)
    ):
        return None
    steps = index.steps
    if (_adjacent(steps, prior[0]) != prior[1] or steps[prior[1]]["city_path"]["next"]
            or steps[prior[0]]["city_targets"] != steps[path[0]]["city_targets"]
            or steps[path[0]]["city_targets"] != steps[path[1]]["city_targets"]
            or steps[path[1]]["city_targets"] != [201096] or steps[prior[1]]["city_targets"] != [201097, 201098]):
        return None
    return dict(former=prior[1], former_targets=steps[prior[1]]["city_targets"],
                step=path[1], targets=steps[path[1]]["city_targets"])


def detour_progress(index, quests, path):
    """Independent assignments are never added to the season route or its playback counts."""
    result = dict(entrance=entrance_checks(index, path), checks=_objective_checks(index, quests, path),
                  access=_access(index, path), runtime_order_verified=False)
    if source := parent_info(index, path):
        if cargo := source.get("cargo"):
            if not _cargo_matches(quests, result["checks"], cargo):
                source.pop("cargo")
        result["client"] = source
    if 225040108 in path:
        if exit_info := _assessment_exit(index, quests, path):
            result["assessment"] = exit_info
            result["mission_entries"] = list(_mission_entries(index, path, result))
        episodes = tape_groups(index).get(4, [])
        if episodes and all(225040108 in alternate_gates(index.steps.get(k, {})) for k in episodes):
            result["replays"] = episodes
    if 225060103 in path:
        result["levels"] = list(level_routes(index, 225060103))
        if diff := _rally_targets(index, quests, path):
            result["rally_targets"] = diff
    return result
