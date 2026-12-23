"""Names and column spellings for replay, Perform and quest configuration.

Older columns with a known equivalent are resolved by filecfg.field_value.
The step graph only uses verified 3.4 columns. Missing columns stay unknown.
"""

from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

from ..filecfg import (
    CommonFields,
    PerformFields,
    QuestFields,
    ReplayFields,
    field_value,
    table_rows,
)

PERFORM = "FileCfg/PerformTemplateTb.json"
ARCHIVE = "FileCfg/ArchivePerformTemplateTb.json"
QUESTS = "FileCfg/QuestConfigTemplateTb.json"
AVATAR = "FileCfg/AvatarBaseTemplateTb.json"
ONGOING = "FileCfg/OngoingTipsConfigTemplateTb.json"


class InputTables:
    """A cache owned by one extraction. Asset readers can share the original JSON."""

    def __init__(self, paths: dict[str, Path], reader: Callable[[Path], object]):
        self.paths = paths
        self._reader = reader
        self._loaded: dict[Path, object] = {}

    def read(self, path: Path) -> object:
        if path not in self._loaded:
            self._loaded[path] = self._reader(path)
        return self._loaded[path]

    def get(self, name: str) -> object | None:
        path = self.paths.get(name)
        return self.read(path) if path and path.is_file() else None

    def release(self, *names: str) -> None:
        for name in names:
            if path := self.paths.get(name):
                self._loaded.pop(path, None)


@dataclass(frozen=True, slots=True)
class Perform:
    id: str
    title_key: str
    intro_key: str
    asset: str
    alternate_asset: str


@dataclass(frozen=True, slots=True)
class Replay:
    position: int
    id: int
    scene: str
    description_key: str


@dataclass(frozen=True, slots=True)
class Quest:
    id: int
    name_key: str = ""
    description_key: str = ""
    target_key: str = ""
    kind: int | None = None
    previous: tuple[int, ...] | None = None
    following: tuple[int, ...] | None = None


def _string(value: object) -> str:
    return value if isinstance(value, str) else ""


def performances(payload: object) -> Iterator[Perform]:
    for row in table_rows(payload, source=PERFORM):
        yield Perform(
            str(field_value(row, CommonFields.ID) or ""),
            _string(field_value(row, PerformFields.TITLE_KEY)),
            _string(field_value(row, PerformFields.INTRO_KEY)),
            _string(field_value(row, PerformFields.WISE_ASSET)),
            _string(field_value(row, PerformFields.BELLE_ASSET)),
        )


def replays(payload: object) -> list[Replay]:
    result = []
    for position, row in enumerate(table_rows(payload, source=ARCHIVE)):
        scene = field_value(row, ReplayFields.SCENE)
        archive_id = field_value(row, CommonFields.ID)
        if type(scene) not in (int, str) or not scene or type(archive_id) is not int or archive_id <= 0:
            raise ValueError(f"{ARCHIVE} 记录 {position} 的场景或回放 ID 无效，请检查字段映射")
        result.append(Replay(position, archive_id, str(scene), _string(row.get(ReplayFields.DESCRIPTION_KEY))))
    # A shared scene cannot be assigned a specific replay or quest.
    counts = Counter(r.scene for r in result)
    return [r for r in result if counts[r.scene] == 1]


def link_ids(values: object, column: str, quest_id: int) -> tuple[int, ...]:
    if not isinstance(values, list) or any(type(v) is not int or v <= 0 for v in values):
        raise ValueError(f"任务 {quest_id} 的 {column} 应为正整数列表")
    if len(values) != len(set(values)):
        raise ValueError(f"任务 {quest_id} 的 {column} 存在重复关联")
    return tuple(values)


def _links(row: dict, column: str, quest_id: int) -> tuple[int, ...] | None:
    if column not in row:
        return None
    return link_ids(row[column], column, quest_id)


def quests(payload: object) -> dict[int, Quest]:
    result = {}
    for position, row in enumerate(table_rows(payload, source=QUESTS)):
        quest_id = field_value(row, QuestFields.ID)
        if type(quest_id) is not int or quest_id <= 0:
            raise ValueError(f"{QUESTS} 记录 {position} 缺少有效任务 ID，请检查字段映射")
        if quest_id in result:
            raise ValueError(f"{QUESTS} 重复任务 ID {quest_id}")
        kind = row.get(QuestFields.KIND)
        result[quest_id] = Quest(
            quest_id,
            _string(field_value(row, QuestFields.NAME_KEY)),
            _string(row.get(QuestFields.DESCRIPTION_KEY)),
            _string(row.get(QuestFields.TARGET_KEY)),
            kind if type(kind) is int else None,
            _links(row, QuestFields.PREVIOUS, quest_id),
            _links(row, QuestFields.FOLLOWING, quest_id),
        )
    return result
