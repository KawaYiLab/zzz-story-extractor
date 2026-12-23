"""Data acquisition: TextMap/FileCfg downloads and local game discovery."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

import requests

from .catalog import resource_block_dirs, resource_manifest
from .filecfg import SEASON_ACCESS_FILES

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CACHE_ROOT = PROJECT_ROOT / "data" / "cache"
DEFAULT_VERSION = "3.4.0"

GITEA_RAW = "https://git.mero.moe/dimbreath/ZenlessData/raw/branch/master"
GITHUB_RAW = "https://raw.githubusercontent.com/malu-no996/ZenlessData/master"
GITEA_API = "https://git.mero.moe/api/v1/repos/dimbreath/ZenlessData"

# TextMap language file stems.  CHS uses the base file.
LANG_STEMS = {
    "CHS": None,
    "CHT": "CHT",
    "DE": "DE",
    "EN": "EN",
    "ES": "ES",
    "FR": "FR",
    "ID": "ID",
    "JA": "JA",
    "KO": "KO",
    "PT": "PT",
    "RU": "RU",
    "TH": "TH",
    "VI": "VI",
}

REQUIRED_FILES = [
    "TextMap/TextMapTemplateTb.json",
    "TextMap/TextMapOverwriteTemplateTb.json",
    # English names are used to resolve internal voice aliases (Nekomata ->
    # 猫又, StudentWise -> 哲, ...) to Chinese display names.
    "TextMap/TextMap_ENTemplateTb.json",
    "TextMap/TextMap_ENOverwriteTemplateTb.json",
    "FileCfg/PerformTemplateTb.json",
    # Official story-replay archive: GalGame scene order and quest grouping.
    "FileCfg/ArchivePerformTemplateTb.json",
    # Quest names for the archive's quest ids.
    "FileCfg/QuestConfigTemplateTb.json",
    # In-level dialogue (Ongoing*) text keys -> speaker names / voice aliases.
    "FileCfg/OngoingTipsConfigTemplateTb.json",
    "FileCfg/ChapterTipsConfigTemplateTb.json",
    "FileCfg/ChapterConfigTemplateTb.json",
    "FileCfg/MainStorySeasonTemplateTb.json",
    "FileCfg/AvatarBaseTemplateTb.json",
    # SMS line identities and contact/item references; sender IDs may be
    # conditional, so the resolver preserves conflicting candidates.
    "FileCfg/MessageConfigTemplateTb.json",
    "FileCfg/MessageGroupConfigTemplateTb.json",
    "FileCfg/MessageNPCTemplateTb.json",
    "FileCfg/MessageItemConfigTemplateTb.json",
    "Data/_unsorted/VoiceData.json",
]

# Season/codex tables added in 3.4.0+. Kept optional so older --data-dir
# snapshots or future versions that drop/rename a seasonal table warn instead
# of failing the entire extraction.
OPTIONAL_FILES = [
    *SEASON_ACCESS_FILES.values(),
    "FileCfg/MonsterCardConfigTemplateTb.json",
    "FileCfg/BMWCharacterCollectionConfigTemplateTb.json",
    "FileCfg/BMWEventCollectionConfigTemplateTb.json",
    "FileCfg/BMWEventNetChatTemplateTb.json",
    "FileCfg/BMWTreasureCollectionConfigTemplateTb.json",
    "FileCfg/AntiqueTextCollectionTemplateTb.json",
    "FileCfg/NewsstandConfigTemplateTb.json",
    "FileCfg/NewsADConfigTemplateTb.json",
    "FileCfg/EmailConfigTemplateTb.json",
]

GAME_CANDIDATES = [
    Path(r"D:\米哈游\miHoYo Launcher\games\ZenlessZoneZero Game"),
    Path(r"C:\Program Files\HoYoPlay\games\ZenlessZoneZero Game"),
    Path(r"D:\HoYoPlay\games\ZenlessZoneZero Game"),
    Path(r"E:\HoYoPlay\games\ZenlessZoneZero Game"),
    Path(r"C:\Program Files\miHoYo Launcher\games\ZenlessZoneZero Game"),
]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class UpstreamFileMissing(FileNotFoundError):
    """Every mirror answered 404: the file does not exist in that snapshot."""


class _NotFound(RuntimeError):
    pass


DOWNLOAD_ATTEMPTS = 3


def _http_get(url: str) -> requests.Response:
    response = requests.get(
        url,
        stream=True,
        timeout=(15, 240),
        headers={"User-Agent": "zzz-story-extractor/0.1"},
    )
    if response.status_code != 200:
        response.close()
        if response.status_code == 404:
            raise _NotFound(f"HTTP 404 for {url}")
        raise RuntimeError(f"HTTP {response.status_code} for {url}")
    return response


def download_file(rel_path: str, destination: Path, refresh: bool = False, *, bases: tuple[str, ...] | None = None) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and destination.stat().st_size > 1000 and not refresh:
        return destination

    tmp = destination.with_suffix(destination.suffix + ".part")
    errors: list[str] = []
    not_found = 0
    settled: set[str] = set()
    mirrors = bases or (GITEA_RAW, GITHUB_RAW)
    # A dropped connection should not discard a whole snapshot. A 404 is an answer, so it is not repeated.
    for base, attempt in ((base, n) for base in mirrors for n in range(DOWNLOAD_ATTEMPTS)):
        url = f"{base}/{rel_path}"
        if base in settled:
            continue
        try:
            response = _http_get(url)
            total = int(response.headers.get("Content-Length", "0") or "0")
            written = 0
            last_report = 0
            with tmp.open("wb") as handle:
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    if not chunk:
                        continue
                    handle.write(chunk)
                    written += len(chunk)
                    if total and written - last_report >= 16 * 1024 * 1024:
                        print(f"  {rel_path}: {written / 1e6:.1f}/{total / 1e6:.1f} MB")
                        last_report = written
            response.close()
            if written < 100:
                raise RuntimeError(f"downloaded only {written} bytes")
            os.replace(tmp, destination)
            print(f"  saved {rel_path} ({written / 1e6:.1f} MB)")
            return destination
        except Exception as exc:  # noqa: BLE001 - try the mirror
            absent = isinstance(exc, _NotFound)
            not_found += absent
            last = absent or attempt == DOWNLOAD_ATTEMPTS - 1
            if last:
                settled.add(base)
                errors.append(f"{url}: {exc}")
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            if not last:
                print(f"  {rel_path} 下载中断，正在重试（{attempt + 1}/{DOWNLOAD_ATTEMPTS - 1}）……")
            time.sleep(0.5 if last else 2 * (attempt + 1))
    message = "could not download " + rel_path + "\n" + "\n".join(errors)
    # Only a 404 from every mirror means "absent upstream"; a timeout or 5xx on
    # any mirror leaves the question open and must fail like any other error.
    if not_found == len(mirrors):
        raise UpstreamFileMissing(message)
    raise RuntimeError(message)


SOURCE_VERSION_CACHE = "source_version.txt"


SOURCE_PROVENANCE = "source_provenance.json"


def _verified_provenance(cache_dir: Path, required_files: list[str] | None = None) -> dict | None:
    try:
        provenance = read_json(cache_dir / SOURCE_PROVENANCE)
        if not isinstance(provenance, dict):
            return None
        files = provenance.get("files")
        if not isinstance(files, dict) or not files or not provenance.get("commit"):
            return None
        if required_files and not set(required_files).issubset(files):
            return None
        for rel, metadata in files.items():
            path = (cache_dir / rel).resolve()
            if not path.is_relative_to(cache_dir.resolve()):
                return None
            if sha256_file(path) != metadata["sha256"]:
                print(f"缓存文件与来源记录不符：{rel}")
                return None
        return provenance
    except (OSError, ValueError, KeyError, TypeError) as exc:
        if (cache_dir / SOURCE_PROVENANCE).is_file():
            print(f"无法校验缓存：{exc}")
        return None


def fetch_source_version(cache_dir: Path | None = None, refresh: bool = False, *, required_files: list[str] | None = None) -> str:
    """Return only a version bound to the actual input files, never latest upstream.

    Legacy source_version.txt is a hint, not proof of the files' version.
    Custom datasets may provide source_provenance.json with file hashes.
    """
    if cache_dir is None:
        return "unknown"
    provenance = _verified_provenance(cache_dir, required_files)
    version = provenance.get("version") if provenance else None
    return version if isinstance(version, str) and version else "unknown"


def game_build(game: Path, version: str) -> str:
    """Read the active patch, without falling through a partial update to stale revisions."""
    if not re.fullmatch(r"[A-Za-z]+(?:Win|REL)\d+\.\d+\.\d+", version):
        return ""
    try:
        root = next(b.parent for b in resource_block_dirs(game) if resource_manifest(b).is_file())
        parts = [(root / f"{k}_revision").read_text(encoding="utf-8-sig").strip()
                 for k in ("res", "silence", "data")]
    except (OSError, UnicodeError, StopIteration):
        return ""
    if not all(re.fullmatch(r"[1-9][0-9]*", part) for part in parts):
        return ""
    return f"{version}_R{parts[0]}_S{parts[1]}_D{parts[2]}"


def _upstream_snapshot(build: str = "") -> tuple[str, str, str]:
    """Prefer the installed build, otherwise return the latest labeled data commit."""
    with requests.get(f"{GITEA_API}/commits?limit=10", timeout=30,
                      headers={"User-Agent": "zzz-story-extractor/0.1"}) as response:
        response.raise_for_status()
        payload = response.json()
    if not isinstance(payload, list):
        raise ValueError("数据源未返回提交列表")
    latest = None
    for row in payload:
        if not isinstance(row, dict) or not isinstance(row.get("commit"), dict):
            continue
        label = str(row["commit"].get("message")).partition("\n")[0].strip()
        match = re.fullmatch(r"[A-Za-z]*(?:Win|REL)(\d+\.\d+\.\d+)(?:_R\d+_S\d+_D\d+)?", label)
        if not match:
            continue
        if not re.fullmatch(r"[0-9a-fA-F]{40}", str(row.get("sha"))):
            raise ValueError("upstream did not return a valid commit SHA")
        snapshot = row["sha"], match[1], label
        if not build or label == build:
            return snapshot
        latest = latest or snapshot
    if latest:
        return latest
    raise ValueError("近期提交中找不到带版本号的数据快照")


def _language_files(lang: str) -> list[str]:
    stem = LANG_STEMS.get(lang.upper())
    if stem is None:
        if lang.upper() != "CHS":
            raise ValueError(f"unknown language {lang!r}; known: {', '.join(LANG_STEMS)}")
        return []
    return [
        f"TextMap/TextMap_{stem}TemplateTb.json",
        f"TextMap/TextMap_{stem}OverwriteTemplateTb.json",
    ]


def _collect_paths(root: Path, required: list[str], *, warn_missing: bool = False) -> dict[str, Path]:
    paths = {rel: root / rel for rel in required}
    for rel in OPTIONAL_FILES:
        candidate = root / rel
        if candidate.is_file():
            paths[rel] = candidate
        elif warn_missing:
            print(f"warning: optional table missing under {root}: {rel}")
    return paths


def _snapshot_bases(commit: str) -> tuple[str, str]:
    return (f"https://git.mero.moe/dimbreath/ZenlessData/raw/commit/{commit}",
            f"https://raw.githubusercontent.com/malu-no996/ZenlessData/{commit}")


def _known_absent(provenance: dict) -> set[str]:
    absent = provenance.get("absent_optional")
    return {rel for rel in absent if isinstance(rel, str)} if isinstance(absent, list) else set()


def _fill_optional(target: Path, provenance: dict) -> None:
    """Add optional tables a verified cache lacks, from the cache's own commit.

    Caches written before a table became optional (or by an older extractor)
    would otherwise silently never get it. Fetching from the recorded commit
    keeps every file in one upstream snapshot. A table confirmed absent there
    is recorded so later runs skip it; any other failure leaves the cache as
    it was and is retried next run.
    """
    import tempfile

    from .writers import write_json
    files = provenance["files"]
    absent = _known_absent(provenance)
    missing = [rel for rel in OPTIONAL_FILES if rel not in files and rel not in absent]
    if not missing:
        return
    print(f"缓存缺少 {len(missing)} 张可选表，正在从缓存记录的版本 {provenance['commit'][:12]} 补齐……")
    bases = _snapshot_bases(provenance["commit"])
    changed = False
    with tempfile.TemporaryDirectory(prefix="optional-", dir=target.parent) as staging:
        stage = Path(staging)
        for rel in missing:
            try:
                download_file(rel, stage / rel, refresh=True, bases=bases)
            except UpstreamFileMissing:
                print(f"warning: optional table not in snapshot {provenance['commit'][:12]}: {rel}")
                absent.add(rel)
                changed = True
                continue
            except Exception as exc:  # noqa: BLE001 - cache stays usable; retried next run
                print(f"WARNING: 可选表补齐失败，本次提取缺少对应内容，下次运行会重试（{rel}）: {exc}")
                continue
            files[rel] = {"sha256": sha256_file(stage / rel), "bytes": (stage / rel).stat().st_size}
            destination = target / rel
            destination.parent.mkdir(parents=True, exist_ok=True)
            os.replace(stage / rel, destination)
            changed = True
    if changed:
        provenance["absent_optional"] = sorted(absent)
        write_json(target / SOURCE_PROVENANCE, provenance)


def ensure_data(
    lang: str = "CHS",
    refresh: bool = False,
    data_dir: Path | None = None,
    *,
    game_version: str = "",
    build: str = "",
) -> dict[str, Path]:
    """Return absolute paths for the files the extractor needs."""
    lang = lang.upper()
    required = list(REQUIRED_FILES) + _language_files(lang)

    if data_dir is not None:
        missing = [rel for rel in required if not (data_dir / rel).exists()]
        if missing:
            raise FileNotFoundError("missing files under data-dir:\n" + "\n".join(missing))
        return _collect_paths(data_dir, required, warn_missing=True)

    target = CACHE_ROOT / DEFAULT_VERSION
    print(f"Preparing ZenlessData cache at {target}")
    provenance = None
    if not refresh and all((target / rel).is_file() for rel in required):
        if not (target / SOURCE_PROVENANCE).exists():
            paths = _collect_paths(target, required)
            lacking = [rel for rel in OPTIONAL_FILES if rel not in paths]
            if lacking:
                print(f"WARNING: 缓存 {target} 没有来源记录，无法按原版本补齐 {len(lacking)} 张可选表，"
                      "对应内容（怪物图鉴、邮件、报刊等）不会提取；删除该目录后重新运行可下载完整快照：")
                for rel in lacking:
                    print(f"  - {rel}")
            return paths
        provenance = _verified_provenance(target, required)
        local = re.search(r"\d+\.\d+\.\d+", game_version)
        if provenance:
            if (not local or local.group() == provenance.get("version")) and (
                not build or provenance.get("build") == build
            ):
                _fill_optional(target, provenance)
                return _collect_paths(target, required)
            print("本机游戏与缓存版本不同，正在检查数据源……")
        else:
            print("数据缓存不完整，正在重新下载……")

    # Download the entire required snapshot before replacing any existing data.
    # A failed refresh preserves the old cache. Hash verification detects an
    # interrupted replacement instead of labeling mixed files as one version.
    import tempfile

    from .writers import write_json
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        commit, version, label = _upstream_snapshot(build)
        if build and label != build:
            if provenance:
                raise ValueError("近期提交中没有对应的修订号")
            print(f"未找到 {build}，采用最近的文本快照 {label}。播放索引仍需核对本机配置。")
    except (requests.RequestException, ValueError) as exc:
        if not provenance:
            raise
        print(f"未取得 {build or game_version} 的对应快照，保留已校验的缓存。播放索引仍需核对本机配置（{exc}）。")
        return _collect_paths(target, required)
    if provenance and commit == provenance["commit"]:
        provenance.update(build=label, version=version)
        write_json(target / SOURCE_PROVENANCE, provenance)
        _fill_optional(target, provenance)
        return _collect_paths(target, required)
    bases = _snapshot_bases(commit)
    with tempfile.TemporaryDirectory(prefix="snapshot-", dir=target.parent) as staging:
        stage = Path(staging)
        for rel in required:
            download_file(rel, stage / rel, refresh=True, bases=bases)
        downloaded = list(required)
        absent = []
        for rel in OPTIONAL_FILES:
            # Only "not in this snapshot" degrades; a network error aborts the
            # refresh like a required table, keeping the old cache intact and
            # never recording a partial snapshot as complete.
            try:
                download_file(rel, stage / rel, refresh=True, bases=bases)
                downloaded.append(rel)
            except UpstreamFileMissing:
                print(f"warning: optional table not in snapshot {commit[:12]}: {rel}")
                absent.append(rel)
        provenance = {"commit": commit, "version": version, "build": label, "absent_optional": absent, "files": {
            rel: {"sha256": sha256_file(stage / rel), "bytes": (stage / rel).stat().st_size}
            for rel in downloaded
            if (stage / rel).is_file()
        }}
        for rel in downloaded:
            if not (stage / rel).is_file():
                continue
            destination = target / rel
            destination.parent.mkdir(parents=True, exist_ok=True)
            os.replace(stage / rel, destination)
        for rel in absent:
            # A table the new snapshot lacks must not linger from an older one.
            (target / rel).unlink(missing_ok=True)
        write_json(target / SOURCE_PROVENANCE, provenance)
    return _collect_paths(target, required)


def detect_game_dir(explicit: Path | None = None) -> Path | None:
    if explicit is not None:
        return explicit if _looks_like_game(explicit) else None

    for candidate in GAME_CANDIDATES:
        if _looks_like_game(candidate):
            return candidate

    try:
        import winreg

        for hive, key_path in (
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        ):
            try:
                root = winreg.OpenKey(hive, key_path)
            except OSError:
                continue
            for index in range(winreg.QueryInfoKey(root)[0]):
                try:
                    sub_name = winreg.EnumKey(root, index)
                    sub = winreg.OpenKey(root, sub_name)
                    display = winreg.QueryValueEx(sub, "DisplayName")[0]
                    location = winreg.QueryValueEx(sub, "InstallLocation")[0]
                except OSError:
                    continue
                if not isinstance(display, str) or not any(x in display for x in ("绝区零", "Zenless")):
                    continue
                base = Path(location) / "games" / "ZenlessZoneZero Game"
                if _looks_like_game(base):
                    return base
                if _looks_like_game(Path(location)):
                    return Path(location)
    except Exception:  # noqa: BLE001 - registry is optional
        pass
    return None


def _looks_like_game(path: Path) -> bool:
    try:
        return (path / "ZenlessZoneZero_Data" / "StreamingAssets" / "Blocks").is_dir()
    except OSError:
        return False


def read_game_version(game_dir: Path) -> str:
    for rel in ("version_info", "ZenlessZoneZero_Data/version_info"):
        path = game_dir / rel
        if path.exists():
            try:
                return path.read_text(encoding="utf-8", errors="replace").strip()
            except OSError:
                pass
    return ""


def read_json(path: Path):
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)
