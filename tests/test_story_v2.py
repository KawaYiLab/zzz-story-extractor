"""End-to-end checks for the additive format-1 indexes. No local game or network required."""

import gzip
import json

import pytest

from zzz_story.bundle import write_bundle
from zzz_story.cli import main
from zzz_story.domains.quest_steps import extract_quest_steps, verify_quest_documents
from zzz_story.extract import extract
from zzz_story.fetch import REQUIRED_FILES
from zzz_story.lore_machine import Documents
from zzz_story.preview import preview
from zzz_story.reader import CorpusReader
from zzz_story.sources.tables import ARCHIVE, PERFORM, QUESTS, Quest, performances
from zzz_story.story.catalog import scene_text
from zzz_story.story.index import QUEST_INDEX, SCENE_INDEX
from zzz_story.story.quests import QuestGraph
from zzz_story.textmap import TextMap
from zzz_story.validate import validate_output


def _write_fixture(data, archive_id):
    zh = {
        "Main_GalGame_Chapter240_124000028_001": "{M#哲}{F#铃}走在前面。",
        "Main_GalGame_Chapter240_124000028_002": "好。",
        "SceneTitle": "「与{M#哲}{F#铃}的故事」",
        "Intro": "{M#哲}{F#铃}穿过大门，来到街道上。",
        "Entry": "大门",
        "Q": "门后的事",
        "Desc": "大门",
        "Q2": "其他任务",
        "Desc2": "后院",
        "t8": "打开门",
        "t23": "进门",
        "t9": "进门",
        "d9": "走向街道。",
        "t2": "孤立目标",
    }
    en = {"Entry": "Door", "Q": "Behind", "Desc": "Door", "Q2": "Other", "Desc2": "Backyard"}

    def q(key, prev, following, **fields):
        return {
            "IPJDCPIGMJG": key,
            "GDBJBIOGFDH": f"QuestName_{key}",
            "IJAPIGKKCDG": f"t{key}",
            "DLCLJGNHEOJ": f"d{key}",
            "JEPIKPOANLD": prev,
            "KEMIMKKOEPA": following,
            **fields,
        }

    tables = {
        "TextMap/TextMapTemplateTb.json": zh,
        "TextMap/TextMap_ENTemplateTb.json": en,
        PERFORM: {
            "LKBLDNAAJBB": [
                {
                    "HIEFBLJIGBM": 124000028,
                    "IINGKMLPOON": "SceneTitle",
                    "MJOBJMPPGAP": "Intro",
                    "BEHBHMLCLPC": "Data/Main_GalGame_Chapter240_124000028.asset",
                }
            ]
        },
        ARCHIVE: [{"HIEFBLJIGBM": archive_id, "CHBNHJFKHCG": 124000028, "PFIJMODDEJK": "Entry"}],
        QUESTS: [
            q(9, [23], []),
            q(8, [], [23]),
            q(2, [], []),
            q(23, [8], [9]),
            q(120, [], [], GDBJBIOGFDH="Q", DLCLJGNHEOJ="Desc"),
            q(121, [], [], GDBJBIOGFDH="Q2", DLCLJGNHEOJ="Desc2"),
        ],
    }
    for name in REQUIRED_FILES:
        path = data / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(tables.get(name, {})), encoding="utf-8")


