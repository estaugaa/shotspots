"""Night list essentials on the live site (roadmap 7.9): per-card darkness and Milky Way core, header Milky Way + aurora.
    python tools/nightcheck.py   (diag.yml; prints)"""
import asyncio, json
from playwright.async_api import async_playwright
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for name, lat, lon in (("Little Rock", 34.746, -92.290), ("Washougal", 45.582, -122.353)):
            c = await br.new_context(viewport={"width": 390, "height": 844}, is_mobile=True)
            st = {"ss2:loc": {"lat": lat, "lon": lon, "label": name, "src": "search", "at": 9e12}, "ss2:welcomed": True, "ss2:group": "night"}
            await c.add_init_script("".join(f"localStorage.setItem({json.dumps(k)}, {json.dumps(json.dumps(v))});" for k, v in st.items()))
            pg = await c.new_page(); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)[:150]))
            await pg.goto("https://estaugaa.github.io/shotspots/"); await pg.wait_for_timeout(15000)
            out = await pg.evaluate("""() => { const w = allWindows(LOC, PLAN_HOURS).find(x => x.kind === "night"); if (!w) return {err: "no night window"};
              UI.focus = allWindows(LOC, PLAN_HOURS).indexOf(w); render();
              return { head: [...document.querySelectorAll('#winDetail p.muted')].map(e => e.innerText).join(' | '),
                       cards: [...document.querySelectorAll('#winDetail ~ * .pick, .pick')].slice(0, 5).map(e => e.innerText.replace(/\\n/g, ' / ')) }; }""")
            print(f"######## {name} errors={errs}\n  head: {out.get('head') or out}\n" + "\n".join("  card: " + x[:200] for x in out.get("cards", [])), flush=True)
            await c.close()
        await br.close()
asyncio.run(main())
