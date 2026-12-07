import os

import analysis


def test_cache_key_changes_with_mtime(tmp_path):
    f = tmp_path / "a.flac"
    f.write_bytes(b"1234")
    p1 = analysis._cache_path(str(f))
    os.utime(f, (1, 1))
    p2 = analysis._cache_path(str(f))
    assert p1 != p2
