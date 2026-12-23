"""Maintenance view of text and conditions not explained by the chapter's ordered paths."""

from collections import Counter, defaultdict
from dataclasses import dataclass, field

from ..story.model import SceneKey
from ..story.routes import select_route
from .archive import entry_kind
from .audit import replay_alignment
from .dialogue_graph import control_graph, reverse_order
from .evidence import Evidence
from .legacy_order import archive_matches, compare_pairs
from .level_dialogue import task_dialogue
from .plan import Chapter, gap_sources, line_groups
from .presentation import media_label
from .relations import Transitions

_DIALOGUE_GAPS = {
    "missing_text": "节点与原文未完全对应",
    "unreachable_text": "存在入口不可达的原文",
    "invalid_binding": "缺少完整的两视角脚本",
    "crossing_branches": "多个分支交叉，无法按层次展开",
    "unknown_target": "跳转目标未找到",
    "loop": "对话存在循环",
}


def dialogue_review(index: Evidence, chapters: set[str] | None = None) -> dict:
    """Count configurations, not assets or protagonists. Inspect reachable nodes only."""
    counts = Counter(projected=0, unresolved=0, open=0, repeats=0, messages=0)
    boundaries = {}
    for token, item in index.media.items():
        if chapters is not None and not any(s["chapter"] in chapters for s in item["scenes"]):
            continue
        if item.get("dialogue_gap"):
            counts["unresolved"] += 1
            continue
        if not item.get("dialogue"):
            continue
        counts["projected"] += 1
        flags = set()
        stops = {}
        for side in ("F", "M"):
            script = item["dialogue"][item["assets"][side]]
            nodes, links = control_graph(script["sections"], side)
            reasons = set()
            if item.get("special_missing_tail"):
                reasons.add("末段缺少原文")
            for address in reverse_order(links):
                node = nodes[address]
                if address == (-1, -1):
                    reasons.add("选项后续未绑定")
                if "boundary" in node:
                    reasons.add(node["boundary"])
                if "return" in node:
                    flags.add("repeats")
                if "message" in node:
                    flags.add("messages")
            if reasons:
                stops[side] = sorted(reasons)
        if stops:
            boundaries[token] = stops
            flags.add("open")
        counts.update(flags)
    counts["total"] = counts["projected"] + counts["unresolved"]
    return {"counts": dict(counts), "boundaries": boundaries}


def unresolved_states(index: Evidence) -> dict[int, dict]:
    """Describe outgoing switches for an unobserved target without making it reachable."""
    missing = {
        term["id"]: (term["group"], term["suite"])
        for step in index.steps.values()
        for term in step["completion"]["terms"]
        if "suite" in term and term.get("incoming") == []
    }
    if not missing:
        return {}
    groups = {group for group, _ in missing.values()}
    flows = [f for f in index.flows.values() if f["group"] in groups]
    declared = {(f["group"], s) for f in flows for s in f["declared_suites"]}
    refs = Transitions.build(flows, declared).incoming
    destinations = defaultdict(set)
    sources = defaultdict(set)
    for state, items in refs.items():
        for ref in items:
            start = index.flows[ref["flow"]]["suite"]
            if start:
                sources[state].add(start)
                destinations[state[0], start].add(state[1])
    results = {}
    for key, (group, suite) in missing.items():
        trail = [suite]
        alternatives = []
        while len(options := destinations[group, trail[-1]]) == 1:
            target = next(iter(options))
            if target in trail:
                break
            trail.append(target)
            alternatives = sorted(sources[group, target].difference(trail))
            if alternatives:
                break
        results[key] = {
            "group": group,
            "target_declared": (group, suite) in declared,
            "outgoing_chain": trail,
            "other_sources_at_end": alternatives,
        }
    return results


def _state_note(state: dict) -> str:
    if not state["target_declared"]:
        return "已索引脚本中未找到该组的目标状态声明。"
    chain = state["outgoing_chain"]
    if len(chain) == 1:
        return "目标状态已声明，未确定其入口。"
    label = "能看到从目标状态出发的切换 " + " → ".join(map(str, chain))
    if alternate := state["other_sources_at_end"]:
        label += "。另有 " + "、".join(f"{s} → {chain[-1]}" for s in alternate)
    return label + "。这些切换无法证明玩家进入了目标状态。"


