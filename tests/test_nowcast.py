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
