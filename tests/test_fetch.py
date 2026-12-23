from zzz_story.fetch import SOURCE_VERSION_CACHE, fetch_source_version


def test_source_version_uses_the_cached_value_only_as_an_unverified_hint(tmp_path):
    (tmp_path / SOURCE_VERSION_CACHE).write_text("9.9.9\n", encoding="utf-8")
    assert fetch_source_version(tmp_path) == "unknown"


def test_source_version_is_unknown_offline_without_provenance(tmp_path, monkeypatch):
    def offline(*args, **kwargs):
        raise RuntimeError("offline")
    monkeypatch.setattr("zzz_story.fetch.requests.get", offline)
    assert fetch_source_version(tmp_path, refresh=True) == "unknown"
    assert not (tmp_path / SOURCE_VERSION_CACHE).exists()


def test_one_click_reuses_matching_snapshot_and_recovers_damaged_cache(tmp_path, monkeypatch):
    from zzz_story import fetch

    monkeypatch.setattr(fetch, "CACHE_ROOT", tmp_path)
    monkeypatch.setattr(fetch, "REQUIRED_FILES", ["table.json"])
    monkeypatch.setattr(fetch, "OPTIONAL_FILES", [])
    requests = []

    def snapshot(build):
        requests.append(True)
        return "a" * 40, "3.3.0", "CNPRODWin3.3.0"

    def download(rel, destination, **kwargs):
        destination.write_text("{}", encoding="utf-8")

    monkeypatch.setattr(fetch, "_upstream_snapshot", snapshot)
    monkeypatch.setattr(fetch, "download_file", download)
    table = fetch.ensure_data(game_version="CNPRODWin3.3.0")["table.json"]
    fetch.ensure_data(game_version="CNPRODWin3.3.0")
    assert len(requests) == 1
    table.write_text("broken", encoding="utf-8")
    fetch.ensure_data(game_version="CNPRODWin3.3.0")
    assert len(requests) == 2 and table.read_text(encoding="utf-8") == "{}"
    fetch.ensure_data(game_version="CNPRODWin3.4.0")
    assert len(requests) == 3


def _fake_cache(tmp_path, monkeypatch, optional):
    from zzz_story import fetch

    monkeypatch.setattr(fetch, "CACHE_ROOT", tmp_path)
    monkeypatch.setattr(fetch, "REQUIRED_FILES", ["table.json"])
    monkeypatch.setattr(fetch, "OPTIONAL_FILES", optional)
    monkeypatch.setattr(fetch.time, "sleep", lambda _s: None)
    return fetch


