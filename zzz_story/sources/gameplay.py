"""Load playback evidence from the active game's Data manifest, never from a guessed block ID."""

from __future__ import annotations

import hashlib
import json
import re
import struct
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import xxhash
from flatbuffers import flexbuffers

from ..catalog import resource_block_dirs
from ..mhy1 import extract_mhy_named_files

TABLE_NAMES = (
    "QuestConfig",
    "MainCityQuest",
    "ConditionConfig",
    "JourneyQuestJump",
    "JourneyNode",
    "ArchiveFileQuest",
    "ArchivePerform",
    "HollowArchive",
    "SpecialQuest",
    "Perform",
    "OngoingTipsConfig",
    "BigSceneQuest",
    "SubQuest",
    "ArchiveBattleQuest",
    "MainCityGraphConfig",
)
# Older mission and recording systems are optional. An absent legacy table
# must not invalidate a separately verified GroupGraph snapshot.
LEGACY_TABLES = (
    "BattleGroupConfig",
    "BattleEventConfig",
    "HollowQuest",
    "HollowQuestMappingConfig",
    "LevelData",
    "SubAreaData",
    "VariableData",
    "ChessboardLastBattleInfo",
    "HollowEvent",
    "ProcedureConfig",
)
CITY_TABLES = ("MainCityObject", "TransitionConfig")
STARTUP_TABLES = (
    *CITY_TABLES,
    "NPCSub",
    "LoadingPageTips",
    "InterknotConfig",
    "MainCityGameConfig",
    "MainCityGameplayMode",
    "QuestMatchVersion",
    "MainStorySeason",
    "NewbieGroup",
    "ConfigNewbieItem",
    "TipsConfig",
    "PhotoData",
    "PhotoQuest",
    "InteractData",
    "PsTask",
    "MainCityObjectState",
    "MainCityDefaultObject",
    "TimeEvent",
    "TimeRandom",
    "TimeEventGroup",
    "Achievement",
    "ClueConfig",
    "MessageGroupConfig",
    "MessageConfig",
    "MessageNPC",
    "PartnerEventConfig",
    "PartnerConfig",
    "PartnerMemoryConfig",
    "QuestGUIDInteract",
    "OnceReward",
    "Item",
    "VHSCollectionConfig",
    "AvatarBase",
    "QuestAccessConfig",
    "TeleportConfig",
    "AccessConfig",
    "NewAccessArrayConfig",
    "GeneralTipDialog",
    "UnlockConfig",
    "BackflowTask",
    "DirectoryConfig",
    "HollowFairyConfig",
    "HollowMap",
    "PopupWindowConfig",
)
# TextAsset names use the hash of the lower-case stem, without a path or extension.
TABLE_ASSETS = {
    str(xxhash.xxh64((n + "TemplateTb").lower().encode()).intdigest()): n
    for n in (*TABLE_NAMES, *LEGACY_TABLES, *STARTUP_TABLES)
}
# This map is a named FlexBuffer asset, not a hashed FileCfg table.
TABLE_ASSETS["NPCTransformSplit"] = "NPCTransformSplit"
_GROUP = re.compile(r"Group_\d+")
_SCRIPT = re.compile(r"(?:GroupGraph|ViewObjectGraph)_\d+(?:_[A-Za-z0-9]+)*")
_VIEW = re.compile(r"ViewObject_\d+")
_BLOCK = re.compile(r"Blocks/Data/[0-9]+\.blk")


class SourceMismatch(ValueError):
    """No usable local proof for this particular input snapshot."""


@dataclass(frozen=True, slots=True)
class Asset:
    data: bytes
    block: str
    cab: str

    def reference(self) -> dict:
        return {"block": self.block, "cab": self.cab, "sha256": hashlib.sha256(self.data).hexdigest()}


@dataclass(slots=True)
class DataAssets:
    revision: str
    manifest_hash: str
    tables: dict[str, Asset] = field(default_factory=dict)
    groups: dict[str, Asset] = field(default_factory=dict)
    scripts: dict[str, Asset] = field(default_factory=dict)
    views: dict[str, Asset] = field(default_factory=dict)
    blocks: dict[str, str] = field(default_factory=dict)
    unavailable_blocks: list[str] = field(default_factory=list)

    def add(self, name: str, asset: Asset) -> None:
        if name in TABLE_ASSETS:
            target, key = self.tables, TABLE_ASSETS[name]
        elif _GROUP.fullmatch(name):
            # Some ViewObject packages reuse a Group_* asset name.
            package = flexbuffers.GetRoot(asset.data).AsMap
            if not any(key.Value == "Group" for key in package.Keys):
                return
            target, key = self.groups, name
        elif _VIEW.fullmatch(name) or name == "ConfigGroupRegistry":
            target, key = self.views, name
        elif _SCRIPT.fullmatch(name) or (
            name
            and name.encode() in asset.data[: len(name) + 6]
            and any(k in asset.data for k in (b"ParallelGraphInput", b"SubGraphInputNode", b"OnStartNode"))
        ):
            target, key = self.scripts, name
        else:
            return
        if key in target and target[key].data != asset.data:
            raise SourceMismatch(f"同一数据清单中出现不同版本的 {key}")
        target.setdefault(key, asset)


