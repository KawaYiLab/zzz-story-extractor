"""A terminal camera action cannot stand in for another kind of jump or a spoken line."""

import pytest

from zzz_story.odin import Entry, Node, OdinError
from zzz_story.sources.dialogue_nodes import _instruction
from zzz_story.sources.rescue_excerpts import (
    ALL_KEYS,
    NEW_KEYS,
    asset_path,
    excerpt_key,
)


def _camera(target=1, duration=0.0):
    return Node("MainCityChatModifyCameraNode", 1, [
        Entry("nodeType", 41),
        Entry("CameraParam", Node("MainCityChatCameraParamPassThrough", 2, [Entry("Target", target)])),
        Entry("BlendParam", Node("CameraTrackBlending", 3, [Entry("duration", duration), Entry("curve", "")])),
    ])


def test_only_terminal_zero_duration_pass_through_in_a_reviewed_script():
    assert _instruction(_camera(), (2, 0), True, menus=True) == {"say": []}
    extra = _camera()
    extra.entries.append(Entry("dialogueKey", "missing"))
    for node, last, enabled in ((_camera(), False, True), (_camera(), True, False), (_camera(2), True, True),
                                (_camera(True), True, True), (_camera(duration=1.0), True, True), (extra, True, True)):
        with pytest.raises(OdinError, match="unsupported"):
            _instruction(node, (2, 0), last, menus=enabled)


def test_shared_line_requires_both_reviewed_owners_and_no_gender_split():
    assert (len(NEW_KEYS), len(ALL_KEYS)) == (29, 41)
    a, b = "perform:3019014", "perform:3019035"
    paths = [asset_path(a), asset_path(b)]
    link = dict(sides=["F", "M"], assets=paths, occurrences=[dict(asset=p) for p in paths])
    for token in (a, b):
        record = dict(id=token, rescue_excerpt=True, registry_only=True, kind="Chat", type_id=3,
                      binding="perform_asset", title_key="", assets=dict.fromkeys(("M", "F"), asset_path(token)))
        assert excerpt_key(record, "TGS_Chat14_03", link)
        assert not excerpt_key(record, "TGS_Chat14_03", dict(link, sides=["F"]))
        assert not excerpt_key(record, "TGS_Chat14_03", dict(link, occurrences=link["occurrences"][:1]))
        assert not excerpt_key(record, "TGS_Chat14_02", link)
        assert not excerpt_key(dict(record, registry_only=False), "TGS_Chat14_03", link)
