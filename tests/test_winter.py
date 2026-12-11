"""Winter moments (pipeline/winter.py): above-the-fog sunrises (live fog regions, a vantage 300 m above the airport, graded
by the airport's fog report) and fresh snow then clearing (3 cm / 48 h at the summit, stopped, clear light; graded by SNODAS)."""
import datetime as dt, gzip, json
from pipeline import winter, moments

NOW = dt.datetime(2026, 12, 11, 20, tzinfo=dt.timezone.utc)


def test_sun_events():
    ev = winter.sun_events(45.5, -122.5, NOW.replace(hour=0), 24)
    kinds = [k for _, k in ev]
    assert kinds == ["s", "r"] or kinds == ["r", "s"]
    rise = next(t for t, k in ev if k == "r")
    assert 15 <= rise.hour <= 16                                            # ~07:50 PST


def test_fog_moments(monkeypatch):
    fj = {"regions": {"Ohio Valley": {"status": "live", "thr": 0.2}, "Northwest": {"status": "shadow", "thr": 0.2}},
          "stations": {"LUK": [39.10, -84.42, 0.35, "2026-12-12T12:40:00Z", "Ohio Valley"],
                       "LOW": [39.10, -84.42, 0.10, "2026-12-12T12:40:00Z", "Ohio Valley"],     # under the threshold
                       "PDX": [45.59, -122.60, 0.60, "2026-12-12T15:50:00Z", "Northwest"]}}    # region not live
    monkeypatch.setattr(winter, "read_json", lambda p, d=None: fj if str(p).endswith("fognat.json") else d)
    monkeypatch.setattr(winter, "station_elev", lambda sts: {s: 150 for s in sts})
    monkeypatch.setattr(winter, "_fog_spots", lambda tiles: {"39_-85": [("hill", "High Hill", 39.15, -84.50, 480), ("knob", "Low Knob", 39.12, -84.45, 400), ("far", "Far Peak", 39.9, -84.4, 900)]})
    out, msg = winter.fog_moments({"knob": [9, 1]}, NOW)
    ms = [m for v in out.values() for m in v]
    assert len(ms) == 1, msg
    m = ms[0]   # Low Knob (250 m up) is too low, Far Peak is 89 km away: High Hill (330 m above)
    assert m["spot"] == "hill" and m["station"] == "LUK" and m["dawn"] == "2026-12-12" and m["_cc"] == "above" and "35%" in m["title"]


def _om(snow, cloud, hours):
    t0 = NOW.replace(hour=0) - dt.timedelta(days=2)
    return {"hourly": {"time": [(t0 + dt.timedelta(hours=i)).strftime("%Y-%m-%dT%H:00") for i in range(hours)], "snowfall": snow, "cloud_cover": cloud}}


def test_snow_then_clearing(monkeypatch):
    n = 24 * 6
    snow = [0.0] * n; cloud = [90] * n
    for i in range(40, 52): snow[i] = 0.4                                    # 4.8 cm on Dec 10, stopped by ~04 UTC
    for i in range(60, 75): cloud[i] = 10                                    # clear from 12 UTC Dec 11 to ~03 UTC Dec 12
    peak = {"id": "p", "name": "Mt. Hood", "lat": 45.37, "lon": -121.70, "ele": 3429}
    cands = {"p": (peak, "spot", "Trillium Lake", 45.27, -121.74)}
    class R:
        def __init__(self, j): self.j = j
        def json(self): return self.j
    monkeypatch.setattr(winter, "http", lambda *a, **k: R([_om(snow, cloud, n)]))
    out, msg = winter.snow_moments(cands, NOW.replace(hour=10), {}, lambda *a: (None, None))
    ms = [m for v in out.values() for m in v]
    assert len(ms) == 1 and ms[0]["ev"] == "r" and ms[0]["snow_cm"] == 4.8 and ms[0]["cloud"] == 10, msg   # the Dec 11 sunrise
    cloud[60:75] = [50] * 15
    out, _ = winter.snow_moments(cands, NOW.replace(hour=10), {}, lambda *a: (None, None))
    assert out == {}                                                         # never clear enough


def test_grading(tmp_path, monkeypatch):
    log = tmp_path / "log.csv.gz"
    with gzip.open(log, "wt") as f:
        f.write("st,region,dawn,p,clim,rule,y\nLUK,Ohio Valley,2026-12-05,0.3,0.1,1,1.0\nCVG,Ohio Valley,2026-12-05,0.3,0.1,0,0.0\n")
    monkeypatch.setattr(winter, "FOG_LOG", log)
    g = winter.fog_grader()
    assert g({"station": "LUK", "dawn": "2026-12-05"}) is True and g({"station": "CVG", "dawn": "2026-12-05"}) is False
    assert g({"station": "LUK", "dawn": "2026-12-06"}) == "no fog report scored yet"
    monkeypatch.setattr(winter, "SNODAS_CACHE", tmp_path / "sn.json")
    (tmp_path / "sn.json").write_text(json.dumps({"45.370,-121.700|2026-12-05": 900, "45.370,-121.700|2026-12-03": 850,
                                                    "45.370,-121.700|2026-12-06": 900, "45.370,-121.700|2026-12-04": 990}))
    r1 = {"kind": "snow", "t": "2026-12-05T15:50:00+00:00", "plat": 45.37, "plon": -121.70}
    r2 = dict(r1, t="2026-12-06T15:50:00+00:00")
    gs = winter.snow_grader([r1, r2], NOW)
    assert gs(r1) is True and gs(r2) is False                               # +50 mm vs -90 mm


def test_grade_uses_fog_log(monkeypatch):
    now = moments.utcnow(); t = (now - dt.timedelta(days=3)).replace(hour=12, minute=40, second=0, microsecond=0)
    rec = {"tile": "39_-85", "kind": "fog", "t": t.isoformat(), "spot": "hill", "title": "Above-the-fog sunrise possible from High Hill (fog chance 35% at LUK)",
           "ev": "r", "station": "LUK", "dawn": t.strftime("%Y-%m-%d"), "lat": 39.15, "lon": -84.5, "rv": moments.RULES_V, "made": t.isoformat()}
    monkeypatch.setattr(moments.archive, "read_jsonl", lambda kind, since="": [rec])
    monkeypatch.setattr(moments.archive, "read", lambda kind, since="": [])
    monkeypatch.setattr(moments, "read_json", lambda p, d=None: d)
    monkeypatch.setattr(moments, "night_obs", lambda: {})
    from pipeline import momsat; monkeypatch.setattr(momsat, "load", lambda: {})
    monkeypatch.setattr(winter, "fog_grader", lambda: (lambda r: True))
    out = {}; monkeypatch.setattr(moments, "write_json", lambda name, obj, **k: out.update({name: obj}))
    moments.grade(); f = out["moments/grades.json"]["kinds"]["fog"]
    assert f["graded"] == 1 and f["hit_pct"] == 100 and f["by_source"] == {"airport fog report": {"graded": 1, "hit_pct": 100}}
