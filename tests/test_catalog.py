import json
import os
import struct
from types import SimpleNamespace

import pytest
import xxhash

from zzz_story.catalog import (
    Catalog,
    find_catalog_block,
    find_resource_block,
    map_story_assets,
    story_asset_paths,
)
from zzz_story.perform import (
    avatar_links_from_cab,
    dialogue_links_from_cab,
    option_keys_from_cab,
    scan_cab,
)
from zzz_story.speakers import (
    alias_from_source,
    canonical_text_id,
    normalize_name,
    resolve_alias,
)


def test_alias_from_source():
    assert alias_from_source("GalGame_Chapter00_Susie_002_002") == "Susie"
    assert alias_from_source("Galgame_Chapter0_Wise_72") == "Wise"
    assert alias_from_source("VO_Galgame/Ver1_0/VO_Anbi/GalGame_Chapter00_001") == "Anbi"
    assert alias_from_source("GalGame_ChapterMana_08_02") is None


def test_resolve_alias():
    aliases = {
        "hugovlad": "雨果",
        "wise": "哲",
        "sunbringer": "挽昼",
        "lindvein": "林德薇恩",
    }
    assert resolve_alias("Hugo", aliases) == "雨果"
    assert resolve_alias("StudentWise", aliases) == "哲"
    assert resolve_alias("LindveinSkin01", aliases) == "林德薇恩"
    assert resolve_alias("Unknown", aliases) is None


def test_normalize_and_canonical():
    assert normalize_name("Ye Shunguang") == "yeshunguang"
    assert canonical_text_id("Main_GalGame_Chapter110_11100060_001") == (
        "galgame_chapter110_11100060_001"
    )


def test_story_asset_paths():
    payload = {
        "a": "Data/ScriptConfig/Perform/Data/GalGame/Chapter00/x.asset",
        "b": ["Data/ScriptConfig/Perform/Data/Chat/Chapter01/y.asset"],
        "c": "Data/ScriptConfig/Perform/Data/Activity/z.asset",
    }
    found = story_asset_paths(payload)
    assert len(found) == 2
    assert any("GalGame" in path for path in found)
    assert any("Chat" in path for path in found)


def test_catalog_mapping():
    path = "Data/ScriptConfig/Perform/Data/GalGame/Chapter00/test.asset"
    asset_hash = xxhash.xxh64(("assets/napresources/" + path).lower().encode()).intdigest()
    asset_count = 1
    block_count = 1
    bundle_count = 1
    assets_start = 52
    blocks_start = assets_start + asset_count * 12
    bundles_start = blocks_start + block_count * 9
    bundles_end = bundles_start + bundle_count * 28
    raw = bytearray(bundles_end)
    struct.pack_into("<I", raw, 8, asset_count)
    struct.pack_into("<I", raw, 12, block_count)
    struct.pack_into("<I", raw, 16, bundle_count)
    struct.pack_into("<I", raw, 20, assets_start)
    struct.pack_into("<Q", raw, 28, blocks_start)
    struct.pack_into("<Q", raw, 36, bundles_start)
    struct.pack_into("<Q", raw, 44, bundles_end)
    struct.pack_into("<I", raw, assets_start, 0)
    struct.pack_into("<Q", raw, assets_start + 4, asset_hash)
    struct.pack_into("<I", raw, blocks_start + 1, 12345)
    struct.pack_into("<I", raw, bundles_start, 0)

    catalog = Catalog(bytes(raw))
    by_block, matched = map_story_assets(catalog, {path})
    assert matched == 1
    assert 12345 in by_block
    assert path in by_block[12345]


def _unity_index_fixture(stride=44):
    path = "Data/ScriptConfig/Perform/Data/GalGame/Chapter250/test.asset"
    asset_hash = xxhash.xxh64(("assets/napresources/" + path).lower().encode()).intdigest()
    raw = bytearray(b"\x03\x00\x00\x00Res\x00")
    raw.extend(struct.pack("<I", 1))
    raw.extend(struct.pack("<IQ", 1, asset_hash))
    raw.extend(struct.pack("<I", 2))
    # The selected bundle is second, and points to the second block. Nonzero
    # metadata catches reuse of the old stride and block-id offset.
    if stride == 44:
        raw.extend(struct.pack("<IQQ6I", 0, 11, 22, 33, 3, 3, 2, 2, 44))
        raw.extend(struct.pack("<IQQ6I", 1, 55, 66, 77, 3, 3, 2, 2, 88))
    else:
        raw.extend(struct.pack("<IQQ4I", 0, 11, 22, 33, 0, 2, 44))
        raw.extend(struct.pack("<IQQ4I", 1, 55, 66, 77, 2, 2, 88))
    raw.extend(struct.pack("<I", 2))
    raw.extend(struct.pack("<IIB", 12345, 0, 3))
    raw.extend(struct.pack("<IIB", 67890, 0, 3))
    return bytes(raw), path, asset_hash


