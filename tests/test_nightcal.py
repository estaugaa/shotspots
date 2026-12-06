import sys, datetime as dt
import numpy as np
import pandas as pd
sys.path.insert(0, ".")
from pipeline import nightcal as N

LAT, LON = 45.62, -121.17


def test_report_clear():
    assert N.report_clear({"skyc1": "CLR"}) is True
    assert N.report_clear({"skyc1": "FEW", "skyc2": "FEW"}) is True
    assert N.report_clear({"skyc1": "FEW", "skyc2": "BKN"}) is False
    assert N.report_clear({"skyc1": "M"}) is None
    assert N.report_clear({"skyc1": float("nan")}) is None


def test_night_window():
    w = N.night_window(LAT, LON, dt.date(2025, 1, 15))
    assert w and w[1] - w[0] > dt.timedelta(hours=10)                       # long winter night
    w = N.night_window(LAT, LON, dt.date(2025, 6, 21))
    assert w and dt.timedelta(hours=4) < w[1] - w[0] < dt.timedelta(hours=7)
    assert N.night_window(70.0, -150.0, dt.date(2025, 6, 21)) is None        # midnight sun


def test_old_rule_matches_app():
    assert [N.old_clear(x) for x in (0, 20, 40, 60, 90)] == [1.0, 0.8, 0.5, 0.25, 0.06]


def test_fit_curve_monotone_and_interp():
    rng = np.random.default_rng(1)
    x = rng.uniform(0, 100, 2000)
    y = np.clip(1 - x / 120 + rng.normal(0, 0.1, x.size), 0, 1)
    c = N.fit_curve(x, y)
    ys = [v for _, v in c]
    assert [g for g, _ in c] == N.GRID and all(a >= b for a, b in zip(ys, ys[1:]))
    assert abs(N.interp(c, 5) - (c[0][1] + c[1][1]) / 2) < 1e-9


def test_nights_and_score():
    from pipeline.sunlite import sun_times
    d = dt.date(2025, 1, 15)
    a0, b0 = N.night_window(LAT, LON, d)
    ts = pd.date_range(pd.Timestamp(a0).ceil("h"), pd.Timestamp(b0).floor("h"), freq="h")
    sky = pd.DataFrame({"t": ts, "skyc1": ["CLR"] * (len(ts) - 2) + ["OVC", "BKN"], "skyc2": [None] * len(ts), "skyc3": [None] * len(ts)})
    idx = pd.date_range(pd.Timestamp(a0).floor("D"), pd.Timestamp(b0).ceil("D"), freq="h")
    f = pd.DataFrame({"cloud_cover": 30.0, "cloud_cover_low": 10.0, "cloud_cover_mid": 20.0, "cloud_cover_high": 40.0}, index=idx)
    r = N.nights({"id": "TST", "lat": LAT, "lon": LON, "region": "Northwest"}, sky, f, [d])
    assert len(r) == 1 and r[0]["lowmid"] == 20.0 and r[0]["high"] == 40.0
    assert abs(r[0]["clear"] - (len(ts) - 2) / len(ts)) < 0.002
    s = N.score([[0, 1.0], [100, 0.0]], pd.DataFrame([{"lowmid": 20.0, "clear": 0.8}]))
    assert s["mae_measured"] == 0.0 and s["mae_old_rule"] == 0.0     # both say 0.8 at 20 %
