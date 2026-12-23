from soundcloud_cli.helper import clean, fmt_count, fmt_time, get_artwork_url, truncate

def test_truncate():
    assert truncate("short", 10) == "short"
    assert truncate("a very long title", 8) == "a very …"

def test_clean_escapes_brackets():
    # "[FREE]" would otherwise be read as a markup tag and disappear
    assert clean("[FREE] beat", 40) == r"\[FREE] beat"

def test_fmt_time():
    assert fmt_time(0) == "0:00"
    assert fmt_time(None) == "0:00"
    assert fmt_time(65.9) == "1:05"
    assert fmt_time(3725) == "1:02:05"

def test_fmt_count():
    assert fmt_count(999) == "999"
    assert fmt_count(1000) == "1K"
    assert fmt_count(1_250_000) == "1.2M"
    assert fmt_count(20_175_603) == "20.2M"
    assert fmt_count(None) == "0"

def test_artwork_url():
    assert get_artwork_url(None) is None
    assert get_artwork_url("https://i1.sndcdn.com/a-large.jpg") == "https://i1.sndcdn.com/a-t500x500.jpg"
