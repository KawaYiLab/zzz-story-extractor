"""Cross-reference old commissions and recorded battles without inferring a GroupGraph trigger."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, replace

from .levels import level_counts


def procedure(legacy: dict) -> list[dict]:
    """Return a single linear opening only when every record belongs to it."""
    rows = {int(k.split(":")[1]): v for k, v in legacy.items() if k.startswith("procedure:")}
    starts = set(rows) - {n for row in rows.values() for n in row["next"]}
    if len(starts) != 1:
        return []
    order = []
    current = starts.pop()
    while current in rows:
        row = rows.pop(current)
        order.append(row)
        if not row["next"]:
            return order if not rows else []
        if len(row["next"]) != 1:
            return []
        current = row["next"][0]
    return []


def battle_calls(battle: dict, field: str) -> tuple[str, ...]:
    return tuple(f"perform:{n}" for n in battle[field])


def cue_tokens(cues: list[dict]) -> tuple[str, ...]:
    tokens = []
    for cue in cues:
        if "group" in cue:
            tokens.append(f"ongoing:{cue['group']}")
        else:
            tokens.extend(f"perform:{n}" for n in cue["ids"])
    return tuple(tokens)


def level_tokens(trace: dict) -> tuple[tuple[str, ...], tuple[str, ...]]:
    during = tuple(t for s in trace.get("stages", ()) for t in cue_tokens(s["calls"]))
    context = tuple(
        t
        for s in trace.get("stages", ())
        for t in cue_tokens(s["bubbles"] + s.get("ongoing", []) + s.get("interactions", []))
    )
    context += tuple(
        t
        for s in trace.get("separate", ())
        for t in cue_tokens(s["calls"] + s["bubbles"] + s.get("ongoing", []) + s.get("interactions", []))
    )
    return during, context


def legacy_tokens(legacy: dict) -> set[str]:
    tokens = set()
    for key, row in legacy.items():
        if key.startswith("battle:"):
            for field in ("before", "after"):
                tokens.update(battle_calls(row, field))
        if key.startswith("level:"):
            for trace in [row["trace"], *(v["trace"] for v in row.get("variants", ()))]:
                for group in level_tokens(trace):
                    tokens.update(group)
        if key.startswith("procedure:") and row["kind"] == 2 and re.fullmatch(r"[1-9]\d*", row["value"]):
            tokens.add("perform:" + row["value"])
    return tokens


def recording_battles(episode: dict, legacy: dict) -> Iterator[tuple[int, dict]]:
    for offset, entry in enumerate(episode["entries"]):
        if "battle_name_key" not in entry or entry["media"]:
            continue
        key = f"archive:{entry['archive_id']}"
        if key in legacy:
            yield offset, legacy[key]


def _listed_checks(rule: dict, attached: list[int]) -> dict[int, int]:
    """Type 3010 can also target ordinary quests. Require the exact list on this step."""
    if not attached:
        return {}
    terms = rule["terms"]
    ops = {"single": "", "all": "&", "any": "|"}
    op = ops.get(rule.get("logic"))
    if (
        len(terms) != len(attached)
        or len(set(attached)) != len(attached)
        or op is None
        or (len(terms) == 1) != (op == "")
        or rule.get("expression") != op.join(str(t.get("id")) for t in terms)
    ):
        return {}
    checks = {}
    for term in terms:
        match = re.fullmatch(r"ID:([1-9]\d{0,9})\|State:3", term.get("arguments", ""))
        if term.get("kind") != 3010 or not match or type(term.get("id")) is not int or term["id"] <= 0:
            return {}
        checks[int(match[1])] = term["id"]
    return checks if checks.keys() == set(attached) and len(set(checks.values())) == len(attached) else {}


def _subquest_owners(steps: dict, episodes: dict, legacy: dict) -> dict[int, int]:
    """Join a whole parallel group by commission ID, never by the displayed child order."""
    parents = Counter(s["id"] for step in steps.values() for s in step.get("subquests", ()))
    result = {}
    for key, step in steps.items():
        group = step.get("subquests")
        if not group or key in episodes or not step["parent"] or step["completion"]["terms"]:
            continue
        city = legacy.get(f"city:{key}", {})
        declared = city.get("missions", ())
        if city.get("incomplete") or len(group) != len(declared) or len(set(declared)) != len(group):
            continue
        matches = {}
        checks = set()
        for member in group:
            child = member["id"]
            entry = steps.get(child)
            if (
                not entry
                or child in episodes
                or parents[child] != 1
                or entry["parent"]
                or entry.get("subquests")
                or f"city:{child}" in legacy
            ):
                break
            rule = entry["completion"]
            if rule.get("logic") != "single" or len(rule["terms"]) != 1:
                break
            term = rule["terms"][0]
            mission = term.get("quest")
            if (
                term.get("kind") != 3014
                or term.get("state") != 3
                or type(mission) is not int
                or mission not in declared
                or f"mission:{mission}" not in legacy
                or term.get("arguments") != f"ID:{mission}|State:3"
                or type(term.get("id")) is not int
                or term["id"] <= 0
                or term["id"] in checks
                or rule.get("expression") != str(term["id"])
            ):
                break
            matches[mission] = child
            checks.add(term["id"])
        if len(matches) == len(group):
            result.update((child, key) for child in matches.values())
    return result


def mission_links(
    steps: dict, episodes: dict, legacy: dict, *, listed_states: bool = True, subquest_states: bool = True
) -> dict[int, list[dict]]:
    """A completed commission, a required playable recording and an object hint differ."""
    if not legacy:
        return {}
    owners = defaultdict(list)
    declared = defaultdict(list)
    subquests = _subquest_owners(steps, episodes, legacy) if subquest_states else {}
    for key, step in steps.items():
        if key in episodes or not (step["parent"] or key in subquests):
            continue
        for mission in legacy.get(f"city:{key}", {}).get("missions", []):
            declared[mission].append(key)
        for term in step["completion"]["terms"]:
            if term.get("state") != 3 or term.get("kind") != 3014:
                continue
            target = term["quest"]
            if f"mission:{target}" in legacy:
                owners[target].append(key)
    result = defaultdict(list)
    for key, step in steps.items():
        if key in episodes or not (step["parent"] or key in subquests):
            continue
        city = legacy.get(f"city:{key}", {})
        attached = city.get("missions", [])
        seen = set()
        for term in step["completion"]["terms"]:
            if term.get("state") != 3 or term.get("kind") != 3014:
                continue
            target = term["quest"]
            if f"mission:{target}" in legacy:
                seen.add(target)
                result[key].append({"mission": target, "condition": term["id"], "listed": target in attached})
                if key in subquests:
                    result[key][-1].update(listed_by=subquests[key])
            elif target in episodes and any(recording_battles(episodes[target], legacy)):
                result[key].append({"recording": target, "condition": term["id"]})
        # Never transfer these checks to another city quest using the same
        # commission. A different route can require a different state.
        checks = (
            _listed_checks(step["completion"], attached) if listed_states and not city.get("incomplete") else {}
        )
        for target in dict.fromkeys(attached):
            if target in checks:
                result[key].append(
                    dict(mission=target, listed=True, condition=checks[target], condition_kind=3010, state=3)
                )
            elif target not in seen:
                result[key].append({"mission": target, "listed": True, "completed_by": owners[target]})
        for ref in result.get(key, ()):
            if "mission" in ref and len(legacy[f"mission:{ref['mission']}"]["groups"]) > 1:
                related = set(declared[ref["mission"]] + owners[ref["mission"]]) - {key}
                # A child and the parent listing it describe a single assignment.
                if key in subquests:
                    related.discard(subquests[key])
                related = {other for other in related if subquests.get(other) != key}
                if related:
                    ref["other_steps"] = sorted(related)
    _align_shared_missions(steps, episodes, legacy, result)
    return dict(result)


def _align_shared_missions(steps: dict, episodes: dict, legacy: dict, links: dict) -> None:
    """A gate plus unique matching clips can align a stage, but cannot prove a direct trigger."""
    shared = defaultdict(dict)
    for key, refs in links.items():
        for ref in refs:
            if ref.get("other_steps"):
                shared[ref["mission"]][key] = ref
    for mission, refs in shared.items():
        if any(r.get("condition_kind") == 3010 for r in refs.values()):
            continue
        stages = list(groups(legacy, mission))
        if len(stages) != len(refs) or len({steps[k]["chain"] for k in refs}) != 1:
            continue
        keys = sorted(refs, key=lambda k: steps[k]["offset"])
        if [k for k in keys if "condition" in refs[k]] != [keys[-1]] or not all(refs[k]["listed"] for k in keys):
            continue
        markers = []
        for k, stage in zip(keys, stages, strict=True):
            candidates = []
            unique = set(stage.tokens) - {t for other in stages if other != stage for t in other.tokens}
            for eid, episode in episodes.items():
                if eid not in steps or not episode.get("tape"):
                    continue
                condition = steps[eid]["completion"]
                if condition["logic"] != "single":
                    continue
                term = condition["terms"][0]
                gate = mission if "condition" in refs[k] else k
                if term.get("kind") != 3014 or term.get("state") != 3 or term.get("quest") != gate:
                    continue
                matches = unique.intersection(entry["media"] for entry in episode["entries"])
                if len(matches) >= 2:
                    candidates.append(eid)
            if len(candidates) != 1:
                break
            markers.extend(candidates)
        if len(markers) != len(keys) or markers != [e for e in episodes if e in markers]:
            continue
        if any(episodes[e]["tape"] != episodes[markers[0]]["tape"] for e in markers):
            continue
        for k, stage, eid in zip(keys, stages, markers, strict=True):
            refs[k].update(matched_group=stage.group, matched_episode=eid)


@dataclass(frozen=True, slots=True)
class Battle:
    event: int
    before: tuple[str, ...]
    after: tuple[str, ...]
    level: int
    during: tuple[str, ...] = ()
    context: tuple[str, ...] = ()
    group: int | None = None
    stage: int | None = None
    archive: int | None = None
    hooks: tuple[int, ...] = ()
    mission: int | None = None

    @property
    def tokens(self) -> tuple[str, ...]:
        # Membership only. A stage with independent triggers is not a playlist.
        return self.before + self.during + self.after

    def visible(self, context: bool) -> tuple[str, ...]:
        return self.tokens + (self.context if context else ())

    def trace(self, legacy: dict) -> dict:
        level = legacy.get(f"level:{self.level}", {})
        return next(
            (
                v["trace"]
                for v in level.get("variants", ())
                if v["mission"] == self.mission and self.event in v["events"]
            ),
            level.get("trace", {}),
        )


def battle(legacy: dict, event: int, *, mission: int | None = None, **kwargs) -> Battle:
    row = legacy[f"battle:{event}"]
    level = legacy.get(f"level:{row['level']}", {})
    if mission is None and not kwargs.get("archive") and not kwargs.get("hooks"):
        options = [v["mission"] for v in level.get("variants", ()) if event in v["events"]]
        if len(options) == 1:
            mission = options[0]
    item = Battle(
        event, battle_calls(row, "before"), battle_calls(row, "after"), row["level"], mission=mission, **kwargs
    )
    if not level:
        return item
    during, context = level_tokens(item.trace(legacy))
    return replace(item, during=during, context=context)


def groups(legacy: dict, mission: int, *, board: bool = False) -> Iterator[Battle]:
    record = legacy[f"mission:{mission}"]
    if board:
        for link in record["board"]:
            yield battle(legacy, link["event"], hooks=tuple(link["hooks"]))
    else:
        for link in record["groups"]:
            yield battle(legacy, link["event"], mission=mission, group=link["id"], stage=link["stage"])


def variants(legacy: dict, archive: int) -> Iterator[Battle]:
    for event in dict.fromkeys(legacy[f"archive:{archive}"]["variants"]):
        yield battle(legacy, event, archive=archive)


def linked_battles(index, link: dict) -> Iterator[Battle]:
    if "mission" in link:
        for item in groups(index.legacy, link["mission"]):
            if "matched_group" not in link or item.group == link["matched_group"]:
                yield item
    else:
        for _, row in recording_battles(index.episodes[link["recording"]], index.legacy):
            yield from variants(index.legacy, int(row["id"].split(":")[1]))


def direct(link: dict) -> bool:
    """A shared multi-stage commission cannot be assigned wholesale to one step."""
    return "condition" in link and not link.get("other_steps")


def step_calls(index, key: int, *, confirmed_only: bool = False, context: bool = False) -> Iterator[str]:
    for link in index.steps[key].get("legacy", ()):
        if confirmed_only and not direct(link):
            continue
        for event in linked_battles(index, link):
            if confirmed_only and event.archive:
                choices = list(variants(index.legacy, event.archive))
                if choices[0].event != event.event:
                    continue
                yield from (t for t in event.tokens if all(t in option.tokens for option in choices))
            else:
                yield from event.visible(context)


def opening_episodes(legacy: dict, episodes: dict) -> list[int]:
    """The opening references ArchiveBattleQuest IDs, not chapter or tape numbers."""
    refs = defaultdict(list)
    for eid, episode in episodes.items():
        for pos, _ in recording_battles(episode, legacy):
            refs[episode["entries"][pos]["archive_id"]].append(eid)
    result = []
    for row in procedure(legacy):
        if row["kind"] != 1:
            continue
        value = row["value"]
        if not re.fullmatch(r"[1-9]\d*", value) or len(refs[int(value)]) != 1:
            return []
        result.extend(refs[int(value)])
    return result


def legacy_counts(index) -> dict:
    if not index.legacy:
        return {}
    names = Counter(k.split(":")[0] for k in index.legacy)
    links = [s["legacy"] for s in index.steps.values() if s.get("legacy")]
    return {
        "legacy_links": {
            "records": dict(names),
            **level_counts(index.legacy),
            "steps": len(links),
            "steps_with_condition": sum(any("condition" in m for m in group) for group in links),
            "steps_with_performances": sum(
                any(b.tokens for m in group for b in linked_battles(index, m)) for group in links
            ),
            "opening_episodes": opening_episodes(index.legacy, index.episodes),
        }
    }
