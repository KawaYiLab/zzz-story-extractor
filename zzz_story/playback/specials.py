"""Season-one special tapes. Their dialogue is stored outside the numbered main text catalogs."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from .archive import tape_groups
from .city_effects import actions_for
from .city_view import city_chats
from .plan import Chapter, gate
from .reading_links import city_anchor, city_navigation, task_anchor
from .special_comparisons import comparison_label, comparison_note
from .special_progress import progress, reference
from .tracks import threshold
from .voice import reading


@dataclass(slots=True)
class Special:
    chapter: str
    name: str
    before: str
    following: str
    plan: Chapter
    entry: list[int]
    exit: int
    bridge: int | None = None


def _pack_plan(index, episodes):
    # Replays name a single tape pack. Each unlock must independently
    # resolve to an objective inside the pack. Never infer this from an ID.
    first = index.episodes[episodes[0]]
    groups = first["tape"]["resource_groups"]
    if len(groups) != 1:
        return None
    members = {k for k, s in index.steps.items() if s.get("parent") and s.get("resource_groups") == groups}
    if not members or any(e not in index.steps or gate(index.steps[e]) not in members for e in episodes):
        return None
    chains = defaultdict(list)
    for k, s in index.steps.items():
        if k in members:
            chains[s["chain"]].append(k)
    if any(k not in members and s["chain"] in chains for k, s in index.steps.items()):
        return None
    tracks = []
    for keys in chains.values():
        seq = sorted(keys, key=lambda k: index.steps[k]["offset"])
        if any(index.steps[k]["subquests"] for k in seq):
            return None
        tracks.append(seq)
    return Chapter(tracks, [], episodes)


def _exit(index, keys, parents, targets):
    matches = []
    by_parent = defaultdict(list)
    for k, s in index.steps.items():
        if s["parent"]:
            by_parent[s["parent"]].append(k)
    for target in targets:
        parent = threshold(index.steps[target]["activation"])
        if parent in parents or parent in keys:
            matches.append((target, None))
        elif parent and len(by_parent[parent]) == 1:
            # A short intermission can be outside both packs. Require its
            # entire parent to be this one step and its activation to name
            # the actual preceding step or parent.
            k = by_parent[parent][0]
            bridge = index.steps[k]
            if (
                bridge["open_start"]
                and bridge["open_end"]
                and not bridge["resource_groups"]
                and threshold(bridge["activation"]) in keys | parents
            ):
                matches.append((target, k))
    return matches[0] if len(matches) == 1 else (None, None)


def specials(index, chapters: dict[str, list[int]]):
    """Accept a special only between two main chapters that validate both of its boundaries."""
    found = {}
    names = list(chapters)
    for episodes in tape_groups(index).values():
        tape = index.episodes[episodes[0]]["tape"]
        if not tape["name_key"].endswith("_ova") or not tape["name"]:
            continue
        plan = _pack_plan(index, episodes)
        if not plan:
            continue
        keys = set(plan.keys(index))
        if any(keys.intersection(ids) for ids in chapters.values()):
            continue
        parents = {index.steps[k]["parent"] for k in keys}
        for left, right in zip(names, names[1:]):
            prior = {index.steps[k]["parent"] for k in chapters[left]} - {None}
            starts = [k for k in plan.keys(index) if threshold(index.steps[k]["activation"]) in prior]
            if not starts:
                continue
            target, bridge = _exit(index, keys, parents, chapters[right])
            if not target:
                continue
            if bridge:
                plan.independent.append(bridge)
            if left in found:
                raise ValueError("同一章节边界存在多盘独家视界，尚不能确认顺序")
            found[left] = Special(f"Tape{tape['id']}", tape["name"], left, right, plan, starts, target, bridge)
            break
    return [found[n] for n in names if n in found]


def special_rows(index, book, chats, routes):
    """Preserve branch occurrences, not just distinct text keys or catalog order."""
    tape = index.episodes[book.plan.episodes[0]]["tape_id"]
    points = progress(index, tape)
    linked = {token: row for row in chats for token in (row["media"], *row.get("aliases", ()))}
    for token, item in index.media.items():
        if item.get("special_tape") != tape:
            continue
        source = linked.get(token)
        sources = [
            {**s, **({"progress": points[s["step"]]} if s["step"] in points else {})}
            for s in (source["sources"] if source else [])
        ]
        if item.get("registry_only") is not True or (
            item.get("special_contact") and {v["step"] for v in sources} != {item["special_contact"]["step"]}
        ):
            raise ValueError(f"独家视界补读与主城线索不符 {token}")
        display = {side: reading(item, rows, side) for side, rows in routes.items()}
        ids = {side: [r["line_id"] for r in rows] for side, rows in display.items()}
        if not ids["F"] or not ids["M"] or set(ids["F"] + ids["M"]) != set(item["lines"]):
            raise ValueError(f"独家视界补读缺少原文 {token}")
        record = {
            "chapter": book.chapter,
            "tape": tape,
            "media": token,
            "kind": item["kind"],
            "registry_only": True,
            "context_only": True,
            "sources": sources,
            "anchor": city_anchor(source["media"]) if source else "special-" + token.replace(":", "-"),
            "routes": ids,
        }
        if "bubble" in item:
            record["timing"] = {side: [r["_bubble"] for r in rows] for side, rows in display.items()}
        if source and source.get("progress_window"):
            record["progress_window"] = source["progress_window"]
        if "random_menu" in item:
            record["random_menu"] = True
        if "special_missing_tail" in item:
            record["missing_tail"] = item["special_missing_tail"]
        if shared := item.get("special_shared"):
            record["shared_main_lines"] = shared
            record["actions"] = [a for side, rows in routes.items() for a in actions_for(item, side, rows)]
        if match := item.get("special_comparison"):
            if sources or match["step"] not in book.plan.keys(index):
                raise ValueError("任务对照越过了独家视界的任务范围或与现场线索重复")
            record["comparison"] = {**match, "progress": points.get(match["step"], {})}
        yield record


def _task_links(view, chats):
    """Group parallel conversations under their objective without ordering the actors."""
    result = defaultdict(list)
    for chat in chats:
        for source in chat["sources"]:
            names = dict.fromkeys(a["display_name"] for a in source["actions"] if a.get("display_name"))
            title = "、".join(names)
            links = result[source["step"]]
            if not title or any(c in title for c in "[]<>\n\r"):
                title = f"对白 {len(links) + 1}"
            links.append(f"[{title}](#{city_anchor(chat['media'])})")
    for step, links in result.items():
        title = " ".join(view.title(step).removeprefix("[独家视界]").split())
        yield f"- [{title}](#{task_anchor(step)})　" + " · ".join(links)


def _by_replay(plan, index, points):
    """Group a reading aid by the game's replay order, preserving ties within a track."""
    positions = {eid: rank for rank, eid in enumerate(plan.episodes)}

    def position(step):
        point = points[step]
        for key, delta in (("at", 0), ("before", -1), ("after", 1)):
            gates = [positions[e] for e in point.get(key, ()) if e in positions]
            if gates:
                return (max(gates) if key == "after" else min(gates)), delta
        return len(positions), 0

    return sorted((step for step in plan.keys(index) if step in points), key=position)


