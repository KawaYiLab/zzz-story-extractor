"""Check that every standard answer in evals/story-questions.jsonl still rests on something in the bundle."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from zzz_story.playback.storage import ALL_FILES, read_playback
from zzz_story.playback.stories import StoryIndex
from zzz_story.reader import CorpusReader

QUESTIONS = Path(__file__).resolve().parents[1] / "evals" / "story-questions.jsonl"
_TEXT = ("story.jsonl", "supplement.jsonl", "extra.jsonl")


def read_questions(path: Path = QUESTIONS) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines() if line]


def missing_quotes(questions: list[dict], rows: dict[str, dict]) -> list[str]:
    result = []
    for question, item in _evidence(questions, "line"):
        text = (rows.get(item["line"]) or {}).get(item["field"]) or ""
        if item["quote"] not in text:
            result.append(f"{question['id']}：{item['line']} 的 {item['field']} 里没有「{item['quote']}」")
    return result


def missing_gates(questions: list[dict], stories: StoryIndex) -> list[str]:
    """A gate may stand on another quest of the same commission, so parents are compared."""
    result = []
    for question, item in _evidence(questions, "quest"):
        wanted = stories.parent(item["requires"])
        place = stories.place(item["quest"])
        gates = {stories.parent(gate.quest) for gate in stories.gates(item["quest"])}
        if wanted not in gates and (not place or place.quest != wanted):
            result.append(f"{question['id']}：任务 {item['quest']} 的开启条件没有指向 {item['requires']}")
    return result


def missing_versions(questions: list[dict], stories: StoryIndex) -> list[str]:
    known = {story.key: story.version for story in stories.stories()}
    return [f"{q['id']}：故事 {e['story']} 的版本线索不是 {e['version']}" for q, e in _evidence(questions, "story")
            if known.get(e["story"]) != e["version"]]


def missing_levels(questions: list[dict], stories: StoryIndex) -> list[str]:
    known = {level[k]: level["level"] for p in stories.trust for level in p["levels"] for k in ("upgrade", "movie")}
    return [f"{q['id']}：信赖任务 {e['trust']}《{e['name']}》不在 {e['level']} 级" for q, e in _evidence(questions, "trust")
            if known.get(e["trust"]) != e["level"] or stories.name(e["trust"]) != e["name"]]


def _evidence(questions: list[dict], kind: str):
    return [(q, e) for q in questions for p in q["points"] for e in p["evidence"] if kind in e]


def load(source: Path) -> tuple[dict[str, dict], StoryIndex]:
    lore = {name: "lore/" + path for name, path in ALL_FILES.items()}
    reader = CorpusReader(source, "lore/narrative/quests.jsonl", *_TEXT, *lore.values())
    files = {name: list(reader.rows(name)) for name in _TEXT}
    rows = {row["line_id"]: row for name in _TEXT for row in files[name]}
    index = read_playback(reader.rows, reader.manifest["playback"], input_files=reader.manifest["files"])
    quests = {row["id"]: row for row in reader.rows("lore/narrative/quests.jsonl")}
    return rows, StoryIndex(index, quests, files["extra.jsonl"], files["story.jsonl"])


def main() -> None:
    parser = argparse.ArgumentParser(description="核对固定剧情问题的标准答案是否仍有出处")
    parser.add_argument("source", type=Path, help="story-v2.json.gz 或语料目录")
    args = parser.parse_args()
    questions = read_questions()
    rows, stories = load(args.source)
    problems = [*missing_quotes(questions, rows), *missing_gates(questions, stories),
                *missing_versions(questions, stories), *missing_levels(questions, stories)]
    print("\n".join(problems) or f"{len(questions)} 题的标准答案都有出处")
    raise SystemExit(bool(problems))


if __name__ == "__main__":
    main()