def _text_asset(raw: bytes) -> tuple[str, bytes]:
    if len(raw) < 8:
        raise SourceMismatch("TextAsset 头不完整")
    size = struct.unpack_from("<I", raw)[0]
    offset = (size + 7) & ~3
    if offset + 4 > len(raw):
        raise SourceMismatch("TextAsset 名称超出文件")
    name = raw[4 : 4 + size].decode("utf-8")
    length = struct.unpack_from("<I", raw, offset)[0]
    if offset + 4 + length > len(raw):
        raise SourceMismatch(f"TextAsset {name} 数据不完整")
    return name, raw[offset + 4 : offset + 4 + length]


def _assets(cab: bytes) -> Iterator[tuple[str, bytes]]:
    import UnityPy

    # This narrow prefilter only saves opening unrelated assets. Identity is
    # checked from the serialized TextAsset and again from the payload.
    if not any(
        marker in cab
        for marker in (
            b"GroupGraph_",
            b"ConfigLevelDataPackage",
            b"ConfigGroupRegistry",
            b"ViewObjectGraph_",
            b"ParallelGraphInput",
            b"SubGraphInputNode",
            b"OnStartNode",
        )
    ) and not any(name.encode("ascii") in cab for name in TABLE_ASSETS):
        return
    env = UnityPy.load(cab)
    for obj in env.objects:
        if obj.class_id == 49:
            yield _text_asset(obj.get_raw_data())


def data_manifest(game: Path) -> Path | None:
    for blocks in resource_block_dirs(game):
        parent = blocks.parent
        path = parent / ("data_version_persist" if parent.name == "Persistent" else "data_version")
        if path.is_file():
            return path
    return None


def load_assets(game: Path, manifest: Path) -> DataAssets:
    """Use one manifest with patch-first resolution and content checks for base fallback."""
    raw = manifest.read_bytes()
    revision_file = manifest.with_name("data_revision")
    revision = revision_file.read_text(encoding="utf-8-sig").strip() if revision_file.exists() else ""
    result = DataAssets(revision, hashlib.sha256(raw).hexdigest())
    entries = json.loads(raw)["files"]
    roots = [p.parent for p in resource_block_dirs(game)]
    for entry in entries:
        remote = entry.get("remoteName", "")
        tags = set(entry.get("tags") or ())
        if not _BLOCK.fullmatch(remote) or not tags.intersection({1, 2, 3}):
            continue
        expected_hash = str(entry["md5"])  # Data manifests store decimal xxh64 under this key.
        for parent in roots:
            path = parent / remote
            if not path.is_file() or path.stat().st_size != entry.get("fileSize"):
                continue
            data = path.read_bytes()
            if str(xxhash.xxh64(data).intdigest()) == expected_hash:
                break
        else:
            result.unavailable_blocks.append(remote)
            continue
        result.blocks[remote] = expected_hash
        for cab_name, cab in extract_mhy_named_files(data):
            for name, payload in _assets(cab):
                # The startup block also holds TransitionConfig. Do not
                # import arbitrary boot scripts into the quest graph.
                if not tags.intersection({2, 3}) and TABLE_ASSETS.get(name) not in STARTUP_TABLES:
                    continue
                result.add(name, Asset(payload, remote, cab_name))
    if absent := set(TABLE_NAMES) - result.tables.keys():
        raise SourceMismatch("缺少同版本配置 " + ", ".join(sorted(absent)))
    return result


@dataclass(frozen=True, slots=True)
class Member:
    config: int
    view: int
    parameters: tuple[tuple[str, int], ...]


@dataclass(frozen=True, slots=True)
class Suite:
    group: int
    index: int
    script: str
    trigger_keys: tuple[str, ...]
    bubbles: tuple[tuple[int, int], ...]
    parameters: tuple[tuple[str, int], ...] = ()
    members: tuple[Member, ...] = ()
    backstage: tuple[int, ...] = ()
    empty_init: bool = False
    member_ids: tuple[int, ...] = ()


def _parameters(graph, field: str = "InitParam") -> tuple[tuple[str, int], ...]:
    if not any(k.Value == field for k in graph.Keys):
        return ()
    values = {}
    for item in graph[field].AsVector:
        param = item.AsMap
        key = param["Key"].AsString
        if key in values or param["ParamType"].AsString != "Int":
            values[key] = None
        else:
            values[key] = param["IntValue"].AsInt
    return tuple((k, v) for k, v in values.items() if k and v is not None)


