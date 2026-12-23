"""Load hash-matched client tables and localized text of an archived extraction."""

import hashlib
import json

from zzz_story.fetch import sha256_file
from zzz_story.perform_graph import asset_hash, has_story_sections, perform_objects
from zzz_story.playback.city_route import require
from zzz_story.sources.gameplay import Asset, DataAssets
from zzz_story.sources.reviewed import for_revision
from zzz_story.textmap import load_text_map

TEXT = ("TextMap/TextMapTemplateTb.json", "TextMap/TextMapOverwriteTemplateTb.json")


def reviewed_projection(path, actual):
    return for_revision(json.loads(path.read_bytes()), actual["sources"]["revision"])


def checked_inputs(manifest, tables, cache, names, extra=()):
    require(manifest["language"] == "CHS", "需要简体中文原文")
    source = manifest["playback"]["diagnostics"]["data"]
    data = DataAssets(source["revision"], source["manifest_sha256"])
    files = {k: cache / k for k in (*TEXT, *extra)}
    for k, path in files.items():
        require(sha256_file(path) == manifest["files"][k]["sha256"], f"输入表版本不符 {k}")
    for name in names:
        ref = source["tables"][name]
        found = next((p for p in tables.rglob(name + ".bin") if sha256_file(p) == ref["sha256"]), None)
        require(found, f"缺少同版本的 {name}.bin")
        data.tables[name] = Asset(found.read_bytes(), ref["block"], ref["cab"])
    bindings = dict(revision=source["revision"], files={k: manifest["files"][k]["sha256"] for k in files},
                    tables={n: source["tables"][n]["sha256"] for n in names})
    return bindings, data, load_text_map(files, "CHS"), files


def checked_scripts(resources, paths):
    """Read each registered script exactly once from a hash-verified local block."""
    yield from checked_script_blocks(resources, paths, resources.locate(paths))


def checked_script_blocks(resources, paths, blocks):
    """Allow an explicit block inventory for archived clients without a readable catalog."""
    seen, errors = set(), {}
    for block, members in sorted(blocks.items()):
        hashes = {asset_hash(p): p for p in members}
        require(len(hashes) == len(members), "脚本路径哈希冲突")
        for cab, content in resources.cabs(block):
            if not has_story_sections(content):
                continue
            for path, obj, raw in perform_objects(content, hashes, errors=errors):
                require(path not in seen, "演出脚本重复")
                seen.add(path)
                yield path, raw, dict(block=block, cab=cab, object=obj,
                                      block_xxh64=resources.entries[f"Blocks/{block}.blk"]["md5"],
                                      sha256=hashlib.sha256(raw).hexdigest())
    require(not errors and seen == paths, "演出脚本不完整")
