"""Training set #4 (pipeline/colourhist.py): rated sky photos joined to the nearest airport's day-ahead forecasts, HRRR
and GOES on the same local date and event."""
import csv, gzip, json, sys
sys.path.insert(0, ".")
from pipeline import colourhist, imagerate, histfc, hrrrhist, goeshist


def _w(path, cols, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(rows)


def test_join(tmp_path, monkeypatch):
    monkeypatch.setattr(imagerate, "RATED", tmp_path / "rated.csv.gz")
    for mod, d in ((histfc, "fc"), (hrrrhist, "hrrr"), (goeshist, "goes")):
        monkeypatch.setattr(mod, "OUT", tmp_path / d)
    monkeypatch.setattr(colourhist, "OUT", tmp_path / "colour")
    rate = {"vivid": "0.6", "plain": "0.1", "dull": "0.1", "fog": "0.0", "aes": "5.5", "night": "0", "other": "0.2"}
    _w(imagerate.RATED, imagerate.COLS, [
        {"pid": "1", "cell": "x", "date": "2025-01-10", "event": "s", "words": "s", "lat": "45.6", "lon": "-122.5", **rate},   # 12 km from PDX
        {"pid": "2", "cell": "x", "date": "2025-01-10", "event": "s", "words": "", "lat": "47.0", "lon": "-120.0", **rate},    # no airport near
        {"pid": "3", "cell": "x", "date": "2023-06-01", "event": "r", "words": "", "lat": "45.6", "lon": "-122.5", **rate},    # before the archive
        {"pid": "4", "cell": "x", "date": "2025-01-11", "event": "r", "words": "", "lat": "45.6", "lon": "-122.5", **rate, "vivid": "0.05", "plain": "0.05", "dull": "0.05"},  # not a sky photo
    ])
    _w(histfc.OUT / "KPDX.csv.gz", histfc.COLS, [{"date": "2025-01-10", "kind": "sunset", "hour": "2025-01-11T01", "f1_ecmwf": "40", "f2_gfs": "55", "o_max": "25"}])
    _w(hrrrhist.OUT / "2025-01.csv.gz", hrrrhist.COLS, [{"date": "2025-01-10", "sid": "KPDX", "kind": "sunset", "lead": "37", "low": "5", "mid": "20", "high": "60", "tcc": "70"},
                                                         {"date": "2025-01-10", "sid": "KPDX", "kind": "sunset", "lead": "25", "low": "6", "mid": "21", "high": "61", "tcc": "71"}])
    msg = colourhist.build({"KPDX": (45.5887, -122.5975), "KSEA": (47.449, -122.309)})
    rows = list(csv.DictReader(gzip.open(colourhist.OUT / "colour.csv.gz", "rt")))
    assert [r["pid"] for r in rows] == ["1"], msg
    r = rows[0]
    assert r["sid"] == "KPDX" and r["event"] == "sunset" and float(r["km"]) < 15
    assert r["f1_ecmwf"] == "40" and r["o_max"] == "25" and r["h_lead"] == "25" and r["h_high"] == "61" and r["g_cloud"] == ""
    assert abs(float(r["vivid_sky"]) - 0.75) < 1e-6
    s = json.load(open(colourhist.OUT / "summary.json"))
    assert s["rows"] == 1 and s["with_fc"] == 1 and s["with_hrrr"] == 1 and s["with_goes"] == 0
