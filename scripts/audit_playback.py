"""Re-verify an exported playback index and list missing links without reproducing dialogue."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import chain
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from zzz_story.playback.audit import replay_calls  # noqa: E402
from zzz_story.playback.branch_detours import (  # noqa: E402
    ROUTES,
    configured_path,
    detour_progress,
    interaction_checks,
    object_evidence,
)
from zzz_story.playback.branch_progress import _state, state_readers  # noqa: E402
from zzz_story.playback.city_effects import timeline_audit  # noqa: E402
from zzz_story.playback.city_letters import audit_invitations  # noqa: E402
from zzz_story.playback.city_timeline import task_city  # noqa: E402
from zzz_story.playback.condition_audit import (  # noqa: E402
    condition_gap_evidence as _condition_gap_evidence,
)
from zzz_story.playback.condition_audit import (
    condition_gap_reason as _condition_gap_reason,
)
from zzz_story.playback.condition_audit import path_proofs
from zzz_story.playback.detour_scenes import (  # noqa: E402
    DETOUR_MEDIA,
    checked_locations,
    detour_dialogue,
)
from zzz_story.playback.loading import loading_counts, loading_rows  # noqa: E402
from zzz_story.playback.message_threads import MESSAGES  # noqa: E402
from zzz_story.playback.older_catalog import catalog_audit  # noqa: E402
from zzz_story.playback.review import dialogue_review, unresolved_states  # noqa: E402
from zzz_story.playback.special_progress import parent_gates  # noqa: E402
from zzz_story.playback.storage import ALL_FILES, index_files, read_playback  # noqa: E402
from zzz_story.playback.tutorials import tutorial_counts  # noqa: E402
from zzz_story.playback.verification import verify_playback  # noqa: E402
from zzz_story.playback.visit_chats import OBSERVED  # noqa: E402
from zzz_story.reader import CorpusReader  # noqa: E402
from zzz_story.sources.city_modes import mode_counts  # noqa: E402
from zzz_story.story.index import QUEST_INDEX  # noqa: E402
from zzz_story.story.quests import QuestGraph  # noqa: E402
from zzz_story.story.routes import select_route  # noqa: E402
from zzz_story.writers import write_json  # noqa: E402


def _sequence_summary(index):
    """Keep the progress checks, without copying the two in-game item descriptions."""
    result = deepcopy(index.diagnostics.get("epilogue_sequence", {}))
    for clue in result.get("support", {}).get("pendant", {}).values():
        if isinstance(clue, dict):
            clue.pop("description", None)
    return result


def _detours(index, quests, corpus):
    """Report parent membership and observable checks separately from the main route."""
    result = {}
    needed = {line for t in DETOUR_MEDIA for line in index.media.get(t, {}).get("lines", ())}
    records = [r for r in corpus if r["line_id"] in needed]
    routes = {s: {r["line_id"]: r for r in select_route(records, s)} for s in ("M", "F")}
    for parent, _ in ROUTES.values():
        if not (path := configured_path(index, quests, parent)):
            continue
        progress = detour_progress(index, quests, path)
        client = progress.get("client", {})
        entry = dict(steps=path, entrance=progress["entrance"], runtime_order_verified=False,
                     checks={str(k): v["kind"] for k, v in progress["checks"].items()},
                     access=sorted(k for m in client.get("menus", ()) for k in (
                         [m["reader"]] if m["source"] == "AccessConfig" else [n for n, _ in m.get("menus", ())]
                     )),
                     menus=[[m["source"], m["reader"], m["access"]] for m in client.get("menus", ())],
                     interfaces=[[r["source"], r["reader"]] for r in client.get("interfaces", ())])
        if cargo := client.get("cargo"):
            entry["hollow"] = dict(mission=cargo["mission"], goals=[
                [s["step"], [e["event"] for e in s["events"]]] for s in cargo["steps"]
            ], battle_event=cargo["battle_event"], trigger_verified=False,
                text_keys=sorted(k for e in cargo["steps"][0]["events"] for k in e["texts"]))
        if feature := client.get("feature"):
            entry["feature"] = dict(id=feature["id"], journey=feature.get("journey", {}).get("id"),
                                    tips=[t["id"] for t in feature["tips"]],
                                    returning=[[a["id"], a["access"], a["kind"], a["target"]]
                                               for a in feature["returning"]])
        if links := progress.get("mission_entries"):
            entry["mission_entries"] = links
        if levels := progress.get("levels"):
            entry["optional_levels"] = [r["level"] for r in levels if r.get("optional_completion")]
        if targets := progress.get("rally_targets"):
            entry["rally_targets"] = targets
        if exit_info := progress.get("assessment"):
            entry["assessment"] = exit_info
        proof = detour_dialogue(index, quests, path, routes)
        entry["runtime_evidence"] = _runtime_evidence(index, path, progress, proof)
        result[str(parent)] = entry
    return result


def _detour_counts(detours):
    statuses = ("direct_script_call", "dialogue_scene_context", "state_or_object_config", "task_config_only")
    counts = Counter()
    seen = set()
    for row in detours.values():
        evidence = row["runtime_evidence"]
        if list(evidence) != list(map(str, row["steps"])) or seen.intersection(evidence):
            raise ValueError("独立委托审计重复或缺少步骤")
        seen.update(evidence)
        counts.update(item["status"] for item in evidence.values())
    if set(counts) - set(statuses):
        raise ValueError("独立委托审计分类不符")
    return dict(parents=len(detours), steps=len(seen), **{k: counts[k] for k in statuses})


def _readers(index, path, client):
    """Keep the expression with each reference. A test of an input is never its writer."""
    result = defaultdict(list)
    for key, rows in state_readers(index, set(path)).items():
        for row in rows:
            result[key].append({k: row[k] for k in ("source", "reader", "field", "state", "id", "kind")} |
                               {"expression": row["rule"]["expression"]})
    conditions = index.diagnostics.get("season_conditions", {})
    access = index.diagnostics.get("season_access", {})
    objects = (dict(source="object", reader=obj["tag"], rule=c["rule"])
               for obj in conditions.get("defaults", ()) for c in obj["checks"])
    for row in chain(conditions.get("gates", ()), access.get("gates", ()), objects, client.get("interfaces", ())):
        for term in row["rule"]["terms"]:
            if not (gate := _state(term)) or gate["step"] not in path:
                continue
            key = gate.pop("step")
            item = dict(source=row["source"], reader=row["reader"], expression=row["rule"]["expression"], **gate)
            if item not in result[key]:
                result[key].append(item)
    return result


def _call_sites(index, key):
    """Only attribute reachable, task-bound calls. Keep callback edges within each graph."""
    for link in task_city(index, key):
        flow = index.flows[link["flow"]]
        if flow["city"]["quests"] != [key] or flow.get("truncated"):
            continue
        paths = {r["path"] for r in index.steps[key]["city_events"] if r["flow"] == link["flow"]}
        if paths != set(range(len(flow["paths"]))) or not link["calls"]:
            continue
        yield link


def _script_actions(proof):
    """Report actions mandatory on both routes inside a comparison, without asserting a city trigger."""
    actions = {}
    for scene in proof.get("comparisons", ()):
        fields = ("at", "show", "position", "item", "shown")
        data = [{k: scene["routes"][side][k] for k in fields if k in scene["routes"][side]}
                for side in ("F", "M")]
        if data[0] and data[0] == data[1]:
            actions[scene["media"]] = data[0]
    shared = proof.get("shared") or {}
    if shared.get("kind") == "repair":
        fact = shared["routes"]["F"]
        if fact == shared["routes"]["M"]:
            game, note = shared["media"][1], shared["media"][3]
            actions[game] = {k: fact[k] for k in ("game", "npc", "at", "writes")}
            actions[note] = dict(item=fact["note"], shown=fact["shown"])
    return actions


def _runtime_evidence(index, path, progress, proof):
    client = progress.get("client", {})
    children = {row["step"]: row for row in client.get("children", ())}
    observed = {o["tag"]: o for o in object_evidence(index, path, client)}
    interactions = defaultdict(list)
    for link in interaction_checks(progress, observed):
        interactions[link["step"]].append(link)
    context = checked_locations(path, proof)
    actions = _script_actions(proof)
    reads = _readers(index, path, client)
    result = {}
    for key in path:
        step = index.steps[key]
        sites = list(_call_sites(index, key))
        calls = [t for link in sites for cue in link["calls"] for t in cue["calls"]]
        scenes = [t for t, owner in context.items() if owner == key]
        objects = [observed[tag] for tag in step["city_targets"]]
        rule = step["completion"]
        check = progress.get("checks", {}).get(key)
        if calls:
            status = "direct_script_call"
        elif scenes:
            status = "dialogue_scene_context"
        elif reads[key] or objects or check or rule["terms"]:
            status = "state_or_object_config"
        else:
            status = "task_config_only"
        row = dict(status=status, runtime_order_verified=False, trigger_verified=False,
                   direct_script_calls=calls, call_sites=sites, scene_context=scenes,
                   scene_actions={t: actions[t] for t in scenes if t in actions},
                   state_reads=reads[key], objects=objects)
        if key in OBSERVED:
            row["recording"] = OBSERVED[key]
        if key in interactions:
            row["interaction_checks"] = interactions[key]
        if rule["terms"]:
            row["completion"] = rule
        if check:
            row["check"] = check
        if check and check["kind"] == "invitation":
            row["invitation"] = {f: step["partner_invite"][f] for f in ("group", "terminal", "meeting")}
        if check and check["kind"] == "tutorial":
            group, = step["city_tutorial"]["groups"]
            row["tutorial"] = [[s["id"], s["size"]] for s in group["scripts"]]
        if check and check["kind"] == "desk":
            row["shared_check"] = [[r["source"], r["reader"]] for r in client.get("interfaces", ())
                                   if r["rule"] == rule]
        if child := children.get(key):
            for field in ("mission_refs", "listed"):
                if child.get(field):
                    row[field] = child[field]
        result[str(key)] = row
    return result


def audit(source: Path) -> dict:
    quests = f"lore/{QUEST_INDEX}"
    reader = CorpusReader(
        source,
        "story.jsonl",
        "supplement.jsonl",
        "extra.jsonl",
        MESSAGES,
        quests,
        *(f"lore/{name}" for name in ALL_FILES.values()),
    )
    summary = reader.manifest.get("playback", {})
    index = read_playback(reader.rows, summary, input_files=reader.manifest.get("files", {}))
    for key, filename in index_files(summary).items():
        if reader.digest("lore/" + filename) != summary["sha256"][key]:
            raise ValueError(f"播放索引文件与清单不符 {filename}")
    records = list(reader.rows(quests))
    graph = QuestGraph.from_records(records)
    quest_rows = {q["id"]: q for q in records}
    corpus = [list(reader.rows(f)) for f in ("story.jsonl", "supplement.jsonl", "extra.jsonl")]
    verify_playback(index, graph, *corpus, summary)
    detours = _detours(index, quest_rows, chain.from_iterable(corpus))
    del corpus
    gaps = {}
    gap_reasons = {}
    for key, step in index.steps.items():
        missing_terms = [t for t in step["completion"]["terms"] if t.get("incoming") == []]
        missing = [t["id"] for t in missing_terms]
        if missing:
            evidence = [_condition_gap_evidence(index, t, step=step) for t in missing_terms]
            reasons = [
                _condition_gap_reason(index, term, step=step, evidence=obs)
                for term, obs in zip(missing_terms, evidence, strict=True)
            ]
            gaps[str(key)] = {
                "condition_ids": missing,
                "other_paths": bool(list(index.incoming(key))),
                "reasons": reasons,
                "evidence": evidence,
            }
            for reason in reasons:
                gap_reasons[reason] = gap_reasons.get(reason, 0) + 1
    return {
        "version": reader.manifest.get("source_version"),
        "method": summary["method"],
        "status": summary["status"],
        "verified_files": summary["sha256"],
        "counts": summary["counts"],
        "missing_conditions_by_step": gaps,
        "missing_condition_reasons": gap_reasons,
        "condition_path_proofs": path_proofs(index),
        "parent_replay_gates": {
            str(key): {"steps": link.steps, "episodes": link.episodes}
            for key, link in parent_gates(index, quest_rows).items()
        },
        "replay_completion_paths": {
            token: {"step": hit.step, "condition": hit.condition, "callback": hit.callback, "paths": hit.paths}
            for token, hit in sorted(replay_calls(index).items())
        },
        "unresolved_suite_conditions": unresolved_states(index),
        "unresolved_dialogue": {k: m["dialogue_gap"] for k, m in index.media.items() if "dialogue_gap" in m},
        "dialogue_readings": dialogue_review(index),
        "partner_visits": audit_invitations(reader, index.steps, quest_rows),
        "older_catalog": catalog_audit(index),
        "special_catalog": index.diagnostics.get("special_catalog", {}),
        "chat_timelines": timeline_audit(index),
        "city_modes": mode_counts(index),
        "season_one": index.diagnostics.get("season_one", {}),
        "season_detours": detours,
        "season_detour_counts": _detour_counts(detours),
        "season_access": {
            key: len(value) if key in ("gates", "operands", "references", "mixed_tasks") else value
            for key, value in index.diagnostics.get("season_access", {}).items()
        },
        "city_objectives": {k: len(v) if isinstance(v, (dict, list)) else v
                            for k, v in index.diagnostics.get("city_objectives", {}).items()},
        "epilogue_route": index.diagnostics.get("epilogue_route", {}),
        "epilogue_sequence": _sequence_summary(index),
        "city_tutorials": tutorial_counts(
            s["city_tutorial"] for s in index.steps.values() if "city_tutorial" in s
        ),
        "city_guide_gates": tutorial_counts(
            {"groups": s["city_guide_gates"], "logic": "gate"}
            for s in index.steps.values()
            if "city_guide_gates" in s
        ),
        "city_photos": {
            str(key): {field: step["city_photo"][field] for field in ("condition", "group", "record", "target")}
            for key, step in index.steps.items()
            if "city_photo" in step
        },
        "loading": loading_counts(list(loading_rows(index))),
        "chapters": summary["chapters"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="从打包结果重新核对任务路径、演出和回放，报告不含台词。")
    parser.add_argument("source", type=Path, help="V2 语料包或提取目录")
    parser.add_argument("--output", type=Path, help="另存为 JSON，默认打印到终端")
    args = parser.parse_args(argv)
    try:
        if args.output and (
            args.output.suffix.lower() != ".json"
            or args.output.resolve() == args.source.resolve()
            or (args.source.is_dir() and args.output.resolve().is_relative_to(args.source.resolve()))
        ):
            raise ValueError("请将 JSON 报告写在输入语料之外")
        report = audit(args.source)
        if args.output:
            write_json(args.output, report)
            print(f"校验通过，已写入 {args.output}")
        else:
            print(json.dumps(report, ensure_ascii=False, indent=2))
    except (OSError, EOFError, ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
        print(f"播放索引复核失败：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
