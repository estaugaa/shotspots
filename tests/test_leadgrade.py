"""Lead-time grading (pipeline/leadgrade.py): capture keeps 1-3 day leads per model, grading joins airport and webcam
truth, and a model is picked only when it is clearly better on the same events."""
import datetime as dt, random
from pipeline import archive, leadgrade


class _Resp:
    ok, status_code = True, 200
    def __init__(self, j): self._j = j
    def json(self): return self._j


def test_capture_and_grade(tmp_path, monkeypatch):
    monkeypatch.setattr(archive, "ROOT", tmp_path / "archive")
    wrote = {}
    monkeypatch.setattr(leadgrade, "write_json", lambda name, obj: wrote.update({name: obj}))
    now = dt.datetime(2026, 12, 1, 2, 0, tzinfo=dt.timezone.utc)
    pts = {"a:KPDX": (45.59, -122.6), "c:or1": (45.5, -122.4)}
    hours = [(now + dt.timedelta(hours=i)).strftime("%Y-%m-%dT%H:00") for i in range(96)]
    def fake_get(url, params, timeout):
        n = len(params["latitude"].split(",")); h = {"time": hours}
        for m in leadgrade.MODELS:
            if m == "gfs_hrrr": h.update({f"{v}_{m}": [10] * 48 + [None] * 48 for v in leadgrade.VARS})   # HRRR stops at 48 h
            else: h.update({f"{v}_{m}": [80 if v.startswith("cloud_cover_low") else 20] * 96 for v in leadgrade.VARS})
        return _Resp([{"hourly": h}] * n)
    monkeypatch.setattr(leadgrade.requests, "get", fake_get)
    monkeypatch.setattr(leadgrade.time, "sleep", lambda s: None)
    n, rows = leadgrade.capture(pts, now)
    got = archive.read("leadfc", "2026-12-01", "date")
    assert n == 2 and rows == len(got) > 0
    assert {r["lead"] for r in got} == {"1", "2", "3"}
    assert not [r for r in got if r["model"] == "gfs_hrrr" and r["lead"] == "3"]   # beyond HRRR's range: not saved
    # truth: the airport saw 0 low cloud at every event; the camera saw grey sky
    sk = [{"date": r["date"], "sid": "KPDX", "lat": 45.59, "lon": -122.6, "kind": r["kind"], "model": "best_match", "f_low": 0, "f_mid": 0,
           "o_low": 0, "o_mid": 0, "o_vis": 10, "o_wet": 0} for r in got if r["pt"] == "a:KPDX"]
    archive.append("skill", list(sk[0]), sk, lambda r: r["date"], lambda r: (r["date"], r["sid"], r["kind"], r["model"]))
    cf = ["date", "cam", "event", "lat", "lon", "sky_warm", "sky_blue", "sky_grey", "t", "mv", "face"]
    ct = [{"date": r["date"], "cam": "or1", "event": r["kind"], "lat": 45.5, "lon": -122.4, "sky_warm": i % 3, "sky_blue": 10 + i, "sky_grey": 40 - i,
           "t": r["hour"] + ":10:00", "mv": "2", "face": 20} for i, r in enumerate(x for x in got if x["pt"] == "c:or1" and x["model"] == "best_match")]
    archive.append("camtruth", cf, ct, lambda r: r["date"], lambda r: (r["date"], r["cam"], r["event"]))
    later = now + dt.timedelta(days=5)
    out = leadgrade.grade(days=30, now=later)
    g = out["grades"]
    assert g["best_match|west|1"]["mae_low"] == 80 and g["gfs_hrrr|west|1"]["mae_low"] == 10
    assert g["best_match|west|1"]["brier_rain"] == 0.04
    assert g["best_match|ridge|1"]["n"] >= 1
    assert out["pick"] == {}   # far too few events to pick anything
    h = out["tests"]["west|1"]["hours"]; assert 0 < h[0] <= h[1] <= 24
    assert wrote["leadgrade.json"] is out


def test_choose_needs_a_clear_paired_gain():
    rnd = random.Random(3)
    clear = {(f"S{i}", f"2026-11-{10 + i % 10:02d}", "sunset"): {"best_match": 30 + rnd.gauss(0, 5), "gfs_hrrr": 20 + rnd.gauss(0, 5),
                                                             "ecmwf_ifs025": 30 + rnd.gauss(0, 5)} for i in range(400)}
    assert leadgrade.choose(clear)["pick"] == "gfs_hrrr"
    noise = {k: {"best_match": 30 + rnd.gauss(0, 10), "gfs_hrrr": 30 + rnd.gauss(0, 10)} for k in clear}
    assert leadgrade.choose(noise)["pick"] is None
    few = dict(list(clear.items())[:100])
    assert leadgrade.choose(few)["pick"] is None   # under 200 pairs


def test_calibration_switches_on_only_when_held_out_error_falls():
    rnd = random.Random(5)
    days = [f"2026-11-{d:02d}" for d in range(1, 29)]
    # forecast always 20 points too high: calibration fixes it on the held-out days
    biased = [(f, max(0, f - 20), rnd.choice(days)) for f in (rnd.choice(range(20, 101, 5)) for _ in range(1200))]
    c = leadgrade.calibrate(biased)
    assert c["on"] and c["err_cal"] < c["err_raw"] - 1 and c["n_test"] >= 200
    honest = [(f, f, rnd.choice(days)) for f in (rnd.choice(range(0, 101, 5)) for _ in range(1200))]
    assert not leadgrade.calibrate(honest)["on"]
    assert not leadgrade.calibrate(biased[:150])["on"]   # too few held-out pairs


def test_mid_cloud_is_never_switched_on():
    rnd = random.Random(7)
    days = [f"2026-11-{d:02d}" for d in range(1, 29)]
    biased = [(f, max(0, f - 20), rnd.choice(days)) for f in (rnd.choice(range(20, 101, 5)) for _ in range(1200))]
    c = leadgrade.calibrate(biased, eligible=False)
    assert not c["on"] and c["err_cal"] < c["err_raw"] and "12,000 ft" in c["why"]


def test_mos_blend_and_deck_switch_on_only_when_better():
    from pipeline import mos
    rnd = random.Random(11)
    def ev(n, days, good):
        out = []
        for i in range(n):
            o = rnd.choice([0, 0, 0, 44, 75, 100, 100]); d = 739000 + i % days
            e = min(100, max(0, o + rnd.gauss(0, 8 if good else 40))); g = min(100, max(0, o + rnd.gauss(15, 30)))
            out.append({"day": d, "obs": o, "f": {"best_match": (g, 0), "ecmwf_ifs025": (e, 0)}})
        return out
    f = mos.fit(ev(1200, 10, True), [3, 21])
    assert f["on"]["blend"] and f["on"]["deck"] and f["weights"][1] > 0.5 and f["hours"] == [3, 21]
    assert set(f["bins"]) <= {str(k) for k in range(10)} and len(f["deck"]["coef"]) == 6
    assert not mos.fit(ev(1200, 5, True))["on"]["blend"]   # under 7 days
    assert "why" in mos.fit([{"day": 1, "obs": 0, "f": {"best_match": (0, 0)}}] * 500)   # no ECMWF