def _replay_links(view, book, catalog):
    """Offer nearby objectives, never insert a conversation between replay entries."""
    points = {}
    labels = defaultdict(dict)
    for entry in catalog:
        refs = [entry["comparison"]] if "comparison" in entry else entry["sources"]
        for ref in refs:
            if point := ref.get("progress"):
                step = ref["step"]
                points[step] = point
                if "comparison" in entry:
                    labels[step][comparison_label(ref)] = None
                else:
                    for action in ref.get("actions", ()):
                        if name := action.get("display_name"):
                            labels[step][name] = None
    if not points:
        return {}
    groups = defaultdict(lambda: defaultdict(list))
    for step in _by_replay(book.plan, view.index, points):
        title = " ".join(view.title(step).removeprefix("[独家视界]").split())
        if labels[step] and "·" in title:
            # Several consecutive goals have identical headings. Show which
            # conversation is available, plus the first outstanding subgoal.
            part = title.split("·")[1].strip()
            title = "、".join(labels[step]) + ("（" + part + "）" if part else "")
        title = title.replace("[", "［").replace("]", "］")
        for field, label in (("before", "目标之前"), ("at", "同一目标"), ("after", "目标之后")):
            for eid in points[step].get(field, ()):
                groups[eid][label].append(f"[{title}](#{task_anchor(step)})")
    return groups


