"""Install a verified season reading export into a format-1 corpus directory.

The server indexes Markdown under ``lore``.  The structured JSONL remains beside
the Markdown for clients that understand playback evidence, while the existing
story and lore files are left untouched.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from zzz_story.bundle import write_bundle  # noqa: E402
from zzz_story.manifest import read_manifest, save_manifest  # noqa: E402
from zzz_story.playback.search_pages import search_pages  # noqa: E402
from zzz_story.readings import VERSION  # noqa: E402


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _files(reading: Path) -> dict[str, bytes]:
    # The export is already a curated directory. Keeping every Markdown and
    # JSONL member preserves older supplemental pages such as older-F.md and
    # prologue-review.md, while ignoring logs, archives and temporary files.
    found = {p.name: p for p in sorted(reading.iterdir()) if p.is_file() and p.suffix in {".md", ".jsonl"}}
    pages = search_pages({n: p.read_text(encoding="utf-8") for n, p in found.items() if p.suffix == ".md"})
    result = {n: p.read_bytes() for n, p in found.items() if p.suffix == ".jsonl"}
    result.update((n, text.encode()) for n, text in pages.items())
    return dict(sorted(result.items()))


def install(
    corpus: Path, reading: Path, *, replace: bool = False, bundle: Path | None = None, season: int | None = 1
) -> dict:
    if not (corpus / "story.jsonl").is_file() or not (corpus / "manifest.json").is_file():
        raise ValueError("语料目录必须包含 story.jsonl 和 manifest.json")
    if not reading.is_dir():
        raise ValueError(f"找不到顺读目录：{reading}")
    manifest = read_manifest(corpus)
    source_version = manifest.get("source_version")
    if source_version != VERSION:
        raise ValueError(f"顺读只支持 {VERSION}，当前语料是 {source_version!r}")
    files = _files(reading)
    if not files:
        raise ValueError("顺读目录没有可安装的 Markdown 或 JSONL")
    # The stories outside the main chapters belong to no season.
    part = f"season{season}" if season else "stories"
    directory = f"lore/playback/{part}"
    target = corpus / directory
    if not replace:
        existing = next((target / name for name in files if (target / name).exists()), None)
        if existing:
            raise FileExistsError(f"目标文件已存在，使用 --replace 才能替换：{existing}")
    target.mkdir(parents=True, exist_ok=True)
    playback = manifest.setdefault("playback", {})
    # Only what an earlier run of this script recorded, never a file it does not know.
    for item in playback.get(f"{part}_reading", {}).get("files", ()):
        path = corpus / item["path"]
        if path.parent == target and path.name not in files and path.is_file() and _sha256(path) == item["sha256"]:
            path.unlink()
    installed = []
    for name, data in files.items():
        destination = target / name
        destination.write_bytes(data)
        installed.append(
            {
                "path": destination.relative_to(corpus).as_posix(),
                "source": name,
                "bytes": destination.stat().st_size,
                "sha256": _sha256(destination),
            }
        )
    playback[f"{part}_reading"] = {
        "source_version": source_version,
        "source_directory": reading.name,
        "directory": directory,
        "files": installed,
        "structured_files": sum(item["path"].endswith(".jsonl") for item in installed),
        "markdown_files": sum(item["path"].endswith(".md") for item in installed),
    }
    save_manifest(corpus, manifest)
    if bundle is not None:
        bundle.parent.mkdir(parents=True, exist_ok=True)
        write_bundle(corpus, bundle)
    return playback[f"{part}_reading"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path, help="已提取的 format-1 语料目录")
    parser.add_argument("reading", type=Path, help="build/season1-city 顺读目录")
    kind = parser.add_mutually_exclusive_group()
    kind.add_argument("--season", type=int, choices=(1, 2, 3), default=1, help="读本所属的季，默认第一季")
    kind.add_argument("--stories", action="store_true", help="安装主线以外的故事读本")
    parser.add_argument("--replace", action="store_true", help="允许替换已安装的同名文件")
    parser.add_argument("--bundle", type=Path, help="安装后直接写出的 format-1 gzip 包")
    args = parser.parse_args()
    season = None if args.stories else args.season
    result = install(args.corpus, args.reading, replace=args.replace, bundle=args.bundle, season=season)
    name = f"第{'一二三'[season - 1]}季" if season else "主线以外故事的"
    print(f"已安装{name}顺读，共 {result['markdown_files']} 个 Markdown，{result['structured_files']} 个 JSONL。")
    if args.bundle:
        print(f"已写入语料包 {args.bundle}")


if __name__ == "__main__":
    main()
