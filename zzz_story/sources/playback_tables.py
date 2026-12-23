"""3.4 FileCfg projections used to connect quest conditions to local execution graphs.

Slot numbers are FlatBuffer field positions, not positions in a JSON object.
Verify shared tables against the text extraction before joining either dataset.
"""

from __future__ import annotations

import re
import struct
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field

from ..filecfg import CommonFields, ReplayFields, TipFields, field_value, table_rows
from ..story.quests import QuestGraph
from .gameplay import DataAssets, SourceMismatch
from .tables import ARCHIVE, ONGOING, PERFORM, QUESTS, InputTables, performances


@dataclass(frozen=True, slots=True)
class Row:
    data: bytes
    position: int

    def _offset(self, slot: int) -> int | None:
        vtable = self.position - struct.unpack_from("<i", self.data, self.position)[0]
        if vtable < 0:
            raise SourceMismatch("FileCfg 表偏移无效")
        length = struct.unpack_from("<H", self.data, vtable)[0]
        entry = 4 + slot * 2
        if entry + 2 > length:
            return None
        relative = struct.unpack_from("<H", self.data, vtable + entry)[0]
        return self.position + relative if relative else None

    def number(self, slot: int) -> int:
        offset = self._offset(slot)
        return struct.unpack_from("<i", self.data, offset)[0] if offset is not None else 0

    def flag(self, slot: int) -> bool:
        offset = self._offset(slot)
        value = self.data[offset] if offset is not None else 0
        if value not in (0, 1):
            raise SourceMismatch("FileCfg 布尔值无效")
        return bool(value)

    def text(self, slot: int) -> str:
        offset = self._offset(slot)
        if offset is None:
            return ""
        return _text(self.data, offset)

    def strings(self, slot: int) -> tuple[str, ...]:
        offset = self._offset(slot)
        if offset is None:
            return ()
        return tuple(_text(self.data, i) for i in _vector(self.data, offset))

    def numbers(self, slot: int) -> tuple[int, ...]:
        offset = self._offset(slot)
        if offset is None:
            return ()
        return tuple(_uint(self.data, i) for i in _vector(self.data, offset))

    def structs(self, slot: int, layout: struct.Struct) -> tuple[tuple, ...]:
        """FlatBuffer inline structs have a fixed stride and no per-element pointer."""
        offset = self._offset(slot)
        if offset is None:
            return ()
        start = _target(self.data, offset)
        end = start + 4 + layout.size * _uint(self.data, start)
        if end > len(self.data):
            raise SourceMismatch("FileCfg 结构体列表不完整")
        return tuple(layout.iter_unpack(memoryview(self.data)[start + 4 : end]))


def _uint(raw: bytes, pos: int) -> int:
    return struct.unpack_from("<I", raw, pos)[0]


def _target(raw: bytes, pos: int) -> int:
    target = pos + _uint(raw, pos)
    if target <= pos or target + 4 > len(raw):
        raise SourceMismatch("FileCfg 引用无效")
    return target


def _vector(raw: bytes, offset: int) -> range:
    start = _target(raw, offset)
    end = start + 4 + 4 * _uint(raw, start)
    if end > len(raw):
        raise SourceMismatch("FileCfg 列表不完整")
    return range(start + 4, end, 4)


def _text(raw: bytes, offset: int) -> str:
    start = _target(raw, offset)
    length = _uint(raw, start)
    if start + 4 + length > len(raw):
        raise SourceMismatch("FileCfg 文本超出表范围")
    return raw[start + 4 : start + 4 + length].decode("utf-8")


def rows(raw: bytes) -> Iterator[Row]:
    header = Row(raw, _target(raw, 0))
    offset = header._offset(0)
    if offset is None:
        raise SourceMismatch("缺少 FileCfg 记录列表")
    for pointer in _vector(raw, offset):
        yield Row(raw, _target(raw, pointer))


@dataclass(frozen=True, slots=True)
class Condition:
    kind: int
    arguments: str


@dataclass(frozen=True, slots=True)
class Performance:
    kind: int
    wise: str
    belle: str
    title_key: str


@dataclass(frozen=True, slots=True)
class Episode:
    name_key: str
    archive_ids: tuple[int, ...]
    tape_id: int = 0
    number_key: str = ""


@dataclass(frozen=True, slots=True)
class Tape:
    name_key: str
    chapter_key: str
    resources: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class CityFile:
    path: str
    overrides: str
    quests: tuple[int, ...]