def _pair_notes(index: Evidence, issues: list[dict], legacy: list[dict] = ()) -> list[str]:
    reasons = {
        "ambiguous": "存在相反路径",
        "missing": "至少一项缺少任务链定位",
        "separate_events": "缺少事件间先后依据",
        "conflict": "与任务路径相反",
    }
    matched = {}
    for pair in legacy:
        eid, pos = pair["episode"], pair["position"]
        tokens = [v["media"] for v in index.episodes[eid]["entries"]]
        a, b = tokens[pos : pos + 2]
        if tokens.count(a) == tokens.count(b) == 1:
            matched[eid, a, b] = pair
    local, pending, old = [], [], []
    for issue in issues:
        names = [media_label(index.media[issue[k]], True) for k in ("before", "after")]
        label = f"- `{issue['episode']}`　{' → '.join(names)}"
        notes = []
        if pair := matched.get((issue["episode"], issue["before"], issue["after"])):
            evidence = "战斗 " + "、".join(map(str, pair["battles"]))
            if pair["status"] == "agrees" and issue["status"] == "missing" and "local_reverse" not in issue:
                old.append(label + "　" + evidence)
                continue
            verdict = {"conflict": "逆序", "ambiguous": "先后未定", "agrees": "同序"}[pair["status"]]
            notes.append(f"{evidence} · {verdict}")
        for key, direction in (("local_forward", "同序"), ("local_reverse", "逆序")):
            if witness := issue.get(key):
                flow = index.flows[witness["flow"]]
                a, b = witness["positions"]
                notes.append(
                    f"{direction}证据 `{flow['id']}` 第 {witness['path'] + 1} 条路径，第 {a + 1}、{b + 1} 次调用"
                )
        if issue["status"] == "missing" and "local_forward" in issue and "local_reverse" not in issue:
            local.append(label + "　" + notes[0])
            continue
        if condition := issue.get("when_continuous"):
            verdict = "与回放同序" if condition == "agrees" else "与回放逆序"
            notes.append(f"若直接承接前一步状态，{verdict}")
        pending.append("　".join([label, reasons[issue["status"]], *notes]))
    result = []
    if old:
        result.extend([f"## 同一场战斗内先后吻合 · {len(old)}", "", "仍需核实玩家经过的触发条件。", "", *old, ""])
    if local:
        result.extend([f"## 同一事件内先后吻合，任务位置待核查 · {len(local)}", "", *local, ""])
    return [*result, f"## 先后仍需核查的回放相邻条目 · {len(pending)}", "", *pending]


@dataclass(frozen=True, slots=True)
class Unplaced:
    """Keep partial evidence out of the primary line-to-step coverage figure."""

    missing: set[str]
    replay: dict[str, list[tuple[int, int]]]
    city: dict[str, list[int]]
    ongoing: dict[str, list[int]] = field(default_factory=dict)
    interactions: dict[str, list[int]] = field(default_factory=dict)

    @property
    def remaining(self) -> set[str]:
        return self.missing.difference(self.replay, self.city, self.ongoing, self.interactions)


def unplaced(index: Evidence, plan: Chapter, story: list[dict]) -> Unplaced:
    keys = plan.keys(index)
    missing = line_groups(index, keys, story)["unplaced"]
    replay = defaultdict(list)
    city = defaultdict(list)
    for eid in plan.episodes:
        for pos, entry in enumerate(index.episodes[eid]["entries"]):
            if token := entry["media"]:
                for line in set(index.media[token]["lines"]) & missing:
                    replay[line].append((eid, pos))
    for key in keys:
        for clue in index.steps[key].get("city_clues", ()):
            for line in set(index.media[clue["media"]]["lines"]) & missing:
                if line not in replay and key not in city[line]:
                    city[line].append(key)
    ongoing = defaultdict(list)
    interactions = defaultdict(list)
    remaining = missing.difference(replay, city)
    for cue in task_dialogue(index, keys):
        if cue.get("followup"):
            continue
        uses = interactions if cue.get("macro") else ongoing
        for line in remaining.intersection(index.media[cue["media"]]["lines"]):
            if cue["event"] not in uses[line]:
                uses[line].append(cue["event"])
    return Unplaced(
        missing,
        dict(replay),
        dict(city),
        dict(ongoing),
        {k: v for k, v in interactions.items() if k not in ongoing},
    )