@pytest.mark.parametrize("stride", [44, 36])
def test_unity_index_maps_assets_and_blocks(stride):
    raw, path, asset_hash = _unity_index_fixture(stride)
    catalog = Catalog.from_unity_index(raw + bytes(24))  # trailing dependency data
    assert catalog.bundle_stride == stride
    assert (catalog.asset_count, catalog.bundle_count, catalog.block_count) == (1, 2, 2)
    assert map_story_assets(catalog, {path}) == ({67890: {path}}, 1)
    assert catalog.block_for_asset_hash({asset_hash}) == ({67890}, 1)
    with pytest.raises(ValueError):
        Catalog.from_unity_index(raw[:-1])


@pytest.mark.parametrize("length", [0, 11, 20, 28, 90, 120, 137])
def test_unity_index_rejects_truncated_tables(length):
    raw, _, _ = _unity_index_fixture()
    with pytest.raises(ValueError):
        Catalog.from_unity_index(raw[:length])


def test_catalog_reads_index_object_from_mhy_container(tmp_path, monkeypatch):
    raw, path, _ = _unity_index_fixture()
    container = tmp_path / "index.blk"
    container.write_bytes(b"mhy1")
    monkeypatch.setattr("zzz_story.catalog.extract_mhy_files", lambda data: [b"cab"])
    obj = SimpleNamespace(class_id=6776977, get_raw_data=lambda: raw)
    monkeypatch.setattr("UnityPy.load", lambda data: SimpleNamespace(objects=[obj]))
    assert map_story_assets(Catalog.from_path(container), {path}) == ({67890: {path}}, 1)


def test_catalog_and_resources_prefer_persistent_updates(tmp_path):
    root = tmp_path / "ZenlessZoneZero_Data"
    base = root / "StreamingAssets/Blocks"
    patch = root / "Persistent/Blocks"
    for directory in (base, patch):
        directory.mkdir(parents=True)
        (directory / "1.blk").write_bytes(b"mhy1")
        (directory / "2.blk").write_bytes(b"mhy1")
    (base / "3.blk").write_bytes(b"base only")
    for path in (root / "StreamingAssets/res_version", root / "Persistent/res_version_persist"):
        path.write_text(json.dumps({"files": [
            {"remoteName": "Blocks/2.blk", "tags": [1]},
            {"remoteName": "Blocks/1.blk"},
        ]}), encoding="utf-8")
    os.utime(root / "StreamingAssets/res_version", (100, 100))
    os.utime(root / "Persistent/res_version_persist", (200, 200))
    assert find_catalog_block(tmp_path) == patch / "1.blk"
    assert find_resource_block(tmp_path, 2) == patch / "2.blk"
    assert find_resource_block(tmp_path, 3) == base / "3.blk"
    assert find_resource_block(tmp_path, 4) is None
    (patch / "4.blk").write_bytes(b"old patch only")

    # A base update can leave both the old index and old blocks on disk.
    os.utime(root / "StreamingAssets/res_version", (300, 300))
    assert find_catalog_block(tmp_path) == base / "1.blk"
    assert find_resource_block(tmp_path, 2) == base / "2.blk"
    assert find_resource_block(tmp_path, 4) is None


def test_catalog_supports_legacy_gzip_without_manifest(tmp_path):
    base = tmp_path / "ZenlessZoneZero_Data/StreamingAssets/Blocks"
    base.mkdir(parents=True)
    (base / "1.blk").write_bytes(b"\x1f\x8bsmall")
    catalog = base / "2.blk"
    catalog.write_bytes(b"\x1f\x8blargest")
    assert find_catalog_block(tmp_path) == catalog


def test_scan_cab_matches_individual_scanners():
    # CAB strings are UTF-16LE values separated by non-UTF16 bytes.  Keeping
    # the fixture small makes it easy to compare the shared one-pass scanner
    # with the three public compatibility helpers.
    values = [
        "avatarName",
        "Avatar_Test",
        "dialogueKey",
        "Main_GalGame_Chapter00_10000001_001",
        "externalVoiceKey",
        "GalGame_Chapter00_Susie_001",
        "textKey",
        "Main_GalGame_Chapter00_10000001_Option1_01",
        "avatarName",
        "nodeMark",
        "dialogueKey",
        "Main_GalGame_Chapter00_10000001_002",
    ]
    cab = b"\xff".join(value.encode("utf-16le") for value in values)

    links, avatars, options = scan_cab(cab)
    assert links == list(dialogue_links_from_cab(cab))
    assert avatars == list(avatar_links_from_cab(cab))
    assert options == list(option_keys_from_cab(cab))
