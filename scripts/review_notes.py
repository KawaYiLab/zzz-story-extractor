"""Bind manual reading suggestions only to the same tasks and routed source text."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from itertools import pairwise

from zzz_story.playback.city_route import all_paths, speech
from zzz_story.playback.city_travel import _adjacent
from zzz_story.playback.epilogue_route import reviewed_digest
from zzz_story.playback.voice import reading

from .city_review import SIDES, scene_links


@dataclass(frozen=True)
class Comparison:
    steps: tuple[int, ...]
    title: str
    note: str
    media: tuple[int, ...]
    actor: tuple[int, int] | None = None
    bridge: tuple[int, int, int] | None = None
    joins_at: int | None = None
    reference: dict | None = None
    source_chapter: str | None = None

    @property
    def tokens(self):
        return [f"perform:{n}" for n in self.media]


def prior_notes(rows, scenes):
    """Reuse the original checked observations, with their sources and branch labels."""
    for row in rows:
        if not row.get("context_only") or row.get("trigger_verified") is not False:
            continue
        if "scenes" in row:
            for scene in row["scenes"]:
                yield Comparison(
                    (row["step"],),
                    scene["label"],
                    row["note"],
                    (int(scene["media"].removeprefix("perform:")),),
                    reference=dict(sources=row["sources"], mode=scene["mode"]),
                )
        elif row["media"] not in scenes:
            yield Comparison(
                tuple(k if isinstance(k, int) else k["step"] for k in row["tasks"]),
                row["action"],
                row["evidence"],
                (int(row["media"].removeprefix("perform:")),),
                joins_at=row.get("joins_at"),
                reference=dict(
                    sources=[row[k] for k in ("source", "guide_source") if k in row]
                ),
            )


def fingerprint(notes, tasks, index, corpus):
    # Include the route script as well as its text. A changed branch, target
    # or shared scene must invalidate the corresponding editorial guidance.
    keys = sorted({step for note in notes for step in note.steps})
    media = {token for note in notes for token in note.tokens}
    media.update(f"perform:{note.bridge[0]}" for note in notes if note.bridge)
    if not media <= index.media.keys() or not set(keys) <= tasks.keys():
        return None
    payload = [
        reviewed_digest(index, corpus, media),
        [
            [
                k,
                tasks[k]["title"],
                tasks[k].get("city_targets"),
                tasks[k].get("city_path"),
            ]
            for k in keys
        ],
        [
            [
                token,
                sorted(
                    p["sha256"] for p in index.media[token].get("dialogue", {}).values()
                ),
            ]
            for token in sorted(media)
        ],
    ]
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def _bridge(note, tasks, index):
    media, here, following = note.bridge
    source, dest = (tasks[k] for k in note.steps)
    token = f"perform:{media}"
    if (
        source["city_targets"] != [here]
        or dest["city_targets"] != [following]
        or token not in source["scene_media"]
        or not index.media[token].get("scenes")
        or index.media[token]["scenes"] != index.media[note.tokens[0]]["scenes"]
    ):
        return None
    shared = all_paths(index, token, "show", here)
    if shared != all_paths(index, token, "show", following):
        return None
    return dict(
        media=token,
        steps=list(note.steps),
        shown=[here, following],
        at=shared,
        scenes=index.media[token]["scenes"],
        scope="same_node",
    )


def _candidate(note, token, tasks, locations, index, routes, effects):
    loc = locations.get(token)
    chapter = note.source_chapter or tasks[note.steps[0]]["chapter"]
    if (
        not loc
        or loc[0] != chapter
        or loc[1] not in (chapter + "-unplaced", "older")
        or loc[3]["media"] != token
        or loc[3].get("mode", "dialogue") != "dialogue"
    ):
        return None
    item = index.media[token]
    row = loc[3]
    witness = {}
    for side in SIDES:
        lines = reading(item, routes[side], side)
        if not lines or [r["line_id"] for r in lines] != row["routes"].get(side):
            return None
        if note.actor:
            step, tag = note.actor
            objects = tasks[step].get("city_objective", {}).get("objects", ())
            obj = next((o for o in objects if o["tag"] == tag), None)
            if not obj or not obj.get("avatar_key"):
                return None
            witness[side] = speech(item, routes[side], side, lines, obj)
    sources = [
        dict(file="older.jsonl", chapter=chapter, anchor=row["anchor"], media=token)
        if loc[1] == "older"
        else dict(file="unplaced.jsonl", chapter=chapter, part=row["part"], media=token)
    ]
    if token in effects:
        sources.append(dict(file="city-actions.jsonl", media=token))
    contact = _contact(index, token, [tasks[k] for k in note.steps])
    return dict(
        media=token,
        sources=sources,
        links=scene_links(loc),
        routes=row["routes"],
        context_only=True,
        trigger_verified=False,
        effects=effects.get(token, {}),
        **({"contact": contact} if contact else {}),
        **({"speech": witness} if witness else {}),
    )


def _contact(index, token, steps):
    """A shared look can survive a second actor's entry. Keep the latter visible too."""
    item = index.media[token]
    if item.get("kind") != "Chat" or not item.get("dialogue"):
        return []
    targets = {tag for step in steps for tag in step.get("city_targets", ())}
    result = []
    for action in ("enter", "look"):
        candidates = {
            mark[3]
            for proof in item["dialogue"].values()
            for mark in proof.get("city_marks", ())
            if mark[2] == action
        }
        for tag in sorted(candidates):
            try:
                at = all_paths(index, token, action, tag)
            except ValueError:
                continue
            result.append(
                dict(action=action, tag=tag, at=at, matches_target=tag in targets)
            )
    return result if any(r["matches_target"] for r in result) else []


def _steps_match(note, tasks):
    if note.joins_at is None:
        return all(_adjacent(tasks, a) == b for a, b in pairwise(note.steps))
    target = tasks.get(note.joins_at)
    return (
        target is not None
        and len(set(note.steps)) == len(note.steps) > 1
        and set(target["city_path"]["previous"]) == set(note.steps)
        and all(
            tasks[k]["city_path"]["next"] == [note.joins_at]
            and tasks[k]["parent"] == target["parent"]
            for k in note.steps
        )
    )


def attach_notes(notes, digest, records, locations, index, corpus, routes, effects):
    tasks = {
        r["step"]: r
        for r in records
        if r["record_type"] == "task" and not r.get("route")
    }
    if not digest or fingerprint(notes, tasks, index, corpus) != digest:
        return
    for note in notes:
        if not _steps_match(note, tasks):
            continue
        try:
            cues = [
                _candidate(note, t, tasks, locations, index, routes, effects)
                for t in note.tokens
            ]
            bridge = _bridge(note, tasks, index) if note.bridge else None
        except ValueError:
            continue
        if not all(cues) or (note.bridge and not bridge):
            continue
        suggestion = dict(
            title=note.title,
            note=note.note,
            steps=list(note.steps),
            method="manual_review",
            context_only=True,
            trigger_verified=False,
            scenes=cues,
            **({"joins_at": note.joins_at} if note.joins_at else {}),
            **({"reference": note.reference} if note.reference else {}),
            **({"shared_visibility": bridge} if bridge else {}),
        )
        tasks[note.steps[0]].setdefault("comparisons", []).append(suggestion)
