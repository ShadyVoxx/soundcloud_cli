from soundcloud_cli.api import SoundCloudClient, parse_track

def raw_track(policy="ALLOW", snipped=False, **extra):
    return {
        "id": 1, "title": "t", "duration": 1000, "permalink_url": "u",
        "user": {"username": "someone", "avatar_url": "avatar-large.jpg"},
        "media": {"transcodings": [
            {"url": "hls-aac", "snipped": snipped, "format": {"protocol": "hls", "mime_type": "audio/mp4; codecs=\"mp4a.40.2\""}},
            {"url": "prog", "snipped": snipped, "format": {"protocol": "progressive", "mime_type": "audio/mpeg"}},
            {"url": "hls-mp3", "snipped": snipped, "format": {"protocol": "hls", "mime_type": "audio/mpeg"}},
        ]},
        "policy": policy, **extra,
    }

def test_parse_full_track():
    track = parse_track(raw_track(created_at="2014-05-01T00:00:00Z", genre="Hip-Hop"))
    assert track["preview"] is False
    assert track["year"] == "2014"
    assert track["genre"] == "Hip-Hop"
    # no artwork falls back to the uploader's avatar
    assert track["artwork_url"] == "avatar-large.jpg"

def test_parse_preview_track():
    assert parse_track(raw_track(policy="SNIP", snipped=True))["preview"] is True

class FakeResponse:
    def __init__(self, url):
        self.url = url
    def json(self):
        return {"url": "stream-for-" + self.url}

def test_stream_order_prefers_progressive(monkeypatch):
    client = SoundCloudClient.__new__(SoundCloudClient)
    tried = []
    def fake_get(url, **params):
        tried.append(url)
        if url == "prog":
            raise ValueError("pretend this one is broken")
        return FakeResponse(url)
    monkeypatch.setattr(client, "get", fake_get, raising=False)
    url = client.get_stream_url(parse_track(raw_track()))
    # progressive first, then hls mp3, hls aac last
    assert tried == ["prog", "hls-mp3"]
    assert url == "stream-for-hls-mp3"