def _members(suite, group, views: dict[int, int], backstage: list[int]) -> Iterator[Member]:
    for ref in suite["RefMembers"].AsVector:
        member = ref.AsMap
        if any(k.Value == "Backstage" for k in member.Keys) and member["Backstage"].AsBool:
            backstage.append(member["ConfigID"].AsInt)
        overrides = member["ViewObjectOverrideMap"].AsMap
        key = "ConfigDFScriptTrait.InitParam"
        if not any(k.Value == key for k in overrides.Keys):
            continue
        options = overrides[key].AsMap
        params = tuple((key, value) for key, value in _parameters(options, "Elements") if value > 0)
        if not params:
            continue
        if not views:
            for slot in group["Members"].AsVector:
                obj = slot.AsMap
                mid = obj["ConfigID"].AsInt
                if mid in views or obj["Type"].AsString != "Global":
                    views[mid] = 0
                else:
                    views[mid] = obj["ViewObjectID"].AsInt
        config = member["ConfigID"].AsInt
        yield Member(config, views.get(config, 0), params)


def view_script(raw: bytes, expected: int) -> str | None:
    view = flexbuffers.GetRoot(raw).AsMap["ViewObject"].AsMap
    if view["ViewObjectID"].AsInt != expected:
        return None
    scripts = []
    for trait in view["Traits"].AsVector:
        value = trait.AsMap
        if value["$type"].AsString == "ConfigDFScriptTrait" and not value["isDisable"].AsBool:
            scripts.append(value["DFScriptName"].AsString)
    return scripts[0] if len(scripts) == 1 else None


def group_floors(raw: bytes) -> dict[int, list[int]]:
    result = {}
    for entry in flexbuffers.GetRoot(raw).AsMap["FloorEntries"].AsVector:
        floor = entry.AsMap["FloorID"].AsInt
        for group in entry.AsMap["GroupIDs"].AsVector:
            result.setdefault(group.AsInt, []).append(floor)
    return result


def group_triggers(raw: bytes, expected: int) -> list[str]:
    """Only accept trigger names backed by a collider in this exact group."""
    group = flexbuffers.GetRoot(raw).AsMap["Group"].AsMap
    if group["GroupId"].AsInt != expected:
        return []
    try:
        mapping = group["GameplayExternalData"].AsMap["TriggerMap"].AsMap
        return [
            key.Value for key in mapping.Keys
            if mapping[key.Value].AsMap["NameKey"].AsString == key.Value
            and mapping[key.Value].AsMap["Data"].AsMap["ColliderConfig"].IsMap
        ]
    except (KeyError, TypeError):
        return []


def _empty_init(graph, *, group_scope=False) -> bool:
    if graph is None:
        return False
    keys = {k.Value for k in graph.Keys}
    if group_scope and "OverrideParamOnSuiteSwitch" not in keys:
        return False
    return (
        "InitParam" in keys
        and graph["InitParam"].IsVector
        and not len(graph["InitParam"].AsVector)
        and ("OverrideParamOnSuiteSwitch" not in keys or not graph["OverrideParamOnSuiteSwitch"].AsBool)
    )


def group_suites(raw: bytes, expected: int) -> list[Suite]:
    """Resolve the graph name from ConfigGroup.SuiteV2List, not from numeric proximity."""
    group = flexbuffers.GetRoot(raw).AsMap["Group"].AsMap
    if group["GroupId"].AsInt != expected:
        raise SourceMismatch(f"配置组 ID 不一致 {expected}")
    result = []
    seen = set()
    views = {}
    # Group-level scripts can listen to quest phase changes even for V1
    # groups without a SuiteV2List. State 0 denotes the group scope only.
    for trait in group["GroupViewObjectTrait"].AsVector:
        value = trait.AsMap
        if value["$type"].AsString == "ConfigDFScriptTrait" and not value["isDisable"].AsBool:
            if script := value["DFScriptName"].AsString:
                result.append(Suite(expected, 0, script, (), (), empty_init=_empty_init(value, group_scope=True)))
    if group["SuiteVersion"].AsString != "V2":
        return result
    for ref in group["SuiteV2List"].AsVector:
        suite = ref.AsMap
        index = suite["Index"].AsInt
        if index in seen:
            raise SourceMismatch(f"配置组 {expected} 状态 {index} 重复")
        seen.add(index)
        graph = suite["SuiteGraph"].AsMap if suite["SuiteGraph"].IsMap else None
        script = graph["DFScriptName"].AsString if graph is not None else ""
        keys = tuple(k.AsString for k in suite["RefTriggerKey"].AsVector)
        # A terminal state can be a valid switch target without its own script.
        params = _parameters(graph) if graph is not None else ()
        backstage = []
        members = tuple(_members(suite, group, views, backstage))
        bubbles = tuple((m.config, v) for m in members for k, v in m.parameters if k == "BubblePerformID")
        empty_init = _empty_init(graph)
        member_ids = tuple(r.AsMap["ConfigID"].AsInt for r in suite["RefMembers"].AsVector)
        result.append(Suite(expected, index, script, keys, bubbles, params, members, tuple(backstage), empty_init, member_ids))
    return result