def test_matching_game_patch_is_pinned_even_with_a_newer_commit_or_same_version(tmp_path, monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace

    fetch = _fake_cache(tmp_path, monkeypatch, [])
    version = "CNPRODWin3.4.0"
    root = tmp_path / "ZenlessZoneZero_Data" / "Persistent"
    root.mkdir(parents=True)
    (root / "res_version_persist").touch()
    for i, kind in enumerate(("res", "silence", "data"), 1):
        (root / f"{kind}_revision").write_text(str(i))
    build = fetch.game_build(tmp_path, version)
    assert build == version + "_R1_S2_D3"
    newer = version + "_R1_S2_D4"
    rows = [{"commit": {"message": name}, "sha": key * 40}
            for key, name in (("a", "Add .gitattributes"), ("b", newer), ("c", build))]
    response = SimpleNamespace(raise_for_status=lambda: None, json=lambda: rows)
    monkeypatch.setattr(fetch.requests, "get", lambda *a, **kw: nullcontext(response))
    assert fetch._upstream_snapshot() == ("b" * 40, "3.4.0", newer)
    assert fetch._upstream_snapshot(build) == ("c" * 40, "3.4.0", build)
    monkeypatch.setattr(fetch, "download_file",
                        lambda rel, path, **kw: path.write_text(kw["bases"][0].split("/")[-1]))
    path = fetch.ensure_data(game_version=version, build=version + "_R1_S2_D5")["table.json"]
    assert fetch.read_json(path.parent / fetch.SOURCE_PROVENANCE)["build"] == newer
    fetch.ensure_data(game_version=version, build=build)
    assert path.read_text() == "c" * 40
    fetch.ensure_data(game_version=version, build=version + "_R1_S2_D5")
    assert path.read_text() == "c" * 40
    fetch.ensure_data(game_version=version, build=newer)
    assert path.read_text() == "b" * 40
    before = (path.parent / fetch.SOURCE_PROVENANCE).read_bytes()
    assert fetch.read_json(path.parent / fetch.SOURCE_PROVENANCE)["build"] == newer
    requests = []

    def offline(*a, **kw):
        requests.append(True)
        raise fetch.requests.ConnectionError("offline")

    monkeypatch.setattr(fetch.requests, "get", offline)
    fetch.ensure_data(game_version=version, build=newer)
    fetch.ensure_data(data_dir=path.parent, game_version=version, build=build)
    assert not requests
    assert fetch.ensure_data(game_version=version, build=build)["table.json"] == path
    assert requests == [True] and (path.parent / fetch.SOURCE_PROVENANCE).read_bytes() == before
    (root / "silence_revision").unlink()
    assert not fetch.game_build(tmp_path, version)


def _http(statuses):
    """requests.get stand-in: one status per URL substring, 200 serves a body."""
    class Response:
        def __init__(self, status):
            self.status_code = status
            self.headers = {}

        def iter_content(self, chunk_size):
            yield b"{" + b" " * 200 + b"}"

        def close(self):
            pass

    def get(url, **kwargs):
        for key, status in statuses.items():
            if key in url:
                if isinstance(status, Exception):
                    raise status
                return Response(status)
        return Response(200)
    return get


def test_optional_table_degrades_only_when_every_mirror_says_404(tmp_path, monkeypatch):
    import pytest

    fetch = _fake_cache(tmp_path, monkeypatch, ["gone.json", "flaky.json"])
    monkeypatch.setattr(fetch, "_upstream_snapshot", lambda _: ("a" * 40, "3.4.0", "CNPRODWin3.4.0"))
    monkeypatch.setattr(fetch.requests, "get", _http({"gone.json": 404, "flaky.json": RuntimeError("timeout")}))
    with pytest.raises(RuntimeError, match="flaky.json"):
        fetch.ensure_data(game_version="CNPRODWin3.4.0")
    assert not (tmp_path / fetch.DEFAULT_VERSION / fetch.SOURCE_PROVENANCE).exists()

    # One mirror 404, the other 503: not proof of absence, still fails.
    monkeypatch.setattr(fetch.requests, "get", _http({"git.mero.moe/dimbreath/ZenlessData/raw/commit/" + "a" * 40 + "/flaky": 404,
                                                     "flaky.json": 503, "gone.json": 404}))
    with pytest.raises(RuntimeError, match="HTTP 503"):
        fetch.ensure_data(game_version="CNPRODWin3.4.0")

    monkeypatch.setattr(fetch.requests, "get", _http({"gone.json": 404}))
    paths = fetch.ensure_data(game_version="CNPRODWin3.4.0")
    assert "flaky.json" in paths and "gone.json" not in paths
    provenance = fetch.read_json(tmp_path / fetch.DEFAULT_VERSION / fetch.SOURCE_PROVENANCE)
    assert provenance["absent_optional"] == ["gone.json"]


def test_existing_cache_fills_missing_optional_tables_at_recorded_commit(tmp_path, monkeypatch):
    fetch = _fake_cache(tmp_path, monkeypatch, [])
    snapshots = []

    def snapshot(build):
        snapshots.append(True)
        return "b" * 40, "3.4.0", "CNPRODWin3.4.0"

    def download(rel, destination, **kwargs):
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text("{}", encoding="utf-8")

    monkeypatch.setattr(fetch, "_upstream_snapshot", snapshot)
    monkeypatch.setattr(fetch, "download_file", download)
    fetch.ensure_data(game_version="CNPRODWin3.4.0")

    # A newer extractor adds optional tables; the cache predates them.
    monkeypatch.setattr(fetch, "OPTIONAL_FILES", ["new.json", "missing.json", "flaky.json"])
    calls = []

    def fill(rel, destination, **kwargs):
        calls.append(rel)
        assert all("b" * 40 in base for base in kwargs["bases"])
        if rel == "missing.json":
            raise fetch.UpstreamFileMissing(rel)
        if rel == "flaky.json":
            raise RuntimeError("timeout")
        download(rel, destination)

    monkeypatch.setattr(fetch, "download_file", fill)
    paths = fetch.ensure_data(game_version="CNPRODWin3.4.0")
    assert "new.json" in paths and "missing.json" not in paths and "flaky.json" not in paths
    assert len(snapshots) == 1, "filling must not move the cache to a newer upstream commit"

    # The absent table is remembered; the network failure is retried.
    calls.clear()
    fetch.ensure_data(game_version="CNPRODWin3.4.0")
    assert calls == ["flaky.json"]
    assert fetch.fetch_source_version(tmp_path / fetch.DEFAULT_VERSION, required_files=["table.json"]) == "3.4.0"


def _mirrors(monkeypatch, answers):
    from zzz_story import fetch

    asked = []

    def get(url):
        asked.append(url.split("/")[2])
        answer = answers[asked[-1]].pop(0)
        if isinstance(answer, Exception):
            raise answer
        return type("R", (), dict(headers={}, iter_content=lambda self, chunk_size: [answer], close=lambda self: None))()

    monkeypatch.setattr(fetch, "_http_get", get)
    monkeypatch.setattr(fetch.time, "sleep", lambda _s: None)
    return fetch, asked, ("https://one", "https://two")


def test_a_dropped_connection_is_tried_again(tmp_path, monkeypatch):
    fetch, asked, bases = _mirrors(monkeypatch, {"one": [OSError("dropped"), OSError("dropped"), b"x" * 200]})
    fetch.download_file("a.json", tmp_path / "a.json", bases=bases)
    assert (tmp_path / "a.json").read_bytes() == b"x" * 200 and asked == ["one"] * 3


def test_a_missing_file_is_asked_for_once(tmp_path, monkeypatch):
    import pytest

    from zzz_story.fetch import UpstreamFileMissing, _NotFound

    fetch, asked, bases = _mirrors(monkeypatch, {"one": [_NotFound("404")], "two": [_NotFound("404")]})
    with pytest.raises(UpstreamFileMissing):
        fetch.download_file("a.json", tmp_path / "a.json", bases=bases)
    assert asked == ["one", "two"]
    fetch, asked, bases = _mirrors(monkeypatch, {"one": [OSError("dropped")] * 3, "two": [_NotFound("404")]})
    with pytest.raises(RuntimeError, match="dropped") as error:
        fetch.download_file("a.json", tmp_path / "a.json", bases=bases)
    assert not isinstance(error.value, UpstreamFileMissing) and asked == ["one"] * 3 + ["two"]
