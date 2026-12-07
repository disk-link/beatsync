import lyrics_io


def test_offset_positive_means_earlier():
    rows = lyrics_io.parse_text("[offset:+500]\n[00:10.00]hello\n")
    assert abs(rows[0]["t"] - 9.5) < 0.01


def test_offset_negative_means_later():
    rows = lyrics_io.parse_text("[offset:-500]\n[00:10.00]hello\n")
    assert abs(rows[0]["t"] - 10.5) < 0.01


def test_tail_without_timestamp_is_spread():
    raw = "[00:00.00]a\n[00:02.00]b\nno timestamp line\n"
    rows = lyrics_io.parse_text(raw)
    assert len(rows) == 3
    assert rows[2]["t"] > rows[1]["t"]


def test_metadata_lines_are_skipped():
    raw = "[00:00.00]作词 : someone\n[00:01.00]Producers：someone\n[00:02.00]real line\n"
    rows = lyrics_io.parse_text(raw)
    assert [r["en"] for r in rows] == ["real line"]
