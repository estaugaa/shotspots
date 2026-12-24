"""Calendar text at a few places (roadmap 7.14): Northwest wildlife and the Gorge guide should appear only near the
Northwest; one full moon per cycle.   python tools/calcheck.py   (diag.yml; prints)"""
import asyncio, json
from playwright.async_api import async_playwright
PLACES = [("Little Rock", 34.746, -92.290), ("Acadia", 44.388, -68.204), ("Washougal", 45.582, -122.353)]
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for name, lat, lon in PLACES:
            c = await br.new_context(viewport={"width": 390, "height": 844}, is_mobile=True)
            st = {"ss2:loc": {"lat": lat, "lon": lon, "label": name, "src": "search", "at": 9e12}, "ss2:welcomed": True}
            await c.add_init_script("".join(f"localStorage.setItem({json.dumps(k)}, {json.dumps(json.dumps(v))});" for k, v in st.items()))
            pg = await c.new_page(); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)[:150]))
            await pg.goto("https://estaugaa.github.io/shotspots/"); await pg.wait_for_timeout(12000)
            txt = await pg.evaluate("() => { renderCal(); return document.querySelector('#v-cal').innerText; }")
            print(f"######## {name} errors={errs}\n{txt[:2500]}\n", flush=True)
            await c.close()
        await br.close()
asyncio.run(main())
