"""Lossless references from the finale reading to the two source routes.

The order fields below are positions on the page. They are deliberately
separate from script dependencies and from the player's choice of a path.
"""

from __future__ import annotations

from ..clean import clean_text
from .city_effects import reading_decision
from .city_route import require
from .epilogue_view import option_groups, scene_heading
from .voice import reading


def line_locations(windows):
    """Index actual source IDs, including separately stored loading pages and aliases."""
    locations = {}

    def add(keys, row, token, kind):
        place = dict(step=row["step"], media=token, kind=kind)
        for key in keys:
            require(locations.setdefault(key, place) == place, "顺读原文出现在不同位置")

    for row in windows:
        for block in row["blocks"]:
            for scene in block["scenes"]:
                token = scene["media"]
                for side, ids in scene["routes"].items():
                    add(ids, row, token, block["kind"])
                    add(scene.get("alternate_routes", {}).get(side, ()), row, token, "same_text")
                    add((tip["line_id"] for tip in scene.get("loading", {}).get(side, ())), row, token, "loading")
        if extra := row.get("separate", {}).get("extra"):
            for ids in extra["routes"].values():
                add(ids, row["separate"], extra["media"], "separate")
    return locations


def _line(row):
    # Never include editorial labels, branch summaries, technical keys or numbering in the text.
    result = {k: row[k] for k in ("line_id", "source_key", "line_type", "text", "speaker") if row.get(k)}
    result["depth"] = row.get("_depth", 0)
    for name in ("choice", "unbound", "address", "gates", "bubble", "before"):
        if value := row.get("_" + name):
            result[name] = value
    return result


def routed_lines(view, scene):
    token, side = scene["media"], view.side
    lines = reading(view.index.media[token], view.lines, side)
    require([r["line_id"] for r in lines] == scene["routes"][side], "顺读的原文顺序不一致")
    result, tips = [], []
    for row in lines:
        result.append(_line(row))
        for depth, note in row.get("_after", ()):
            if isinstance(note, dict) and "loading" in note:
                page = note["loading"]
                key = page.get("lines", {}).get(side)
                tips.append((key, page["transition"], tuple(page["at"])))
                result.append(dict(
                    line_id=key,
                    source_key=page["source_key"],
                    line_type="loading",
                    text=clean_text(page["text"], side).text,
                    depth=depth,
                    transition=page["transition"],
                ))
            else:
                result[-1].setdefault("after", []).append([depth, note])
    expected = [(v["line_id"], v["transition"], tuple(v["at"])) for v in scene.get("loading", {}).get(side, ())]
    require(sorted(tips, key=str) == sorted(expected, key=str), "顺读转场和脚本不一致")
    return result


def attach_decision(view, result, cue=None):
    """Keep actions on this occurrence, not the following row or a similarly worded option."""
    if result["kind"] != "Chat":
        return
    item = view.index.media[result["media"]]
    if not (decision := reading_decision(item, view.side, cue)):
        return
    if option := decision.get("option"):
        hits = [line for line in result["lines"] if line.get("choice") == option["choice"]
                and list(line["address"]) == option["at"] and line["source_key"] == option["source_key"]]
        require(len(hits) == 1, "选择结果未指向当前主角的唯一选项")
        option["line_id"] = hits[0]["line_id"]
    result["decision"] = decision


def _placement(facts):
    for key, placement in (
        ("field", "level_context"), ("between", "battle_interval"), ("city_call", "city_script"),
        ("battle", "battle"), ("after_battle", "after_battle"), ("replay", "replay"),
        ("review", "manual_review"), ("walkthrough_only", "walkthrough_only"),
        ("scene_step", "city_context"), ("conditional_opening", "conditional_opening"),
        ("same_text", "same_text"), ("choice", "choice"), ("success_context", "success_context"),
    ):
        if key in facts:
            return placement
    return "unclassified"


def reading_rows(view, windows):
    """One scene per protagonist with branch-local text, never an implied next call."""
    for i, row in enumerate(windows):
        context = dict(
            chapter="Chapter070",
            route=view.side,
            context_only=True,
            section=row["position"],
            title=row["title"],
            steps=row["steps"],
            parents=list(dict.fromkeys(t["parent"] for t in row["tasks"])),
            link=f"Chapter070-route-{view.side}.md#route-{row['step']}",
        )
        if i:
            context["previous_section"] = windows[i - 1]["position"]
        if i + 1 < len(windows):
            context["next_section"] = windows[i + 1]["position"]
        for b, block in enumerate(row["blocks"], 1):
            groups = {}
            if block["kind"] == "options":
                for title, cues in option_groups(row["step"], block["scenes"]):
                    groups.update((cue["media"], title) for cue in cues)
            for n, scene in enumerate(block["scenes"], 1):
                token, facts = scene["media"], scene["facts"]
                role = facts.get("review", {}).get("role")
                result = dict(
                    **context,
                    block=b,
                    position=n,
                    media=token,
                    kind=scene["kind"],
                    evidence=list(facts),
                    placement=_placement(facts),
                    lines=routed_lines(view, scene),
                )
                attach_decision(view, result)
                if replay := facts.get("replay"):
                    result["archive"] = dict(
                        episode=replay["episode"], position=replay["position"],
                        archive_id=replay["entry"]["archive_id"], replay_gate=replay.get("unlock"),
                    )
                if "field" in facts:
                    result["level"] = facts["field"]
                if role:
                    result["role"] = role
                if role == "reported":
                    result["required"] = None
                if block.get("folded"):
                    result["folded"] = True
                    result["conditional"] = True
                if title := groups.get(token) or block.get("title"):
                    result["group"] = title
                label = scene_heading(view, token)
                if role or label.startswith("《"):
                    result["scene"] = label
                if alternate := facts.get("same_text"):
                    result["same_text"] = alternate
                yield result


def remainder(original, pending, locations):
    """Every local source row must be either accounted for or still accessible by link."""
    original = {r["line_id"]: r for r in original}
    remaining = original.keys() - locations.keys()
    result = []
    seen = set()
    for row in pending:
        if row["chapter"] != "Chapter070":
            continue
        ids = [k for k in row["lines"] if k in remaining]
        if not ids:
            continue
        require(seen.isdisjoint(ids), "尾音顺读待定位原文重复")
        seen.update(ids)
        result.append(dict(part=row["part"], media=row["media"], lines=ids, first=original[ids[0]]["text"]))
    require(seen == remaining, "尾音顺读仍有原文无法反查")
    return result


def remainder_links(side, entries):
    """Link to the unplaced lines without introducing additional narrative scenes."""
    if not entries:
        return []
    scripts = [e for e in entries if e["media"]]
    loose = [e for e in entries if not e["media"]]
    total = sum(len(e["lines"]) for e in entries)
    body = [
        f"<details><summary>另有 {total} 行原文未放入顺读</summary>",
        "",
        "下面的片段还没有可靠的播放位置。相似的转场、同一句话的另一条记录都可能出现在这里。",
        "",
    ]
    for title, parts in (("独立对白与行进语音", scripts), ("零散旁白", loose)):
        if not parts:
            continue
        body.extend([f"**{title}**", ""])
        for item in parts:
            first = " ".join(clean_text(item["first"], side).text.split())
            label = first if len(first) <= 28 else first[:28].rstrip("…") + "…"
            label = label.replace("[", r"\[").replace("]", r"\]")
            path = f"Chapter070-unplaced-{side}.md#part-{item['part']}"
            body.append(f"- [{label}]({path})　{len(item['lines'])} 行")
        body.append("")
    return [*body, "</details>", ""]
