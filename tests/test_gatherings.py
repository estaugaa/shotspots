"""Bird-gathering moments (pipeline/gatherings.py): a count well above the hotspot's normal for the week, graded by whether the birds stayed."""
import datetime as dt
from pipeline import gatherings as G

NOW = dt.datetime(2026, 12, 8, 20, tzinfo=dt.timezone.utc)


def _stub(monkeypatch, tmp_path, recent, hist):
    """recent: rows for /recent/snogoo; hist(loc, date) -> list of eBird rows for that day (or [] for no report)."""
    calls = []
    def get(path, params, key):
        calls.append(path)
        if "/recent/" in path: return recent if path.endswith("/snogoo") else []
        loc, y, m, d = path.split("/")[3], *map(int, path.split("/")[-3:])
        return hist(loc, dt.date(y, m, d))
    monkeypatch.setattr(G, "_get", get); monkeypatch.setattr(G, "_key", lambda: "k"); monkeypatch.setattr(G, "CACHE", tmp_path / "bh")
    return calls


def _obs(loc, n, day="2026-12-07"):
    return {"locId": loc, "locName": f"Refuge {loc}", "lat": 45.8, "lng": -122.75, "howMany": n, "obsDt": day + " 08:10", "locationPrivate": False}


def test_gathering_needs_a_normal_and_three_times_it(monkeypatch, tmp_path):
    def hist(loc, d):
        if loc == "L4": return []                                         # never visited before
        n = {"L1": 300, "L2": 2500}[loc]
        return [{"locId": loc, "speciesCode": "snogoo", "howMany": n}, {"locId": loc, "speciesCode": "mallar3", "howMany": 4}]
    calls = _stub(monkeypatch, tmp_path, [_obs("L1", 5000), _obs("L2", 5000), _obs("L4", 9000), _obs("L5", 900), _obs("L6", 9000, "2026-11-30")], hist)
    tiles, msg = G.moments(NOW)
    ms = [m for v in tiles.values() for m in v]
    assert [m["loc"] for m in ms] == ["L1"], msg                         # L2's normal is 2,500 (5,000 < 3x); L4 has no past visits;
    m = ms[0]                                                             # L5 is under the species minimum; L6 is too old
    assert m["kind"] == "birds" and m["normal"] == 300 and m["visits"] == 15 and "5,000 reported; usually 300 this week" in m["title"]
    assert list(tiles) == ["45_-123"] and m["url"] == "https://ebird.org/hotspot/L1" and m["spot"] is None
    assert "too few past visits" in msg
    n = len(calls); G.moments(NOW)
    assert len(calls) - n == len(G.SPECIES)                              # history is cached: the second run only asks for recent counts


def test_stayed_or_gone(monkeypatch, tmp_path):
    days = {}
    _stub(monkeypatch, tmp_path, [], lambda loc, d: days.get(d, []))
    r = {"loc": "L1", "species": "snogoo", "count": 4000, "t": "2026-12-09T16:10:00+00:00", "lon": -122.75}
    g = G.grader()
    assert g(r) == "no eBird report from there"
    days[dt.date(2026, 12, 10)] = [{"locId": "L1", "speciesCode": "mallar3", "howMany": 3}]        # visited, no geese
    days[dt.date(2026, 12, 11)] = [{"locId": "L1", "speciesCode": "snogoo", "howMany": 2500}]
    g = G.grader(); assert g(r) is True                                  # 2,500 of 4,000 two days later: still there
    days[dt.date(2026, 12, 11)][0]["howMany"] = 900
    g = G.grader(); assert g(r) is False                                 # most had left


def test_morning_after():
    t = G.morning_after(NOW, -122.75)                                     # 20 UTC = ~11:50 local solar: next morning
    local = t + dt.timedelta(hours=-122.75 / 15)
    assert local.hour == 8 and local.date() == dt.date(2026, 12, 9)
