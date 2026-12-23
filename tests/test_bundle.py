import gzip
import hashlib
import json

import pytest

from zzz_story import bundle, manifest
from zzz_story.reader import CorpusReader


def test_gzip_members_preserve_text_across_chunks_and_check_backend_limits(tmp_path, monkeypatch):
    # Put JSON escapes and a multibyte character on a streaming boundary.
    story = "字" * (128 * 1024 - 1) + '"\\\t\n'
    (tmp_path / "manifest.json").write_text("{}", encoding="utf-8")
    (tmp_path / "story.jsonl").write_text(story, encoding="utf-8")
    output = tmp_path / "corpus.gz"
    bundle.write_bundle(tmp_path, output)
    raw = gzip.decompress(output.read_bytes())
    assert json.loads(raw)["story"] == story
    with monkeypatch.context() as patch:
        patch.setattr(bundle, "MAX_BUNDLE_BYTES", len(raw) - 1)
        with pytest.raises(ValueError, match="2 GiB"):
            bundle.write_bundle(tmp_path, output)
    monkeypatch.setattr(bundle, "MAX_UPLOAD_BYTES", output.stat().st_size - 1)
    with pytest.raises(ValueError, match="256 MiB"):
        bundle.write_bundle(tmp_path, output)


def test_bundle_includes_legacy_agent_subset_only_without_full_audit(tmp_path):
    (tmp_path / "manifest.json").write_text("{}", encoding="utf-8")
    (tmp_path / "story.jsonl").write_text("{}\n", encoding="utf-8")
    agents = tmp_path / "lore" / "agents"
    agents.mkdir(parents=True)
    subset = '{"source_key":"unassigned"}\n'
    full = subset + '{"source_key":"assigned"}\n'
    (agents / "unassigned-dialogue.jsonl").write_text(subset, encoding="utf-8")
    output = tmp_path / "corpus.gz"
    bundle.write_bundle(tmp_path, output)
    assert json.loads(gzip.decompress(output.read_bytes()))["lore"] == {"agents/unassigned-dialogue.jsonl": subset}

    (agents / "dialogue-audit.jsonl").write_text(full, encoding="utf-8")
    bundle.write_bundle(tmp_path, output)
    assert json.loads(gzip.decompress(output.read_bytes()))["lore"] == {"agents/dialogue-audit.jsonl": full}


@pytest.mark.parametrize("archived", [False, True])
def test_oversized_playback_manifest_round_trips_through_a_checked_stream(tmp_path, archived):
    data = dict(city={"text": "字" * 360000, "multi": "换行\n\u2028"}, timeline=[1, False, None])
    original = dict(version=1, playback=dict(status="partial", diagnostics=data))
    (tmp_path / "story.jsonl").write_bytes(b"{}\n")
    if archived:
        (tmp_path / "manifest.json").write_text(json.dumps(original, ensure_ascii=False), encoding="utf8")
    else:
        manifest.save_manifest(tmp_path, original)
    assert CorpusReader(tmp_path).manifest == original
    assert (tmp_path / "lore" / manifest.DIAGNOSTICS).exists() is not archived
    output = tmp_path / "out.gz"
    bundle.write_bundle(tmp_path, output)
    raw = json.loads(gzip.decompress(output.read_bytes()))
    summary = raw["manifest"]["playback"]
    assert len(json.dumps(raw["manifest"], ensure_ascii=False).encode()) < manifest.MAX_METADATA_BYTES
    assert summary["status"] == "partial" and "diagnostics" not in summary
    assert summary["diagnostics_file"]["count"] == 2
    member = raw["lore"][manifest.DIAGNOSTICS]
    assert hashlib.sha256(member.encode()).hexdigest() == summary["diagnostics_file"]["sha256"]
    assert len(member.split("\n")) == 3 and "\r" not in member
    assert CorpusReader(output).manifest == original
    raw["lore"][manifest.DIAGNOSTICS] = member.replace("换行", "不同")
    output.write_bytes(gzip.compress(json.dumps(raw).encode()))
    with pytest.raises(ValueError, match="摘要"):
        CorpusReader(output)


def test_diagnostics_reference_cannot_redirect_overwrite_or_duplicate_metadata():
    raw = '{"name":"city","value":1}\n' * 2
    ref = dict(path=manifest.DIAGNOSTICS, sha256=hashlib.sha256(raw.encode()).hexdigest(), count=2)
    metadata = dict(playback=dict(diagnostics_file=ref))
    with pytest.raises(ValueError, match="重复"):
        manifest.restore_metadata(metadata, lambda _: raw)
    with pytest.raises(ValueError, match="缺失"):
        manifest.restore_metadata(metadata, lambda _: None)
    metadata["playback"]["diagnostics"] = {}
    with pytest.raises(ValueError, match="格式"):
        manifest.restore_metadata(metadata, lambda _: pytest.fail("must not read"))
    del metadata["playback"]["diagnostics"]
    ref["path"] = "../other.jsonl"
    with pytest.raises(ValueError, match="格式"):
        manifest.restore_metadata(metadata, lambda _: pytest.fail("must not read"))


def test_non_playback_data_cannot_be_silently_dropped_for_oversized_metadata(monkeypatch):
    monkeypatch.setattr(manifest, "MAX_METADATA_BYTES", 250)
    with pytest.raises(ValueError, match="1 MiB"):
        manifest.package_metadata({"other": "一" * 90})
    with pytest.raises(ValueError, match="拆分"):
        manifest.package_metadata({"other": "一" * 90, "playback": {"diagnostics": {"a": 0}}})
