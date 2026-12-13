"""Missing data looks missing (roadmap 7.3): with no forecast the list shows placeholders, never a score, a how-sure
label or a leave time (Dec 11-12 user tests: flat 56 on every day, 'fair', 'leave now'). And the Kp forecast parser
reads SWPC's current format (a list of objects since Dec 2026) as well as the old header-row one."""
import pathlib, re
APP = pathlib.Path(__file__).resolve().parents[1] / "app"
js = lambda n: (APP / n).read_text(encoding="utf-8")


def test_scores_need_a_forecast():
    a = js("app.js")
    assert "const haveWx = () =>" in a
    assert re.search(r"function pickRow\(x, w\) \{\s*const nw = !haveWx\(\)", a), "pickRow must show a placeholder without a forecast"
    assert "const dayBest = d => !haveWx() ? 0" in a and "n = t && haveWx() ? t.f.n : 0" in a
    assert "!haveWx()) return h;" in js("sure.js"), "no how-sure label without a forecast"


def test_kp_forecast_reads_both_swpc_formats():
    a = js("app.js"); i = a.index("noaa-planetary-k-index-forecast"); body = a[i:i + 600]
    assert "Array.isArray(j[0])" in body and "time_tag" in body


def test_list_resorts_only_when_the_forecast_arrives():
    """Re-sorting during the first seconds without a tap moved the Moab picks 4 times (load profile, Dec 13)."""
    a = js("app.js")
    assert "if (__pin.wx !== haveWx()) return fresh();" in a and "const unseen" not in a