def gaps_report(
    index: Evidence,
    plan: Chapter,
    story: list[dict],
    side: str | None,
    dialogue: bool,
    *,
    locations: Unplaced | None = None,
    include_events: bool = True,
) -> str:
    keys = plan.keys(index)
    locations = locations or unplaced(index, plan, story)
    missing = locations.missing
    media, breakdown = gap_sources(index, missing)
    rows = [r for r in story if r["line_id"] in missing]
    groups = defaultdict(list)
    for row in rows:
        groups[SceneKey.from_record(row)].append(row)
    result = [
        f"# {story[0]['chapter_label']} · 待核查",
        "",
        f"未定位 {len(missing)} / {len(story)} 行主线原文，涉及 {len(groups)} 个文本场景。按双主角原始行 ID 统计。",
        "",
        f"其中 {len(locations.replay)} 行能在本章回放中找到，另有 {len(locations.city)} 行关联主城场景，"
        f"{len(locations.ongoing)} 行有委托战斗内的行进对白调用，{len(locations.interactions)} 行有关卡交互或脚本调用，其余 {len(locations.remaining)} 行缺少这些线索。"
        "回放位置和场景线索不能证明触发步骤，战斗中的行进对白也可能被跳过。",
        "",
        f"脚本或回放另有引用 {breakdown['referenced']} 行，仅匹配演出配置 {breakdown['registry_only']} 行，"
        f"没有匹配到演出 {breakdown['no_match']} 行。仅有配置的原文未计入任务路径。",
        "",
    ]
    if include_events:
        result.extend(_event_gaps(index, plan, keys))
    chapter = story[0]["chapter"]
    unresolved = [
        m
        for m in index.media.values()
        if m.get("dialogue_gap") and any(s["chapter"] == chapter for s in m["scenes"])
    ]
    if unresolved:
        result.extend(["", f"## 尚未还原内部顺序的对话 · {len(unresolved)}", ""])
        for item in unresolved:
            why = _DIALOGUE_GAPS.get(item["dialogue_gap"], item["dialogue_gap"])
            result.append(f"- `{item['id']}`　{media_label(item)} · {why}")
    boundaries = dialogue_review(index, {chapter})["boundaries"]
    if boundaries:
        result.extend(["", f"## 能展开原文，但有后续未确定的对话 · {len(boundaries)}", ""])
        for token, sides in boundaries.items():
            detail = "，".join(
                name + "视角" + "、".join(sides[side])
                for side, name in (("F", "铃"), ("M", "哲"))
                if side in sides
            )
            result.append(f"- `{token}`　{media_label(index.media[token])} · {detail}")
    result.extend(["", "## 未定位的主线原文", ""])
    by_kind = Counter(r["family"] for r in rows)
    if rows:
        result.extend([" · ".join(f"{k} {n} 行" for k, n in by_kind.most_common()), ""])
    shown = {r["line_id"] for r in select_route(story, side)} if dialogue else set()
    for scene, records in groups.items():
        refs = sorted({t for r in records for t in media.get(r["line_id"], ())})
        labels = []
        for registered, name in ((False, "脚本或回放引用"), (True, "仅匹配配置")):
            ids = [t for t in refs if bool(index.media[t].get("registry_only")) == registered]
            if ids:
                labels.append(name + " " + "、".join(f"`{t}`" for t in ids))
        unmatched = sum(r["line_id"] not in media for r in records)
        if unmatched:
            labels.append(f"{unmatched} 行没有匹配到演出")
        label = "，".join(labels)
        episodes = sorted({p for r in records for p in locations.replay.get(r["line_id"], ())})
        tasks = sorted({k for r in records for k in locations.city.get(r["line_id"], ())})
        if episodes:
            label += "。回放位置 " + "、".join(
                f"《{index.episodes[eid]['name']}》 `{eid}` 第 {pos + 1} 项" for eid, pos in episodes
            )
        if tasks:
            label += "。主城场景关联任务 " + "、".join(f"`{k}`" for k in tasks)
        battles = sorted({k for r in records for k in locations.ongoing.get(r["line_id"], ())})
        if battles:
            label += "。行进对白关联战斗 " + "、".join(f"`{k}`" for k in battles)
        interactions = sorted({k for r in records for k in locations.interactions.get(r["line_id"], ())})
        if interactions:
            label += "。关卡交互关联战斗 " + "、".join(f"`{k}`" for k in interactions)
        result.extend(
            [
                f"### {scene.family} / {scene.scene} · {len(records)} 行",
                "",
                f"{label}。首个来源键 `{records[0]['source_key']}`。",
                "",
            ]
        )
        for row in records:
            if row["line_id"] in shown:
                result.append(f"- `{row['line_id']}`　{row['text']}")
        if dialogue:
            result.append("")
    return "\n".join(result).rstrip()


def _event_gaps(index: Evidence, plan: Chapter, keys: list[int]) -> list[str]:
    pairs = replay_alignment(index, plan)
    terms = [
        (k, term) for k in keys for term in index.steps[k]["completion"]["terms"] if term.get("incoming") == []
    ]
    result = [f"## 未匹配的条件项 · {len(terms)}", ""]
    states = unresolved_states(index) if terms else {}
    for key, term in terms:
        result.append(f"- 任务 `{key}`　条件 `{term['id']}`　`{term['arguments']}`")
        if state := states.get(term["id"]):
            result.extend(["", "  " + _state_note(state)])
    unknown = [
        f"- 《{index.episodes[eid]['name']}》 `{eid}` 第 {pos} 项　`{entry['archive_id']}`"
        for eid in plan.episodes
        for pos, entry in enumerate(index.episodes[eid]["entries"], 1)
        if entry_kind(index, entry) == "Unknown"
    ]
    if unknown:
        result.extend(["", f"## 未匹配到演出或战斗的回放位置 · {len(unknown)}", "", *unknown])
    hits = archive_matches(index, plan.episodes, keys)
    orders = compare_pairs(index, plan.episodes, hits)
    return [*result, "", *_pair_notes(index, pairs["review"], orders)]
