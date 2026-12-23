"""Match first-season comparisons to explicitly rechecked client revisions."""

import hashlib
import json

BASE_REVISION = "21075041"
PATCH_REVISION = "21395382"


def digest(value):
    raw = json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()


# Only these complete comparisons reproduced identically on 21395382 apart
# from their input hashes. A new or edited comparison needs its own check.
_RECHECKED = {
    "3a4baf6f67abb0fc939d0cf707b4b1c1b0648c6fe070abdb52152823ad4e22fb",  # city
    "0e832ce2a4a303459551e53cca47be8f5865df0a91b627708073be99a5487d5b",  # guides
    "13c3e96c18a94b86c4652c823ef7e873f37f4f0a14398904bf1892c92e175ea5",  # meeting
    "3529a0070631b0edcd107b537b06051830a3e243ae3c23dc9be0253b379b40bb",  # rescue
    "180e2ba2cc0516e8e46a48b33e950d338ba4f67777762d54da5a560df03603e9",  # chats
    "a9a36d3f4962c63b067a893df5a4c41f1536e1463babde6a4f3cb42bc74347e1",  # shop
}
_CHANGED = {
    "ConditionConfig": "d64ba485fbc5a227451f68db4c2e5762919176b9f1965b8e8f091e709c89ad91",
    "MainCityObject": "7042aa6813f89d8855589a5388831dbc225853018effe9c9d364c27ed4ed8137",
    "MainCityQuest": "8501c5fd536f3cec8e28a3df78e1d7aec258806523b874d85b6d02f406b41e8b",
    "QuestConfig": "ea41e161d13b15bc71630a399539ae4e4e9cc79a0013f5876b560ffe2aefef46",
    "TextMap/TextMapOverwriteTemplateTb.json": "ea8283de35f15cd62d13711062fe942b7a432d34563dc84ed5092ff5c6b501a0",
}


def for_revision(proof, revision):
    """Keep the original proof intact for historical references and earlier releases."""
    if revision != PATCH_REVISION or digest(proof) not in _RECHECKED:
        return proof

    def updated(values):
        return {k: _CHANGED.get(k, v) for k, v in values.items()}

    if "sources" not in proof:  # UI guides carry a script identity and table hashes.
        return dict(proof, tables=updated(proof["tables"]))
    sources = proof["sources"]
    return dict(proof, sources=dict(sources, revision=revision, files=updated(sources["files"]),
                                    tables=updated(sources["tables"])))


def matches_sources(manifest, proof, *, omitted=()):
    data = manifest.get("playback", {}).get("diagnostics", {}).get("data", {})
    revision = data.get("revision")
    sources = for_revision(proof, revision)["sources"]
    return (
        manifest.get("language") == "CHS" and revision == sources["revision"]
        and all(data.get("tables", {}).get(k, {}).get("sha256") == v for k, v in sources["tables"].items())
        and all(manifest.get("files", {}).get(k, {}).get("sha256") == v
                for k, v in sources["files"].items() if k not in omitted)
    )
