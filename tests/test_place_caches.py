"""Place change is atomic (roadmap 7.1): a per-place cache must be tagged with the place it was ASKED for, never with
locKey() read after an await (the place may have changed meanwhile: Washougal data tagged as Santa Monica), and every
file holding per-place caches registers a dropper in PLACE_DROP so a switch never shows the old place's panels."""
import pathlib, re
APP = pathlib.Path(__file__).resolve().parents[1] / "app"


def js(name):
    return (APP / name).read_text(encoding="utf-8")


def test_no_cache_tagged_with_the_place_after_the_fetch():
    bad = [f"{p.name}:{i + 1}" for p in sorted(APP.glob("*.js")) if p.name != "data.js"
           for i, line in enumerate(p.read_text(encoding="utf-8").splitlines()) if "key: locKey()" in line]
    assert not bad, f"capture const key = locKey() before the request and check it after: {bad}"


def test_place_droppers_registered():
    assert "function dropStale()" in js("app.js") and re.search(r"function setLoc\([^)]*\) \{\s*LOC = [^\n]*dropStale\(\)", js("app.js"))
    assert re.search(r"function render\(\) \{\s*if \(!__scriptsIn\) return;\s*dropStale\(\);", js("app.js"))
    for f in ("extras.js", "live.js", "sky.js"):
        assert "PLACE_DROP.push(" in js(f), f"{f} keeps per-place caches but registers no dropper"
