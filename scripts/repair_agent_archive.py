"""Move Sunna's dialogue out of Burnice's file in a copy of an archived extraction.

The extractor once knew the internal tag "PartnerSunna" by the wrong number. New extractions are right.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from zzz_story.manifest import read_manifest, save_manifest  # noqa: E402
from zzz_story.playback.city_route import require  # noqa: E402
from zzz_story.playback.trust_book import ARCHIVE  # noqa: E402
from zzz_story.validate import validate_output  # noqa: E402

TAG, WRONG, RIGHT = "PartnerSunna", "1171", "1491"
_COUNT = re.compile(r"（(.*?)共 \d+ (幕|组)）")


def _parts(text: str, mark: str) -> list[str]:
    """The text before the first heading of this level, then one part per heading."""
    return re.split(rf"(?m)^(?={re.escape(mark)} )", text)


def _counted(section: list[str]) -> str:
    return _COUNT.sub(lambda m: f"（{m[1]}共 {len(section) - 1} {m[2]}）", section[0], count=1) + "".join(section[1:])


def _profile(folder: Path, number: str) -> tuple[Path, list[str], int]:
    for path in sorted(folder.glob("*.md")):
        parts = _parts(path.read_text(encoding="utf-8"), "###")
        for n, part in enumerate(parts):
            if part.startswith("### ") and f"| `{number}` (`" in part:
                return path, parts, n
    raise ValueError(f"代理人档案缺少 {number}")


def move_dialogue(folder: Path) -> int:
    """Rewrite the two profiles and the audit file. Returns the number of audit rows with a new owner."""
    source, parts, n = _profile(folder, WRONG)
    kept, moved = [], []
    for section in _parts(parts[n], "####"):
        head, *scenes = _parts(section, "#####")
        ours = [s for s in scenes if f"_{TAG}_" in s]
        require(all(f"_{TAG}_" in line for s in ours for line in s.splitlines() if "`PartnerTalk_" in line), "同一场景混有两名代理人")
        rest = [s for s in scenes if s not in ours]
        if ours:
            moved.append(_counted([head, *ours]))
        if rest or not ours:
            kept.append(_counted([head, *rest]) if ours else section)
    require(bool(moved), "没有需要移动的对白，这份语料可能已经修正")
    parts[n] = "".join(kept)
    source.write_text("".join(parts), encoding="utf-8", newline="\n")
    target, parts, n = _profile(folder, RIGHT)
    require("专属信赖邀约" not in parts[n], "目标档案已有信赖对白")
    parts[n] = parts[n].rstrip("\n") + "\n\n" + "".join(moved).rstrip("\n") + "\n\n"
    target.write_text("".join(parts), encoding="utf-8", newline="\n")
    audit, count, lines = folder / Path(ARCHIVE).name, 0, []
    for line in audit.read_text(encoding="utf-8").split("\n"):
        if f'"{TAG}"' in line and (row := json.loads(line))["event_tag"] == TAG and row["agent_id"] == WRONG:
            row["agent_id"] = RIGHT
            line, count = json.dumps(row, ensure_ascii=False), count + 1
        lines.append(line)
    audit.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    return count


def repair(source: Path, destination: Path) -> int:
    source, destination = source.resolve(), destination.resolve()
    require(source.is_dir() and not destination.is_relative_to(source) and not destination.exists(),
            "请把副本写到输入目录以外的新路径")
    manifest = read_manifest(source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        copy = Path(temp) / "corpus"
        shutil.copytree(source, copy)
        count = move_dialogue(copy / Path(ARCHIVE).parent)
        save_manifest(copy, manifest)
        issues = validate_output(copy)
        require(not issues, f"副本校验失败 {issues[:3]}")
        copy.rename(destination)
    return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--copy-to", type=Path, required=True)
    args = parser.parse_args()
    print(f"已在新副本把 {repair(args.source, args.copy_to)} 行对白移到千夏名下。")