def _comparisons(view, book, catalog):
    by_step = defaultdict(list)
    for row in catalog:
        if link := row.get("comparison"):
            by_step[link["step"]].append(row)
    if not by_step:
        return []
    result = [
        "### 任务对照",
        "",
        "按相关回放的解锁目标查找。尚未确认这些步骤会直接启动对应对白，转场请求也不保证玩家已到达。",
        "",
    ]
    other, peer = ("M", "哲") if view.side == "F" else ("F", "铃")
    points = {key: rows[0]["comparison"]["progress"] for key, rows in by_step.items()}
    for key in _by_replay(book.plan, view.index, points):
        batch = by_step[key]
        match = batch[0]["comparison"]
        title = comparison_label(match)
        title = "".join(c for c in title if c not in "[]<>\n\r")
        result.extend([f"#### {title}", "", f"[返回任务](#{task_anchor(key)})", ""])
        if description := view.quests.get(key, {}).get("description"):
            result.extend([f"> {' '.join(description.split())}", ""])
        if label := reference(view.index, match["progress"], links=True):
            result.extend([f"*{label}。*", ""])
        if len(batch) > 1:
            result.extend(["以下脚本有相同的选项和转场，分别列出。未确定是否会连续触发。", ""])
        links = view.context_links.setdefault(key, [])
        for pos, row in enumerate(batch, 1):
            anchor = row["anchor"]
            number = f" {pos}" if len(batch) > 1 else ""
            links.append(f"[{title}{number}](#{anchor})")
            result.extend([f'<a id="{anchor}"></a>', ""])
            if pos == 1 or row["comparison"]["kind"] != match["kind"]:
                result.extend([comparison_note(row["comparison"]), ""])
            result.extend(view.dialogue(row["media"], label=None))
            result.extend(
                [
                    f"[返回任务](#{task_anchor(key)}) · [{peer}视角]({book.chapter}-{other}.md#{anchor})",
                    "",
                    "---",
                    "",
                ]
            )
    return result


def _supplements(view, book, chats, catalog, comparisons=()):
    # The first named speaker is a browsing aid only. It can differ between routes.
    groups = defaultdict(list)
    for row in catalog:
        if row["sources"] or "comparison" in row:
            continue
        if row["kind"] == "Bubble":
            label = "现场气泡"
        else:
            script = reading(view.index.media[row["media"]], view.lines, view.side)
            name = next((v["speaker"] for v in script if v.get("speaker")), None)
            label = name if name and not any(c in name for c in "[]<>\n\r") else "未署名对白"
        groups[label].append(row)
    other, peer = ("M", "哲") if view.side == "F" else ("F", "铃")
    result = [
        '<a id="special-city"></a>',
        "",
        "## 独家视界补读",
        "",
        f"[回到主城任务](#special-tasks) · [切换到{peer}的补读]({book.chapter}-{other}.md#special-city)",
        "",
    ]
    if chats:
        result.extend(
            [
                "**按任务目标查找**",
                "",
                "回放名称用于对照任务进度。现场对白的触发时机仍待核实。",
                "",
                *_task_links(view, chats),
                "",
            ]
        )
    if comparisons:
        result.extend(['<a id="special-comparisons"></a>', "", *comparisons])
    if groups:
        result.extend(
            [
                "**按首位署名角色查找**",
                "",
                "下列片段尚未确定触发任务和先后顺序。"
                + ("气泡时间从每段开头算起。" if "现场气泡" in groups else ""),
                "",
                " · ".join(
                    f"[{label}（{len(batch)}）](#special-group-{i})"
                    for i, (label, batch) in enumerate(groups.items())
                ),
                "",
            ]
        )
    if chats:
        result.extend(city_chats(view, book.plan.keys(view.index)))
    if groups:
        result.extend(["## 触发任务待核实", ""])
    for i, (label, batch) in enumerate(groups.items()):
        result.extend([f'<a id="special-group-{i}"></a>', "", f"### {label} · {len(batch)} 段", ""])
        for row in batch:
            anchor = row["anchor"]
            result.extend([f'<a id="{anchor}"></a>', ""])
            result.extend(view.dialogue(row["media"], label=None))
            result.extend(
                [f"[补读目录](#special-city) · [{peer}视角]({book.chapter}-{other}.md#{anchor})", "", "---", ""]
            )
    return result


