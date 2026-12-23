"""Keep unplaced source fragments readable without inventing a sequence between them."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import groupby
from pathlib import PurePosixPath

from ..story.model import SceneKey
from ..story.routes import select_route
from .ambient import tip_routes, validate_bubble
from .dialogue import validate_dialogue
from .preview import line_text
from .voice import reading, same_dialogue


@dataclass(slots=True)
class Fragment:
    rows: list[dict]
    media: str | None = None
    aliases: tuple[str, ...] = ()
    extra: tuple[dict, ...] = ()
    shared: tuple[str, ...] = ()
    context: tuple[dict, ...] = ()
    placed: tuple[str, ...] = ()

    def project(self, index, side: str) -> list[dict]:
        selected = select_route([*self.rows, *self.extra, *self.context], side)
        if not self.media:
            return selected
        return reading(index.media[self.media], {r["line_id"]: r for r in selected}, side)


def _context(
    item: dict, ids: list[str], catalog: dict, local: set[str], chapters: set[str], placed: set[str]
) -> tuple[dict, ...]:
    """Only complete a main chapter's own chat, never an unrelated use of a shared line."""
    if item.get("kind") != "Chat" or not item.get("registry_only") or not chapters:
        return ()
    paths = set(item["assets"].values())
    main = {v["chapter"] for v in item["scenes"]}
    folders = {f"Data/ScriptConfig/Perform/Data/Chat/{ch}" for ch in main}
    if (
        not main
        or not main <= chapters
        or not all(p and PurePosixPath(p).parent.as_posix() in folders for p in paths)
    ):
        return ()
    result = []
    for key in ids:
        row = catalog.get(key)
        if not row or row.get("recovered_from") or row.get("line_id") != key:
            return ()
        if not row.get("domain") and (
            row.get("chapter") not in main or (row["chapter"] in local and key not in placed)
        ):
            return ()
        proof = row.get("perform") or {}
        if proof.get("copy_of") or not paths.intersection(proof.get("assets", ())):
            return ()
        result.append(row)
    return tuple(result)


def fragments(
    index, story: list[dict], remaining: set[str], extra: dict | None = None, *, chapters=None, placed=None
) -> list[Fragment]:
    """Preserve distinct entry points. Count each source line once across their readings."""
    rows = {r["line_id"]: r for r in story if r["line_id"] in remaining}
    if rows.keys() != remaining:
        raise ValueError("待定位的原文不在本章")
    local = {r["chapter"] for r in story}
    # An independently located dialogue can share the end of an otherwise
    # unplaced script. Keep its original addresses and do not count it twice.
    placed = set(placed or ()).intersection(r["line_id"] for r in story) - remaining
    owners = defaultdict(set)
    for token, item in index.media.items():
        if item.get("special_tape"):
            continue
        for line in item["lines"]:
            if line in remaining:
                owners[line].add(token)
    parts, claimed, checked = [], set(), set()
    # An initial conversation and a later interaction can jump into the same
    # menu. Walk each *complete* script on its own, never join by shared text.
    for token in dict.fromkeys(t for key in rows for t in sorted(owners[key])):
        if token in checked:
            continue
        item = index.media[token]
        if "dialogue" not in item:
            continue
        added = item.get("recovered", {})
        if not all(
            k in (extra or {}) and token in (extra[k].get("recovered_from"), *extra[k].get("recovered_also", ()))
            for k in added
        ):
            continue
        ids = list(dict.fromkeys(k for k in item["lines"] if k in rows))
        outside = [k for k in item["lines"] if k not in rows and k not in added]
        context = _context(item, outside, extra or {}, local, chapters or set(), placed) if outside else ()
        if not ids or len(context) != len(outside):
            continue
        aliases = tuple(sorted(t for t in owners[ids[0]] - {token} if same_dialogue(item, index.media[t])))
        checked.update(aliases)
        if context or any(owners[k] != {token, *aliases} for k in ids):
            # If ownership overlaps, demand a real instruction at every
            # occurrence on the two routes, including any relocated text.
            if not item.get("kind") or not item.get("dialogue"):
                continue
            bound = {k: rows[k] for k in ids}
            bound.update((k, extra[k]) for k in added)
            bound.update((r["line_id"], r) for r in context)
            try:
                validate_dialogue(item, bound)
            except ValueError:
                continue
        shared = tuple(k for k in ids if k in claimed)
        parts.append(
            Fragment(
                [rows[k] for k in ids],
                token,
                aliases,
                tuple(extra[k] for k in added),
                shared,
                context,
                tuple(k for k in outside if k in placed),
            )
        )
        claimed.update(ids)

    # Only use complete groups. A numerical scene suffix is insufficient:
    # a tip group can explicitly reuse keys from a different scene.
    for kind in ("Ongoing", "Bubble"):
        for token in dict.fromkeys(t for key in rows for t in sorted(owners[key])):
            item = index.media[token]
            if item.get("kind") != kind or not item["lines"] or not all(k in rows for k in item["lines"]):
                continue
            if kind == "Ongoing":
                if not tip_routes(item, rows):
                    continue
            else:
                if "bubble" not in item:
                    continue
                try:
                    validate_bubble(item, rows)
                except ValueError:
                    continue
            shared = tuple(k for k in item["lines"] if k in claimed)
            parts.append(Fragment([rows[k] for k in item["lines"]], token, shared=shared))
            claimed.update(item["lines"])

    # Split at every intervening resolved line, even inside a single scene.
    def source(row):
        if row["line_id"] in remaining and row["line_id"] not in claimed:
            return SceneKey.from_record(row)
        return None

    parts.extend(Fragment(list(group)) for scene, group in groupby(story, source) if scene is not None)
    if Counter(r["line_id"] for part in parts for r in part.rows if r["line_id"] not in part.shared) != Counter(
        remaining
    ):
        raise ValueError("待定位原文重复或缺失")
    return parts


