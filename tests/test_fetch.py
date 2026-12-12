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

    def snapshot():
        requests.append(True)
        return "a" * 40, "3.3.0"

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
    monkeypatch.setattr(fetch, "_upstream_snapshot", lambda: ("a" * 40, "3.4.0"))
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

    def snapshot():
        snapshots.append(True)
        return "b" * 40, "3.4.0"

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