def special_book(view, book: Special, links: list[str], *, chats=(), catalog=()) -> str:
    plan = book.plan
    view.anchors = True
    view.tape_first = True
    view.chapter_scope = True
    city_navigation(view, chats, plan.episodes)
    comparisons = _comparisons(view, book, catalog)
    related = _replay_links(view, book, catalog)
    view.replay = {v["media"] for e in plan.episodes for v in view.index.episodes[e]["entries"] if v["media"]}
    locations = defaultdict(list)
    body = [
        f"# 独家视界 · {book.name} · {'哲' if view.side == 'M' else '铃'}视角",
        "",
        " · ".join(links),
        "",
        "正文按游戏录像带排列。每节下方链接到对应的解锁条件，重看录像无需再次完成任务。",
        "",
    ]
    body.extend([" · ".join(f"[{view.index.episodes[e]['name']}](#episode-{e})" for e in plan.episodes), ""])
    if catalog:
        body.extend(["[主城任务与脚本](#special-tasks) · [独家视界补读](#special-city)", ""])
        if comparisons:
            body.extend(["[任务对照](#special-comparisons)", ""])
    for eid in plan.episodes:
        episode = view.index.episodes[eid]
        for pos, entry in enumerate(episode["entries"]):
            if token := entry["media"]:
                locations[token].append(f"entry-{eid}-{pos}")
        body.extend(view.episode(eid))
        target = gate(view.index.steps[eid])
        body.extend([f"本节解锁条件关联 [{view.title(target)}](#{task_anchor(target)})。", ""])
        if neighbors := related.get(eid):
            body.extend(["**附近的主城任务**　仅对照解锁进度，未确定对白的播放点。", ""])
            for label in ("目标之前", "同一目标", "目标之后"):
                if values := neighbors.get(label):
                    body.append(f"- {label}　" + " · ".join(values))
            body.append("")
    view.replay_links = {token: points[0] for token, points in locations.items() if len(points) == 1}
    if catalog:
        body.extend(['<a id="special-tasks"></a>', ""])
    body.extend(["## 主城任务与脚本", "", "同一段内部按任务依赖排列。不同任务段可能交错出现，编号只供查找。", ""])
    for pos, track in enumerate(plan.tracks, 1):
        body.extend([f"### 任务段 {pos} · {view.index.steps[track[0]]['parent_name']}", ""])
        for number, key in enumerate(track, 1):
            body.extend(view.step(key, f"{number:02d} · "))
    if book.bridge:
        body.extend(["### 衔接下一章", "", *view.step(book.bridge, "")])
    if catalog:
        body.extend(_supplements(view, book, chats, catalog, comparisons))
    elif chats:
        body.extend(city_chats(view, plan.keys(view.index)))
    return "\n".join([*body, "", " · ".join(links)])