def _title(part: Fragment) -> str:
    scenes = dict.fromkeys(SceneKey.from_record(row) for row in part.rows)
    return "、".join(f"{c} / {family} / {scene}" for c, family, scene in scenes)


def unplaced_reading(
    index,
    chapter: str,
    label: str,
    parts: list[Fragment],
    threads: dict | None = None,
    *,
    quests: dict | None = None,
    locations: dict | None = None,
) -> tuple[dict, list, Counter]:
    """Verify the union of the two readings; no hidden scene or duplicate assignment."""
    pages, records, stats = {}, [], Counter()
    books = {}
    for side, name in (("F", "铃"), ("M", "哲")):
        books[side] = [
            f"# {label} · {name}视角 · 待定位原文",
            "",
            f"[返回目录](README.md) · [本章顺读]({chapter}-{side}.md) · [核查缺口]({chapter}-gaps.md)",
            "",
            "> 以下各段相互独立。出现顺序沿用原文目录，不能据此推断游戏内的先后。选项下缩进的部分表示对应后续。",
            "",
        ]
    locations = locations or {}
    last = None
    for n, part in enumerate(parts, 1):
        mode = "source"
        if part.media:
            kind = index.media[part.media].get("kind")
            mode = {"Ongoing": "ongoing", "Bubble": "bubble"}.get(kind, "dialogue")
        ids = [row["line_id"] for row in part.rows if row["line_id"] not in part.shared]
        stats[mode] += len(ids)
        record = {
            "chapter": chapter,
            "part": n,
            "mode": mode,
            "media": part.media,
            "lines": ids,
            "routes": {},
        }
        if ids and not locations.get(ids[0]):
            record["sequence_status"] = "unplaced"
            record["sequence_reason"] = (
                "media_without_verified_caller" if part.media else "source_line_without_media_owner"
            )
        if part.aliases:
            record["aliases"] = list(part.aliases)
        positions = [locations.get(k) for k in ids]
        if positions and positions[0] and all(p == positions[0] for p in positions):
            record["sequence"] = positions[0]
            if positions[0]["kind"] in ("options", "review"):
                record["review_step"] = positions[0]["step"]
        if part.shared:
            record["shared"] = list(part.shared)
            stats["shared_parts"] += 1
        if part.extra:
            record["extra"] = [r["line_id"] for r in part.extra]
        other = [r for r in part.context if r["line_id"] not in part.placed]
        if part.placed:
            record["placed_context"] = list(part.placed)
            stats["placed_parts"] += 1
        if other:
            record["context"] = {r["line_id"]: r["chapter"] for r in other}
            stats["context_parts"] += 1
        for side, body in books.items():
            if last != mode:
                heading = {
                    "dialogue": "## 可按脚本展开的独立对话",
                    "ongoing": "## 行进对白 · 各组按配置次序阅读",
                    "bubble": "## 环境气泡 · 各组按显示时间阅读",
                    "source": "## 仅按原文目录列出的片段",
                }[mode]
                body.extend([heading, ""])
                if not part.media:
                    body.extend(["*片段可能不完整，无法确认选项去向和段内顺序。*", ""])
            display = part.project(index, side)
            record["routes"][side] = [r["line_id"] for r in display]
            if mode == "ongoing":
                record["positions"] = index.media[part.media]["tip_positions"]
            elif mode == "bubble":
                record.setdefault("timing", {})[side] = [r["_bubble"] for r in display]
            if display:
                token = (" · " + "、".join(f"`{t}`" for t in (part.media, *part.aliases))) if part.media else ""
                for row in display:
                    for _, note in row.get("_after", ()):
                        if isinstance(note, dict) and "message" in note:
                            record.setdefault("message_groups", {}).setdefault(side, []).append(
                                {"after": row["line_id"], "thread": note["message"]}
                            )
                body.extend([f'<a id="part-{n}"></a>', "", f"### {n} · {_title(part)}{token}", ""])
                if place := record.get("sequence"):
                    note = {
                        "loading": "这条旁白由转场配置引用。",
                        "same_text": "此处仅标记同文位置，采用哪套脚本未定。",
                        "options": "可选交谈或气泡，不要求逐一触发。",
                    }.get(place["kind"], "仅用于核对剧情顺序。")
                    path = f"{chapter}-route-{side}.md#route-{place['step']}"
                    body.extend([f"[查看顺读位置]({path})　{note}", ""])
                elif reason := record.get("sequence_reason"):
                    note = {
                        "media_without_verified_caller": "演出资源存在，但尚未找到可靠的发起调用。",
                        "source_line_without_media_owner": "原文没有可确认的演出资源归属。",
                    }[reason]
                    body.extend([f"*顺读状态：{note}*", ""])
                if part.shared:
                    body.extend(["*此入口与其他片段共用原文。下文按本入口的配置单独展开。*", ""])
                if part.placed:
                    body.extend(
                        [
                            "*这段对话与本章已列出的其他入口共用部分原文。下文按当前脚本展开，触发位置单独核查。*",
                            "",
                        ]
                    )
                if other:
                    labels = "、".join(dict.fromkeys(r.get("chapter_label") or r["chapter"] for r in other))
                    body.extend([f"*脚本还引用了「{labels}」的原文，按本段实际跳转展示，行数仍归原目录。*", ""])
                if mode == "source":
                    # Preserve unpaired alternatives, without making the player
                    # appear to hear both protagonist versions in sequence.
                    display = [
                        {**r, "_alternate": True} if r.get("selected_variant") not in (None, side) else r
                        for r in display
                    ]
                body.extend(line_text(display, side=side, threads=threads, quests=quests))
        if set(ids).union(part.shared, part.placed, record.get("extra", ()), record.get("context", ())) != {
            k for route in record["routes"].values() for k in route
        }:
            raise ValueError(f"主角路线无法覆盖待定位片段 {chapter} / {n}")
        records.append(record)
        last = mode
    for side, body in books.items():
        pages[f"{chapter}-unplaced-{side}.md"] = "\n".join(body)
    return pages, records, stats
