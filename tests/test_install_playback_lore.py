import json

import pytest

from scripts.install_playback_lore import install


def _corpus(tmp_path, version="3.4.0"):
    corpus = tmp_path / "corpus"
    (corpus / "lore").mkdir(parents=True)
    (corpus / "story.jsonl").write_text("{}\n", encoding="utf8")
    (corpus / "manifest.json").write_text(
        json.dumps({"source_version": version}), encoding="utf8"
    )
    return corpus


def _reading(tmp_path):
    reading = tmp_path / "reading"
    reading.mkdir()
    (reading / "README.md").write_text("# 顺读\n", encoding="utf8")
    (reading / "Chapter00-route-F.md").write_text("# 序章\n", encoding="utf8")
    (reading / "Chapter00-route.jsonl").write_text('{"position":1}\n', encoding="utf8")
    (reading / "random.tmp").write_text("skip", encoding="utf8")
    return reading


def test_install_preserves_selected_files_and_records_hashes(tmp_path):
    corpus = _corpus(tmp_path)
    result = install(corpus, _reading(tmp_path))
    target = corpus / "lore/playback/season1"
    assert (target / "README.md").is_file()
    assert (target / "Chapter00-route-F.md").is_file()
    assert (target / "Chapter00-route.jsonl").is_file()
    assert not (target / "random.tmp").exists()
    manifest = json.loads((corpus / "manifest.json").read_text(encoding="utf8"))
    assert manifest["playback"]["season1_reading"]["markdown_files"] == 2
    assert manifest["playback"]["season1_reading"]["structured_files"] == 1
    assert len(result["files"]) == 3


def test_install_can_write_a_format_one_bundle(tmp_path):
    corpus = _corpus(tmp_path / "bundle")
    bundle = tmp_path / "out" / "story.json.gz"
    install(corpus, _reading(tmp_path / "bundle"), bundle=bundle)
    assert bundle.is_file()
    assert bundle.read_bytes().startswith(b"\x1f\x8b")


def test_install_requires_matching_game_version_and_explicit_replace(tmp_path):
    with pytest.raises(ValueError, match="只支持 3.4.0"):
        install(_corpus(tmp_path, "3.3.0"), _reading(tmp_path))
    corpus = _corpus(tmp_path / "ok")
    reading = _reading(tmp_path / "ok")
    install(corpus, reading)
    with pytest.raises(FileExistsError):
        install(corpus, reading)
    install(corpus, reading, replace=True)


def test_install_checks_late_conflicts_before_copying_any_files(tmp_path):
    corpus = _corpus(tmp_path)
    reading = _reading(tmp_path)
    target = corpus / "lore/playback/season1"
    target.mkdir(parents=True)
    (target / "README.md").write_bytes(b"older")
    with pytest.raises(FileExistsError):
        install(corpus, reading)
    assert sorted(p.name for p in target.iterdir()) == ["README.md"]
    assert (target / "README.md").read_bytes() == b"older"


def test_seasons_are_installed_side_by_side(tmp_path):
    corpus = _corpus(tmp_path)
    reading = _reading(tmp_path)
    install(corpus, reading)
    result = install(corpus, reading, season=2)
    assert result["directory"] == "lore/playback/season2"
    assert (corpus / "lore/playback/season2/README.md").is_file()
    manifest = json.loads((corpus / "manifest.json").read_text(encoding="utf8"))
    assert {"season1_reading", "season2_reading"} <= manifest["playback"].keys()


def test_stories_outside_the_seasons_get_their_own_directory(tmp_path):
    corpus = _corpus(tmp_path)
    result = install(corpus, _reading(tmp_path), season=None)
    assert result["directory"] == "lore/playback/stories"
    manifest = json.loads((corpus / "manifest.json").read_text(encoding="utf8"))
    assert manifest["playback"]["stories_reading"]["files"] and "season1_reading" not in manifest["playback"]
