import sys, json, datetime as dt
import numpy as np
sys.path.insert(0, ".")
from pipeline import nowcast as N


def blob(ny, nx, cy, cx, r=5):
    y, x = np.mgrid[0:ny, 0:nx]
    return np.where((y - cy) ** 2 + (x - cx) ** 2 <= r * r, 9, 0).astype(np.int8)


def test_motion_finds_the_shift():
    prev, cur = blob(32, 32, 8, 8), blob(32, 32, 9, 10)          # moved 2 east, 1 south in half an hour
    mv = N.motion(prev, cur, 0.5)
    assert mv[0][0] == [4.0, 2.0]
    assert mv[1][1] is None                                       # no cloud there: unknown


def test_motion_none_for_flat_blocks():
    a = np.full((16, 16), 9, np.int8)
    assert N.motion(a, a, 0.5) == [[None]]


def test_sample_upstream():
    G = {"w": -130.0, "n": 50.0, "d": 0.25}
    arr = np.zeros((32, 32), np.int8); arr[10, 10] = 7
    lat, lon = 50 - 10.5 * 0.25, -130 + 12.5 * 0.25                # cell (y 10, x 12)
    assert N.sample(arr, G, lat, lon) == 0
    mv = [[[1.0, 0.0], None], [None, None]]                        # 1 cell/h east: 2 h ago the cloud was 2 cells west
    assert N.sample(arr, G, lat, lon, mv, 2.0) == 7
    assert N.sample(arr, G, 10.0, lon) is None                     # off the grid


def test_grid_array_roundtrip():
    a = N.grid_array("0123456789" * 2, 10, 2)
    assert a.shape == (2, 10) and a[1, 9] == 9 and a.dtype == np.int8


def test_verdict_needs_every_lead():
    good = {str(L): {"n": N.MIN_N, "brier_persist": 0.2, "brier_advect": 0.18} for L in N.LEADS}
    assert N.verdict(good)
    assert not N.verdict({**good, "3": {**good["3"], "brier_advect": 0.21}})
    assert not N.verdict({**good, "2": {**good["2"], "n": 10}})
    assert not N.verdict({})


def test_parse_t():
    assert N.parse_t("2026-11-30T17:46:17.7Z") == dt.datetime(2026, 11, 30, 17, 46, 17, tzinfo=dt.timezone.utc)
    assert N.parse_t("2026-11-30T17:46:00+00:00").hour == 17


def test_update_and_grade(tmp_path, monkeypatch):
    monkeypatch.setattr(N, "DIR", tmp_path / "nowcast")
    monkeypatch.setattr(N, "FEED", tmp_path / "feed")
    G = {"w": -130.0, "n": 50.0, "d": 0.25, "nx": 32, "ny": 32}
    d9 = lambda a: "".join(str(int(v)) for v in a.ravel())
    t0 = dt.datetime(2026, 11, 30, 12, 0, tzinfo=dt.timezone.utc)
    r0 = N.update(G, d9(blob(32, 32, 8, 8)), t0.isoformat())
    assert r0["mv"] is None and r0["advect"] is False
    r1 = N.update(G, d9(blob(32, 32, 8, 10)), (t0 + dt.timedelta(minutes=30)).isoformat())
    assert r1["mv"][0][0] == [4.0, 0.0]
    # an airport under the blob's new centre reports a low overcast 1 h after the second grid
    (tmp_path / "feed" / "obsnow").mkdir(parents=True)
    lat, lon = 50 - 8.5 * 0.25, -130 + 10.5 * 0.25
    t_obs = int((t0 + dt.timedelta(minutes=90)).timestamp())
    (tmp_path / "feed" / "obsnow" / "45_-130.json").write_text(json.dumps({"s": [["KXXX", lat, lon, t_obs, 100, 0, "OVC", ""]]}))
    r2 = N.update(G, d9(blob(32, 32, 8, 12)), (t0 + dt.timedelta(minutes=60)).isoformat())
    assert r2["skill"]["1"]["n"] >= 1
    n = r2["skill"]["1"]["n"]
    r3 = N.update(G, d9(blob(32, 32, 8, 14)), (t0 + dt.timedelta(minutes=70)).isoformat())
    assert r3["skill"]["1"]["n"] == n                              # the same report isn't counted twice


def test_norm_id_and_sun_event():
    from pipeline.sunlite import sun_times
    assert N.norm_id("KPDX") == "PDX" and N.norm_id("PAGB") == "PAGB" and N.norm_id("S47") == "S47"
    rise, sett = sun_times(45.6, -122.6, dt.date(2026, 12, 7))
    assert N.sun_event(45.6, -122.6, rise + dt.timedelta(minutes=10), {}) == ("2026-12-07", "sunrise")
    assert N.sun_event(45.6, -122.6, sett - dt.timedelta(minutes=29), {})[1] == "sunset"
    assert N.sun_event(45.6, -122.6, rise + dt.timedelta(hours=3), {}) is None


def test_fit_weight_picks_the_better_source():
    sat_good = [(o, 100 - o, o) for o in (0, 100) * 50]          # satellite right, forecast wrong
    assert N.fit_weight(sat_good)[0] == 1.0
    fc_good = [(100 - o, o, o) for o in (0, 100) * 50]
    assert N.fit_weight(fc_good)[0] == 0.0


def test_blend_joins_pairs_with_the_forecast_check(tmp_path, monkeypatch):
    import gzip
    monkeypatch.setattr(N, "DIR", tmp_path / "nowcast")
    monkeypatch.setattr(N, "DATA", tmp_path)
    monkeypatch.setattr(N, "BLEND_MIN", 10)
    d = N.utcnow().date().isoformat()
    (tmp_path / "nowcast" / "pairs").mkdir(parents=True)
    (tmp_path / "archive" / "skill").mkdir(parents=True)
    pairs, sk = [], ["date,sid,lat,lon,kind,model,f_low,f_mid,o_low,o_mid,o_vis,o_wet"]
    for i in range(20):
        o = 100 if i % 2 else 0
        pairs.append(f"{d},S{i},sunrise,1,{o // 10},{o}")                  # satellite tenths match what was seen
        sk.append(f"{d},S{i},45,-122,sunrise,best_match,{100 - o},0,{o},0,10,0")   # forecast says the opposite
    (tmp_path / "nowcast" / "pairs" / f"{d[:7]}.csv").write_text("\n".join(pairs) + "\n")
    with gzip.open(tmp_path / "archive" / "skill" / f"{d[:7]}.csv.gz", "wt") as fh:
        fh.write("\n".join(sk) + "\n")
    b = N.blend()
    assert b["1"]["n"] == 20 and b["1"]["w"] == 1.0 and b["1"]["mae_sat"] == 0.0 and b["1"]["mae_fc"] == 100.0
