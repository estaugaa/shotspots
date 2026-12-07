import sys, datetime as dt
import numpy as np
import pandas as pd
sys.path.insert(0, ".")
from pipeline import fognat as F

LAT, LON = 45.62, -121.17


def test_regions_cover_states_once():
    seen = [s for sts in F.REGIONS.values() for s in sts]
    assert len(seen) == len(set(seen))
    assert F.region_of("WA") == "Northwest" and F.region_of("TX") == "South" and F.region_of("XX") is None


def test_pick_is_stable_and_needs_climo():
    sts = [{"id": f"S{i}", "region": "Northwest", "climo_r": [1] * 260} for i in range(30)] + [{"id": "NOC", "region": "Northwest", "climo_r": None}]
    a, b = F.pick(sts, 5), F.pick(list(reversed(sts)), 5)
    assert [s["id"] for s in a["Northwest"]] == [s["id"] for s in b["Northwest"]]
    assert len(a["Northwest"]) == 5 and "NOC" not in [s["id"] for s in a["Northwest"]]
    assert a["South"] == []


def test_fog_report():
    assert F.fog_report("0.25", "")
    assert F.fog_report("1.00", None)
    assert not F.fog_report("1.5", "BR")
    assert F.fog_report("2.0", "FG")
    assert F.fog_report(float("nan"), "FZFG")
    assert not F.fog_report("3", "BCFG") and not F.fog_report("3", "MIFG") and not F.fog_report("3", "PRFG")


def test_climo_share_pools_three_weeks():
    r = [0] * 260
    for w in (9, 10, 11):
        r[w * 5], r[w * 5 + 4] = 30, 6        # n, fog
    st = {"climo_r": r}
    day = dt.date(2025, 3, 12)                 # week 10
    assert abs(F.climo_share(st, day) - 18 / 90) < 1e-9
    assert F.climo_share(st, dt.date(2025, 7, 1)) is None   # no reports that week
    assert F.climo_share({"climo_r": None}, day) is None


def test_ets_and_threshold():
    y = np.array([1, 1, 0, 0, 0, 0, 0, 0])
    assert F.ets([1, 1, 0, 0, 0, 0, 0, 0], y, 0.5) == 1.0
    assert F.ets([0] * 8, y, 0.5) == 0.0
    assert F.ets([1] * 8, y, 0.5) == 0.0                  # always yes has no skill
    p = np.array([0.9, 0.6, 0.4, 0.1, 0.1, 0.05, 0.3, 0.2])
    thr, s = F.best_threshold(p, y)
    assert 0.4 < thr <= 0.6 and s == 1.0
    assert abs(F.brier([0.5, 0.5], [1, 0]) - 0.25) < 1e-12


def test_live_gate():
    h = {"brier_model": 0.06, "brier_clim": 0.08}
    lv = {"n": 400, "fog": 30, "brier_model": 0.05, "brier_clim": 0.07, "ets_model": 0.3, "ets_rule": 0.2}
    assert F.region_live({"heldout": h, "live": lv})[0]
    assert not F.region_live({})[0]
    assert not F.region_live({"heldout": {"brier_model": 0.09, "brier_clim": 0.08}, "live": lv})[0]
    assert not F.region_live({"heldout": h, "live": {**lv, "n": 100}})[0]                      # not enough shadow dawns
    assert not F.region_live({"heldout": h, "live": {**lv, "fog": 5}})[0]
    assert not F.region_live({"heldout": h, "live": {**lv, "ets_model": 0.15}})[0]            # worse than the rule
    assert not F.region_live({"heldout": h, "live": {**lv, "brier_model": 0.08}})[0]
    assert not F.region_live({"heldout": h, "live": {**lv, "ets_model": 0.295, "ets_rule": 0.294}})[0]   # a tie isn't a win
    assert not F.region_live({"heldout": h, "live": {**lv, "brier_model": 0.0695}})[0]                   # within 2% of climatology


def test_dawn_rows_label_window_and_features():
    from pipeline.sunlite import sun_times
    d = dt.date(2025, 1, 15)
    sr, _ = sun_times(LAT, LON, d)
    sr = pd.Timestamp(sr)
    prv = pd.Timestamp(sun_times(LAT, LON, d - dt.timedelta(days=1))[0])
    eve = pd.Timestamp(dt.datetime(2025, 1, 15, 2, 0), tz="UTC")
    rep = lambda t, vs, wx="": {"t": t, "tmpf": 40.0, "dwpf": 38.2, "sknt": 3.0, "vsby": vs, "wxcodes": wx, "skyc1": "CLR"}
    a = pd.DataFrame([rep(eve - pd.Timedelta(minutes=30), 10), rep(eve, 10), rep(prv, 10),
                      rep(sr - pd.Timedelta(minutes=50), 10), rep(sr + pd.Timedelta(minutes=90), 0.5, "FG"),
                      rep(sr + pd.Timedelta(hours=3), 0.25, "FG")])      # outside the window
    a["fog"] = [F.fog_report(v, w) for v, w in zip(a.vsby, a.wxcodes)]
    idx = pd.date_range(sr.floor("D") - pd.Timedelta(days=1), sr.floor("D") + pd.Timedelta(days=1), freq="h", tz="UTC")
    f = pd.DataFrame({"temperature_2m": 2.0, "dew_point_2m": 1.5, "wind_speed_10m": 4.0, "precipitation": 0.1}, index=idx)
    st = {"id": "TST", "lat": LAT, "lon": LON, "climo_r": [30, 0, 0, 0, 6] * 52}
    rows = F.dawn_rows(st, a, f, [d])
    assert len(rows) == 1
    r = rows[0]
    assert r["y"] == 1 and r["o_fog_prev"] == 0.0
    assert abs(r["o_spread"] - 1.0) < 1e-6 and r["o_clear"] == 1.0
    assert abs(r["f_spread"] - 0.5) < 1e-9 and abs(r["climo"] - 0.2) < 1e-9
    assert abs(r["f_rain24"] - 2.4) < 1e-9 and r["vis_fc"] is None
    # same dawn with that report clear: no fog; with only one report in the window: no label
    b = a.copy()
    b.loc[4, ["vsby", "wxcodes", "fog"]] = [10, "", False]
    assert F.dawn_rows(st, b, f, [d])[0]["y"] == 0
    assert F.dawn_rows(st, a.drop(index=4), f, [d])[0]["y"] is None


def test_empty_rows_file_is_skipped(tmp_path):
    # Dec 3: a station with no labelled dawns left an empty .csv.gz and the fit crashed (EmptyDataError)
    p = tmp_path / "X.csv.gz"
    pd.DataFrame([]).to_csv(p, index=False, compression="gzip")
    assert F.read_rows(p) is None
    assert F.read_rows(tmp_path / "missing.csv.gz") is None
    q = tmp_path / "Y.csv.gz"
    pd.DataFrame([{"st": "Y", "y": 1}]).to_csv(q, index=False, compression="gzip")
    assert len(F.read_rows(q)) == 1


def test_fit_survives_an_empty_station_file(tmp_path, monkeypatch):
    monkeypatch.setattr(F, "DIR", tmp_path)
    (tmp_path / "rows").mkdir()
    sts = [{"id": f"S{i}", "region": "Hawaii", "climo_r": [1] * 260, "lat": 21, "lon": -157} for i in range(3)]
    for s in sts:
        pd.DataFrame([]).to_csv(tmp_path / "rows" / f"{s['id']}.csv.gz", index=False, compression="gzip")
    models = {}
    done = F.fit({}, sts, models)
    assert "Hawaii" in done and "too little data" in models["Hawaii"]["note"]
