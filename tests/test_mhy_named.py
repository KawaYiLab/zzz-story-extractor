import pytest
from lz4 import block

from zzz_story import mhy1


def test_named_and_legacy_mhy_apis_preserve_file_bytes(monkeypatch):
    named = [("CAB-exact", b"serialized"), ("CAB-another", b"more data")]
    monkeypatch.setattr(mhy1, "unpack_mhy_named_file", lambda raw, offset: (named, len(raw)))
    raw = b"mhy1" + bytes(12)
    assert mhy1.unpack_mhy_file(raw, 0) == ([b"serialized", b"more data"], len(raw))
    assert mhy1.extract_mhy_named_files(raw) == named
    assert mhy1.extract_mhy_files(raw) == [b"serialized", b"more data"]


def _directory(count, size, chunks):
    def integer(n):
        a, b, c, d = n.to_bytes(4, "little")
        return bytes((c, 0, a, 0, b, d))

    def unsigned(n):
        a, b, c, d = n.to_bytes(4, "little")
        return bytes((0, a, d, c, 0, 0, b))

    node = b"CAB-story".ljust(0x106, b"\0") + integer(0) + unsigned(size)
    table = integer(1) + node + integer(count)
    table += b"".join(integer(len(raw)) + unsigned(n) for raw, n in chunks)
    header = bytes(48) + unsigned(len(table)) + block.compress(table, store_size=False)
    return b"mhy1" + len(header).to_bytes(4, "little") + header + b"".join(raw for raw, _ in chunks)


def test_legacy_lz4_directory_selects_codec_for_every_chunk(monkeypatch):
    monkeypatch.setattr(mhy1, "descramble", lambda *_: None)
    parts = [b"one" * 45, b"two" * 22]
    chunks = [(bytes(28) + block.compress(p, store_size=False), len(p)) for p in parts]
    size = sum(map(len, parts))
    raw = _directory(2, size, chunks)
    assert mhy1.unpack_mhy_named_file(raw + raw, len(raw)) == ([("CAB-story", b"".join(parts))], 2 * len(raw))
    with pytest.raises(mhy1.MhyError, match="outside content"):
        mhy1.unpack_mhy_named_file(_directory(2, size + 1, chunks), 0)
    with pytest.raises(mhy1.MhyError, match="size mismatch"):
        mhy1.unpack_mhy_named_file(_directory(1, 1, [(chunks[0][0], len(parts[0]) + 1)]), 0)
    bad = _directory(1, 1, [(bytes(29), 1)])
    assert mhy1.extract_mhy_named_files(bad + raw) == [("CAB-story", b"".join(parts))]