@dataclass(slots=True)
class GameplayTables:
    conditions: dict[int, Condition] = field(default_factory=dict)
    # QuestConfig has separate activation and completion expressions.
    expressions: dict[int, tuple[str, str]] = field(default_factory=dict)
    parents: dict[int, int] = field(default_factory=dict)
    city_targets: dict[int, tuple[int, ...]] = field(default_factory=dict)
    city_labels: dict[int, str] = field(default_factory=dict)
    parent_resources: dict[int, tuple[int, ...]] = field(default_factory=dict)
    subquests: dict[int, tuple[int, int]] = field(default_factory=dict)
    city_scripts: dict[int, tuple[str, tuple[int, ...]]] = field(default_factory=dict)
    city_roots: set[int] = field(default_factory=set)
    city_files: dict[int, CityFile] = field(default_factory=dict)
    floors: dict[int, int] = field(default_factory=dict)
    big_scene: dict[int, dict] = field(default_factory=dict)
    journey_next: dict[int, tuple[int, ...]] = field(default_factory=dict)
    journey_details: dict[int, dict] = field(default_factory=dict)
    journey_quests: dict[int, tuple[int, ...]] = field(default_factory=dict)
    episodes: dict[int, Episode] = field(default_factory=dict)
    tapes: dict[int, Tape] = field(default_factory=dict)
    archive: dict[int, int] = field(default_factory=dict)
    archive_titles: dict[int, str] = field(default_factory=dict)
    archive_descriptions: dict[int, str] = field(default_factory=dict)
    battle_descriptions: dict[int, str] = field(default_factory=dict)
    battles: dict[int, str] = field(default_factory=dict)
    perform: dict[int, Performance] = field(default_factory=dict)
    ongoing: dict[int, list[str]] = field(default_factory=dict)
    ongoing_positions: dict[int, list[int]] = field(default_factory=dict)


def consecutive_tips(positions: list[int], keys: list[str]) -> bool:
    """A single cue may reference just one position of a longer exchange."""
    return (
        bool(keys)
        and len(positions) == len(keys) == len(set(keys))
        and all(type(i) is int and i > 0 for i in positions)
        and (len(keys) == 1 or positions == list(range(1, len(keys) + 1)))
    )


def scene_binding(row: Row) -> dict:
    """The group list and the marked objects can point at different groups."""
    groups = list(row.numbers(1))
    markers = row.text(2)
    result = {"groups": groups, "markers": []}
    if markers:
        if not re.fullmatch(r"[1-9][0-9]*:[0-9]+(?:\|[1-9][0-9]*:[0-9]+)*", markers):
            result["unparsed"] = markers
        else:
            result["markers"] = [list(map(int, marker.split(":"))) for marker in markers.split("|")]
    return result