@pytest.mark.parametrize(
    ("archive_id", "status", "legacy_id"),
    [
        (124000028, "candidate", None),
        (12001, "agrees", 120),
        (12101, "conflict", 121),
    ],
)
def test_extract_pack_preview_and_candidate_boundaries(
    tmp_path, monkeypatch, capsys, archive_id, status, legacy_id
):
    monkeypatch.chdir(tmp_path)
    data = tmp_path / "data"
    _write_fixture(data, archive_id)
    target = tmp_path / "stage" / "v2.json.gz"
    args = ["--data-dir", str(data), "--game-dir", str(tmp_path / "none"), "--output", str(target)]
    assert main(args) == 0
    assert not (tmp_path / "out").exists()
    payload = json.loads(gzip.decompress(target.read_bytes()))
    assert payload["format"] == 1
    assert payload["manifest"]["ordering"] == {"mode": "catalog", "chronology_status": "unknown"}
    summary = payload["manifest"]["narrative"]
    assert summary["quests"]["edges"] == 2
    assert summary["route_pairs"] == 1 and summary["scenes"] == 1
    assert summary["description_matches"][status] == 1
    scene = json.loads(payload["lore"][SCENE_INDEX])
    assert scene["quest_id"] == legacy_id
    assert scene["title_key"] == "SceneTitle"
    assert scene["intro_key"] == "Intro"
    assert scene["description_match"]["quest_id"] == 120
    assert scene["description_match"]["status"] == status
    assert scene["description_match"]["archive_description_key"] == "Entry"
    story = [json.loads(line) for line in payload["story"].splitlines()]
    assert len(story) == 3
    assert all(r.get("quest_id") == legacy_id and r["chronology_status"] == "unknown" for r in story)
    assert all("description_match" not in r for r in story)
    assert all("哲穿过大门" in r["scene_intro"] and "铃穿过大门" in r["scene_intro"] for r in story)
    steps = [json.loads(line) for line in payload["lore"][QUEST_INDEX].splitlines()]
    assert len(steps) == 6
    docs = [json.loads(line) for line in payload["lore"]["documents.jsonl"].splitlines()]
    assert "interknot/任务步骤.md" in docs[0]["covered_source_files"]
    by_id = {doc["doc_id"]: doc for doc in docs[1:]}
    path = by_id["lore:interknot:quest_steps:8"]
    assert [i["source_key"] for i in path["items"]] == ["t8", "t23", "t9", "d9"]
    assert [i["scene_id"] for i in path["items"]] == ["8", "23", "9", "9"]
    assert [i["text"] for i in path["items"]] == ["打开门", "进门", "进门", "走向街道。"]
    assert "lore:interknot:quest_steps:2" in by_id
    original = target.read_bytes()
    scene_args = dict(chapter="Chapter240", scene="124000028")
    for side, name, other in (("F", "铃", "哲"), ("M", "哲", "铃")):
        view = preview(target, route=side, **scene_args)
        assert f"与{name}的故事" in view and f"{name}走在前面" in view and f"{name}穿过大门" in view
        assert other not in view and "2 / 3" in view
    assert "3 / 3" in preview(target, **scene_args)
    chapter = preview(target, chapter="Chapter240", route="M")
    assert "1 场" in chapter and "2 / 3" in chapter and "124000028  与哲的故事" in chapter
    with pytest.raises(ValueError, match="查无匹配"):
        preview(target, chapter="Chapter240", family="Chat")
    capsys.readouterr()
    assert main(["preview", "--source", str(target), "--quest", "23"]) == 0
    view = capsys.readouterr().out
    assert view.index("8  打开门") < view.index("23  进门") < view.index("9  进门")
    assert "孤立目标" not in view
    assert "没有相邻步骤" in preview(target, quest=2)
    assert main(["preview", "--source", str(target), "--scene", "124000028"]) == 1
    assert main(["preview", "--source", str(target), "--quest", "999"]) == 1
    assert target.read_bytes() == original
    # An invalid future snapshot must not replace the previous valid bundle.
    (data / QUESTS).write_text('[{"IPJDCPIGMJG": 8, "KEMIMKKOEPA":[23], "JEPIKPOANLD":[]}]')
    assert main(args) == 1
    assert target.read_bytes() == original


def test_named_missing_and_placeholder_nodes_split_searchable_paths(tmp_path):
    nodes = {
        i: Quest(i, f"n{i}", f"d{i}", f"t{i}", 5, (i - 1,) if i > 1 else (), (i + 1,) if i < 8 else ())
        for i in range(1, 9)
    }
    tm = TextMap(
        {
            "t1": "出发",
            "n2": "单独的任务",
            "t2": "已收录",
            "t3": "到达",
            "d4": "XXXXX",
            "t5": "t5",
            "t6": "进行同步测试",
            "d6": "【占位】",
            "t7": "某个对话",
            "d7": "主城内对话镜头测试任务",
            "d8": "和{M#哥哥}{F#妹妹}交谈",
        },
        "CHS",
    )
    machine = Documents(tm, "M")
    counts = extract_quest_steps(QuestGraph(nodes), machine, tmp_path)
    assert counts == {"lore_quest_steps": 4, "lore_quest_step_documents": 4}
    docs = list(machine.documents.values())
    assert [doc["entity_id"] for doc in docs] == ["1", "3", "6", "8"]
    assert [i["source_key"] for i in docs[2]["items"]] == ["t6"]
    assert docs[-1]["items"][0]["text_variants"] == {"M": "和哥哥交谈", "F": "和妹妹交谈"}


