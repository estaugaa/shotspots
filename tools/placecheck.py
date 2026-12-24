"""What the live app recommends at one place (default Little Rock): top 8 for tomorrow's sunrise, sunset and night with
drive times and the first reasons.   python tools/placecheck.py [lat lon label drive]   (diag.yml; prints)"""
import asyncio, json, re, sys
from playwright.async_api import async_playwright
RANK = re.search(r'RANK = """(.*?)"""', open("tools/expect.py").read(), re.S).group(1)
a = sys.argv[1:]
LAT, LON, LABEL, MD = (float(a[0]), float(a[1]), a[2], int(a[3])) if len(a) >= 4 else (34.746, -92.290, "Little Rock", 90)
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for kind, grp in (("sunrise", "all"), ("sunset", "all"), ("night", "night"), ("morning", "life")):
            c = await br.new_context(viewport={"width": 390, "height": 844}, is_mobile=True)
            st = {"ss2:loc": {"lat": LAT, "lon": LON, "label": LABEL, "src": "search", "at": 9e12}, "ss2:welcomed": True, "ss2:group": grp,
                  "ss2:prefs": {"units": "us", "travel": "drive", "maxDrive": MD, "maxWalk": 30, "start": "gps"}}
            await c.add_init_script("".join(f"localStorage.setItem({json.dumps(k)}, {json.dumps(json.dumps(v))});" for k, v in st.items()))
            pg = await c.new_page(); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)[:150]))
            await pg.goto("https://estaugaa.github.io/shotspots/"); await pg.wait_for_timeout(14000)
            r = await pg.evaluate(RANK, [kind])
            ids = [t.get("id") for t in r.get("top", [])[:8]]
            why = await pg.evaluate("""(a) => { const w = allWindows(LOC, PLAN_HOURS).find(x => x.kind === a[0]) || allWindows(LOC, PLAN_HOURS)[0];
               return rankFor(w).slice(0, 8).map(x => `${Math.round(x.f.n)} ${x.s.name} [${x.s.kind || x.s.cats[0]}] ${Math.round(driveMin(x.s))} min :: ${(x.f.why || []).slice(0, 2).join('; ').slice(0, 150)}`); }""", [kind])
            print(f"######## {LABEL} {kind} ({grp}) errors={errs} spots_loaded={await pg.evaluate('SPOTS.length')}")
            print("\n".join("  " + x for x in why), flush=True)
            await c.close()
        await br.close()
asyncio.run(main())