def load_tables(assets: DataAssets, quests: QuestGraph) -> GameplayTables:
    def table(name: str) -> Iterator[tuple[int, Row]]:
        seen = set()
        for row in rows(assets.tables[name].data):
            key = row.number(0)
            if key in seen and name != "OngoingTipsConfig":
                raise SourceMismatch(f"{name} ID 重复 {key}")
            seen.add(key)
            yield key, row

    result = GameplayTables()
    for key, row in table("QuestConfig"):
        quest = quests.nodes.get(key)
        if quest is None or (row.text(1), row.text(3), row.text(4), row.numbers(23), row.numbers(30)) != (
            quest.name_key,
            quest.description_key,
            quest.target_key,
            quest.previous,
            quest.following,
        ):
            raise SourceMismatch(f"任务配置与本机数据不一致 {key}")
        result.expressions[key] = row.text(11), row.text(12)
    if result.expressions.keys() != quests.nodes.keys():
        raise SourceMismatch("任务集合与本机数据不一致")
    for key, row in table("MainCityQuest"):
        result.city_labels[key] = row.text(6)
        if parent := row.number(11):
            result.parents[key] = parent
            # A guidance marker may be a location or prop, even for a conversation.
            result.city_targets[key] = row.numbers(38)
    for key, row in table("SubQuest"):
        owner = row.number(1)
        if key not in quests.nodes or owner not in quests.nodes or key == owner:
            raise SourceMismatch(f"子任务配置无效 {key}")
        result.subquests[key] = (owner, row.number(4))
    city_files = list(table("MainCityGraphConfig"))
    script_names = Counter(r.text(6) for _, r in city_files)
    for key, row in city_files:
        if row.text(6) and row.numbers(3):
            result.city_scripts[key] = (row.text(6), row.numbers(3))
            if len(row.numbers(3)) == 1 and not row.text(2) and not row.text(1) and script_names[row.text(6)] == 1:
                result.city_roots.add(key)
        elif row.text(1) and row.numbers(3):
            result.city_files[key] = CityFile(row.text(1), row.text(2), row.numbers(3))
    for key, row in table("BigSceneQuest"):
        result.big_scene[key] = scene_binding(row)
        if floor := row.number(7):
            result.floors[key] = floor
    result.conditions = {k: Condition(r.number(4), r.text(1)) for k, r in table("ConditionConfig")}
    for key, row in table("JourneyNode"):
        result.journey_next[key] = row.numbers(4)
        result.journey_details[key] = {
            "kind": row.number(10),
            "chapter": row.number(11),
            "name_key": row.text(8),
            "description_key": row.text(6),
            "activation": row.text(5),
            "completion": row.text(7),
        }
    result.journey_quests = {k: r.numbers(1) for k, r in table("JourneyQuestJump")}
    result.parent_resources = {k: r.numbers(38) for k, r in table("SpecialQuest")}
    result.tapes = {k: Tape(r.text(1), r.text(11), r.numbers(16)) for k, r in table("HollowArchive")}
    result.episodes = {
        k: Episode(r.text(7), r.numbers(13), r.number(1), r.text(2)) for k, r in table("ArchiveFileQuest")
    }
    for key, row in table("ArchivePerform"):
        result.archive[key] = row.number(4)
        result.archive_titles[key] = row.text(1)
        result.archive_descriptions[key] = row.text(2)
    for key, row in table("ArchiveBattleQuest"):
        result.battles[key] = row.text(1)
        result.battle_descriptions[key] = row.text(2)
    result.perform = {k: Performance(r.number(1), r.text(2), r.text(3), r.text(8)) for k, r in table("Perform")}
    for key, row in table("OngoingTipsConfig"):
        result.ongoing_positions.setdefault(key, []).append(row.number(4))
        if text_key := row.text(6):
            result.ongoing.setdefault(key, []).append(text_key)
    return result


def verify_snapshot(tables: GameplayTables, inputs: InputTables) -> None:
    """Check the actual join columns as well as the client's version string.

    Even two hotfixes with the same version can disagree on an asset, a
    condition or a text key. In that case there is no safe playback join.
    """
    expressions = {
        row["IPJDCPIGMJG"]: (row["OPJJLDOKJGH"], row["LIHGEPGANJJ"])
        for row in table_rows(inputs.get(QUESTS), source=QUESTS)
    }
    if expressions != tables.expressions:
        raise SourceMismatch("任务条件与本机数据不一致")
    archive = {
        field_value(row, CommonFields.ID): field_value(row, ReplayFields.SCENE)
        for row in table_rows(inputs.get(ARCHIVE), source=ARCHIVE)
    }
    if archive != tables.archive:
        raise SourceMismatch("回放与本机数据不一致")
    if tables.archive_descriptions:
        descriptions = {
            field_value(row, CommonFields.ID): row.get(ReplayFields.DESCRIPTION_KEY) or ""
            for row in table_rows(inputs.get(ARCHIVE), source=ARCHIVE)
        }
        if descriptions != tables.archive_descriptions:
            raise SourceMismatch("回放简介键与本机数据不一致")
    records = list(performances(inputs.get(PERFORM)))
    if len(records) != len(tables.perform):
        raise SourceMismatch("演出表大小与本机数据不一致")
    for row in records:
        local = tables.perform.get(int(row.id))
        if not local or (row.asset, row.alternate_asset, row.title_key) != (
            local.wise,
            local.belle,
            local.title_key,
        ):
            raise SourceMismatch(f"演出资源与本机数据不一致 {row.id}")
    ongoing = {}
    positions = {}
    for row in table_rows(inputs.get(ONGOING), source=ONGOING):
        group = field_value(row, TipFields.ID)
        positions.setdefault(group, []).append(row.get("GPEIMHCNOGC"))
        if key := field_value(row, TipFields.TEXT_KEY):
            ongoing.setdefault(group, []).append(key)
    if ongoing != tables.ongoing:
        raise SourceMismatch("行进对白与本机数据不一致")
    # Older source exports omit this column. Keep their text usable
    # without claiming verified positions for incompatible groups.
    tables.ongoing_positions = {
        k: seq
        for k, seq in tables.ongoing_positions.items()
        if seq == positions.get(k) and consecutive_tips(seq, ongoing.get(k, []))
    }