def test_titles_and_intros_are_scoped_by_asset_and_preserve_inner_quotes():
    text = TextMap(
        {"x": "意料之外的「医生」", "y": "「『GAL』」", "a": "甲章剧情梗概", "b": "乙章剧情梗概"}, "CHS"
    )
    rows = [
        {"BEHBHMLCLPC": "Main_GalGame_Chapter000_01.asset", "IINGKMLPOON": "x", "MJOBJMPPGAP": "a"},
        {"BEHBHMLCLPC": "Main_GalGame_Chapter010_01.asset", "IINGKMLPOON": "y", "MJOBJMPPGAP": "b"},
    ]
    catalog = scene_text(performances(rows), text)
    assert catalog.lookup("Chapter000", "GalGame", "01") == "意料之外的「医生」"
    assert catalog.lookup("Chapter010", "GalGame", "01") is None
    lines = [
        {"family": "GalGame", "scene": "01", "source_key": f"Main_GalGame_Chapter{token}_01_01"}
        for token in ("000", "010", "020")
    ]
    assert catalog.attach_intros(lines) == {"a", "b"}
    assert [r.get("scene_intro") for r in lines] == ["甲章剧情梗概", "乙章剧情梗概", None]


def test_reused_source_is_retained_once_per_step_and_never_deduplicated_across_steps(tmp_path):
    nodes = {
        1: Quest(1, "", "shared", "shared", 5, (), (2,)),
        2: Quest(2, "", "other", "shared", 5, (1,), ()),
    }
    graph = QuestGraph(nodes)
    text = TextMap({"shared": "看看{M#妹妹}{F#哥哥}在做什么", "other": "回到店内"}, "CHS")
    machine = Documents(text, "M")
    counts = extract_quest_steps(graph, machine, tmp_path)
    docs = list(machine.documents.values())
    assert len(docs) == 1
    items = docs[0]["items"]
    assert [(i["scene_id"], i["source_key"]) for i in items] == [("1", "shared"), ("2", "shared"), ("2", "other")]
    records = list(graph.records(text))
    verify_quest_documents(graph, records, docs, counts)
    records[0]["target"] = "被错误改写的原文"
    with pytest.raises(ValueError, match="多种原文"):
        verify_quest_documents(graph, records, docs, counts)


def test_full_perform_id_with_explicit_main_asset_cannot_leak_to_another_chapter():
    row = {
        "HIEFBLJIGBM": 124000028,
        "IINGKMLPOON": "k",
        "BEHBHMLCLPC": "Main_GalGame_Chapter240_124000028.asset",
    }
    catalog = scene_text(performances([row]), TextMap({"k": "本章标题"}, "CHS"))
    assert catalog.lookup("Chapter240", "GalGame", "124000028") == "本章标题"
    assert catalog.lookup("Chapter250", "GalGame", "124000028") is None
    assert catalog.lookup("Chapter240", "Timeline", "124000028") is None


def test_reader_respects_jsonl_separator_and_legacy_boundary(tmp_path):
    path = tmp_path / "old.gz"
    data = {"format": 1, "manifest": {}, "story": '{"line":"一\u2028二"}\n'}
    path.write_bytes(gzip.compress(json.dumps(data).encode()))
    assert list(CorpusReader(path, "story.jsonl").rows("story.jsonl")) == [{"line": "一\u2028二"}]
    with pytest.raises(ValueError, match="V2"):
        preview(path, quest=3)


def test_corrupt_index_is_rejected_before_opening_bundle(tmp_path):
    data, out = tmp_path / "data", tmp_path / "work"
    _write_fixture(data, 12101)
    extract(out_dir=out, data_dir=data, game_dir=tmp_path / "none")
    assert not validate_output(out)
    target = tmp_path / "existing.gz"
    target.write_bytes(b"old")
    path = out / "lore" / SCENE_INDEX
    original = path.read_bytes()
    for name, value in [
        ("first_line", "another-scene"),
        ("route_pairs", []),
        ("choice_groups", [["line1", "line2"]]),
        ("quest_id", 120),
        ("description_match", {**json.loads(original)["description_match"], "status": "agrees"}),
    ]:
        path.write_text(json.dumps({**json.loads(original), name: value}), encoding="utf-8")
        assert [issue.code for issue in validate_output(out)] == ["invalid-narrative-index"]
        with pytest.raises(ValueError):
            write_bundle(out, target)
        assert target.read_bytes() == b"old"
    path.write_bytes(original)
    documents = out / "lore" / "documents.jsonl"
    rows = [json.loads(line) for line in documents.read_text(encoding="utf-8").splitlines()]
    doc = next(r for r in rows if r.get("doc_id") == "lore:interknot:quest_steps:8")
    doc["items"].reverse()
    documents.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    with pytest.raises(ValueError, match="步骤文档的顺序"):
        write_bundle(out, target)
    assert target.read_bytes() == b"old"
    (out / "lore" / QUEST_INDEX).unlink()
    with pytest.raises(ValueError, match="缺少剧情索引"):
        write_bundle(out, target)
    assert target.read_bytes() == b"old"
