from copy import deepcopy

import pytest

from zzz_story.filecfg import AvatarFields
from zzz_story.playback.movie_cast import cast_table, movie_speakers, voice_actor
from zzz_story.playback.voice import reading
from zzz_story.textmap import TextMap


def clip(alias):
    return {
        "source_key": "k",
        "kind": "WwiseAudioClip",
        "channel": "CN",
        "voice": f"Play_vo_C00_EP00_1_{alias}_03",
    }


def test_actor_comes_from_same_chinese_clip_and_unique_name():
    avatars = [{AvatarFields.CODE: "first", AvatarFields.ALIAS: "Other", AvatarFields.NAME_KEY: "avatar"}]
    text = TextMap({"GalNPCFirst": "两个人", "GalNPCSecond": "乙", "avatar": "甲"}, "CHS")
    cast = cast_table(avatars, text, {"clip": {"cues": [clip("First"), clip("Second"), clip("Other")]}})
    assert set(cast) == {"other", "second"}
    assert cast["other"] == {"source": "AvatarBase", "key": "avatar", "name": "甲"}
    assert voice_actor({**clip("First"), "channel": "EN"}) is None
    assert voice_actor({**clip("First"), "kind": "SubtitleClip"}) is None
    assert voice_actor({**clip("First"), "voice": "undocumented_First_03"}) is None


def test_player_specific_movie_speakers_are_not_written_to_shared_source_rows():
    item = {
        "assets": {"F": "CreateRole/login.usm", "M": "CreateRole/login.usm"},
        "movie": {
            "configs": {"login": {"paths": {"F": "f", "M": "m"}}},
            "tracks": {"f": {"cues": [clip("Belle")]}, "m": {"cues": [clip("Wise")]}},
        },
        "lines": ["line"],
    }
    cast = cast_table([], TextMap({"GalNPCWise": "哲", "GalNPCBelle": "铃"}, "CHS"), item["movie"]["tracks"])
    rows = {"line": {"line_id": "line", "source_key": "k", "family": "CS", "text": "准备好了"}}
    original = deepcopy(rows)
    item["movie_speakers"] = movie_speakers(item, cast)
    assert reading(item, rows, "F")[0]["speaker"] == "铃"
    assert reading(item, rows, "M")[0]["speaker"] == "哲"
    assert "speaker" not in reading(item, rows, None)[0] and original == rows
    rows["line"]["speaker"] = "原署名"
    assert reading(item, rows, "F")[0]["speaker"] == "原署名"
    item["movie"]["tracks"]["m"]["cues"].append(clip("Belle"))
    assert "M" not in movie_speakers(item, cast)
    cast["belle"]["key"] = "GalNPCSomeoneElse"
    with pytest.raises(ValueError, match="别名"):
        movie_speakers(item, cast)
