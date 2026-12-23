import hashlib
import json

import pytest

from scripts.compare_corpus import compare, main
from zzz_story.bundle import write_bundle
from zzz_story.playback.recovery import extend_media
from zzz_story.playback.storage import ALL_FILES
from zzz_story.writers import write_json, write_jsonl


def corpus(root, *, title="之前", body="你好", additions=False, duplicate=False, reverse=False):
    root.mkdir()
    write_json(root / "manifest.json", {"source_version": "3.4.0"})
    first = {
        "line_id": "one",
        "scene_title": title,
        "chapter": "Chapter000",
        "scene": "027",
        "family": "GalGame",
        "text": body,
    }
    second = {**first, "line_id": "two", "text": "另一句"}
    lines = [first, second]
    if duplicate:
        lines.append(first)
    write_jsonl(reversed(lines) if reverse else lines, root / "story.jsonl")
    for name in ("extra", "supplement"):
        write_jsonl([], root / f"{name}.jsonl")
    items = [{"record_type": "manifest"}, {"doc_id": "old", "items": ["ref1"]}]
    if additions:
        items.append({"doc_id": "new", "items": ["ref2"]})
    write_jsonl(items, root / "lore/documents.jsonl")
    return root


def test_compare_bundle_and_directory_accepts_only_document_additions_and_story_titles(tmp_path, capsys):
    before = corpus(tmp_path / "before")
    after = corpus(tmp_path / "after", title="之后", additions=True)
    zipped = tmp_path / "before.gz"
    write_bundle(before, zipped)
    assert main([str(zipped), str(after), "--check"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["members"]["lore/documents.jsonl"]["added"] == 1
    assert result["story_titles"]["changed_scenes"] == 1
    assert result["story_titles"]["changed_lines"] == 2
    assert result["story_titles"]["replaced"] == 1
    assert main([str(after), str(before), "--check"]) == 1


@pytest.mark.parametrize("changes", [{"reverse": True}, {"body": "改过的文本"}])
def test_compare_catches_reordering_and_source_edits(tmp_path, changes, capsys):
    before = corpus(tmp_path / "one")
    after = corpus(tmp_path / "two", **changes)
    assert main([str(before), str(after), "--check"]) == 1
    report = capsys.readouterr().out
    assert json.loads(report)["members"]["story.jsonl"]["changed"] > 0
    assert "改过的文本" not in report


def test_compare_rejects_duplicate_ids(tmp_path):
    with pytest.raises(ValueError, match="重复"):
        compare(corpus(tmp_path / "one"), corpus(tmp_path / "two", duplicate=True))


def test_playback_compare_still_protects_intra_scene_order_and_all_existing_content(tmp_path):
    before = corpus(tmp_path / "initial")
    for name, changes in (
        ("reverse", {"reverse": True}),
        ("body", {"body": "不应替换"}),
        ("titles", {"title": "不应修改"}),
        ("docs", {"additions": True}),
    ):
        assert main([str(before), str(corpus(tmp_path / name, **changes)), "--check-playback"]) == 1
    after = corpus(tmp_path / "with-video")
    video = {
        "family": "CS",
        "context_status": "video_resource",
        "line_id": "SUP_C330_EP060_010",
        "source_key": "C330_EP060_010",
        "video": {"resource": "C330_EP060", "perform_ids": ["123"]},
    }
    write_jsonl([video], after / "supplement.jsonl")
    assert main([str(before), str(after), "--check-playback"]) == 0
    write_jsonl([{**video, "family": "Comic"}], after / "supplement.jsonl")
    assert main([str(before), str(after), "--check-playback"]) == 1


def test_legacy_mode_protects_old_order_and_requires_reproducible_additions(tmp_path):
    before = corpus(tmp_path / "old")
    after = corpus(tmp_path / "new")
    row = {
        "line_id": "EX_GalGame_Old",
        "source_key": "GalGame_Old",
        "domain": "legacy",
        "chapter": "legacy.Perform",
        "family": "GalGame",
        "scene": "55",
        "order_source": "perform_node",
        "line_type": "narration",
        "recovered_from": "perform:55",
        "text": "转场",
        "perform": {"occurrences": [{"asset": "a", "section": 0, "node": 0, "is_option": False}]},
    }
    media = extend_media(
        {"id": "perform:55", "lines": [], "dialogue": {"a": {"sections": [[{"say": ["GalGame_Old"]}]]}}}, [row]
    )
    path = after / "lore" / ALL_FILES["media"]
    write_jsonl([media], path)
    info = {
        "files": ALL_FILES,
        "sha256": {"media": hashlib.sha256(path.read_bytes()).hexdigest()},
        "diagnostics": {"dialogue": {"recovered": [row["line_id"]]}},
    }
    write_json(after / "manifest.json", {"source_version": "3.4.0", "playback": info})
    args = [str(before), str(after), "--check-legacy"]
    write_jsonl([row], after / "extra.jsonl")
    assert main(args) == 0 and main(args[:-1] + ["--check-playback"]) == 1
    write_jsonl([{**row, "text": "改写"}], after / "extra.jsonl")
    assert main(args) == 1
    write_jsonl([row, {"line_id": "added"}], after / "extra.jsonl")
    assert main(args) == 1
    write_jsonl([row], after / "extra.jsonl")
    write_jsonl(
        [{"record_type": "manifest"}, {"doc_id": "old", "items": ["ref1"]}, {"doc_id": "other"}],
        after / "lore/documents.jsonl",
    )
    assert main(args) == 1
