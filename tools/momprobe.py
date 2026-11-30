"""Moments this week (app/moments.js): serve this checkout's app/ with the data branch's feed/ and dump the week timeline,
the alert line and errors at a few places. ux/moments.txt + ux/moments_<place>.png
Run on Actions (loadprofile-branch.yml runs it on branch pushes), or diag.yml inputs.script=tools/momprobe.py."""
import asyncio, http.server, json, os, pathlib, sys, threading, traceback
from playwright.async_api import async_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
PLACES = [("Washougal", 45.582, -122.353), ("Moab", 38.573, -109.550), ("Acadia", 44.350, -68.210), ("Denver", 39.739, -104.990)]
NL = chr(10)
os.makedirs("ux", exist_ok=True)


class H(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass

    def translate_path(self, path):   # /feed/... from the data branch, everything else from app/
        p = path.split("?")[0].split("#")[0].lstrip("/")
        return str((ROOT if p.startswith("feed/") else ROOT / "app") / (p or "index.html"))


def serve():
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{s.server_address[1]}/"


READ = """() => { const m = document.querySelector('#v-now .momweek'), a = document.querySelector('#v-now .alertline');
  const pk = document.querySelector('#v-now .picks:not(.skel)');
  return { week: m ? m.innerText : null, rows: m ? m.querySelectorAll('.momrow').length : 0, alert: a ? a.innerText : null,
    pending: typeof __topsR !== 'undefined' ? __topsR.filter(x => !x).length : 'n/a', soft: typeof SOFT_ERRS === 'object' ? SOFT_ERRS : {},
    picksTop: pk ? Math.round(pk.getBoundingClientRect().top + scrollY) : null, weekTop: m ? Math.round(m.getBoundingClientRect().top + scrollY) : null }; }"""


async def place(b, base, name, lat, lon, out):
    c = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, timezone_id="America/Los_Angeles")
    st = {"ss2:loc": {"lat": lat, "lon": lon, "label": name, "src": "search", "at": 9e12}, "ss2:welcomed": True}
    await c.add_init_script("".join(f"localStorage.setItem({json.dumps(k)}, {json.dumps(json.dumps(v))});" for k, v in st.items()))
    pg = await c.new_page(); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)[:200]))
    await pg.goto(base); await pg.wait_for_timeout(15000)
    early = await pg.evaluate(READ)
    await pg.wait_for_timeout(30000)
    r = await pg.evaluate(READ)
    out.append(f"== {name}: at 15 s rows {early['rows']}, windows not ranked {early['pending']}, picks top {early['picksTop']} px; "
               f"at 45 s rows {r['rows']}, not ranked {r['pending']}, picks top {r['picksTop']} px, timeline top {r['weekTop']} px")
    out.append(f"alert line: {r['alert']}")
    out.append(r["week"] or "NO TIMELINE")
    out.append(f"page errors: {errs[:4]}  soft errors: {json.dumps(r['soft'])[:400]}")
    el = await pg.query_selector("#v-now .momweek")
    if el: await el.scroll_into_view_if_needed(); await el.screenshot(path=f"ux/moments_{name}.png")
    # Map view (mapmoments.js): moment markers, satellite grid, legend
    await pg.evaluate("show('map')"); await pg.wait_for_timeout(4000)
    mp = await pg.evaluate("""() => ({ marks: document.querySelectorAll('#map .mommark').length, grid: !!document.querySelector('#map img.satgrid'),
      legend: (document.querySelector('#mapLegend') || {}).innerText || '', soft: typeof SOFT_ERRS === 'object' ? Object.keys(SOFT_ERRS) : [] })""")
    out.append(f"map: {mp['marks']} moment markers, satellite grid {'shown' if mp['grid'] else 'not shown'}; legend: {mp['legend']}; soft error keys: {mp['soft']}")
    await pg.screenshot(path=f"ux/map_{name}.png")
    await c.close()
    return 1 if r["week"] else 0


async def main():
    base, out, n = serve(), [], 0
    async with async_playwright() as p:
        b = await p.chromium.launch()
        for name, lat, lon in PLACES:
            try: n += await place(b, base, name, lat, lon, out)
            except Exception: out.append(f"{name}: PROBE ERROR" + NL + traceback.format_exc()[-1500:])
            open("ux/moments.txt", "w").write(NL.join(out))
        await b.close()
    out.append(f"timelines shown: {n} of {len(PLACES)}"); open("ux/moments.txt", "w").write(NL.join(out)); print(NL.join(out))
    sys.exit(0 if n else 1)

asyncio.run(main())
