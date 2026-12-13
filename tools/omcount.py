"""Count Open-Meteo calls on first open (roadmap 7.2): a fresh Playwright context (no saved place, no service worker),
phone viewport, no location permission, so the app opens on its default place as a first-time user's would.

Counts every request to *.open-meteo.com and to the forwarder (worker /om) for SECONDS after load, by host and kind,
plus 429/400 answers and the most calls in flight at once.

    python tools/omcount.py            live site
    python tools/omcount.py --local    this checkout's app/ (feed/ fetched from the live site)
    --s=N     watch N seconds (default 90)      --429=N   every Open-Meteo call answers 429 for the first N seconds
"""
import re, asyncio, collections, http.server, json, sys, threading, time, urllib.parse
from pathlib import Path

LOCAL = "--local" in sys.argv
SECONDS = int(next((a.split("=")[1] for a in sys.argv if a.startswith("--s=")), 90))
REFUSE = int(next((a.split("=")[1] for a in sys.argv if a.startswith("--429=")), 0))
LIVE = "https://estaugaa.github.io/shotspots/"


def serve_local():
    root = Path(__file__).resolve().parents[1] / "app"
    class H(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
        def translate_path(self, path):
            q = urllib.parse.urlparse(path).path.lstrip("/")
            return str(root / (q or "index.html"))
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{s.server_address[1]}/"


def kind(url):
    u = urllib.parse.urlparse(url)
    if u.path == "/om":
        inner = urllib.parse.urlparse(urllib.parse.parse_qs(u.query).get("u", [""])[0]); return "forwarder", inner
    return "direct", u


async def main():
    from playwright.async_api import async_playwright
    url = serve_local() if LOCAL else LIVE
    calls, inflight, peak, status = [], 0, 0, collections.Counter()
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(viewport={"width": 375, "height": 812}, service_workers="block")
        page = await ctx.new_page()
        if LOCAL:
            async def feed(route):
                path = urllib.parse.urlparse(route.request.url).path.lstrip("/")
                try: await route.fulfill(response=await route.fetch(url=LIVE + path))
                except Exception: await route.abort()
            await page.route("**/feed/**", feed)
        t0 = time.time()
        if REFUSE:   # every Open-Meteo call (direct and via the forwarder) answers 429 for the first REFUSE seconds
            async def refuse(route):
                if time.time() - t0 < REFUSE: await route.fulfill(status=429, body='{"error":true,"reason":"Too many requests"}', headers={"Access-Control-Allow-Origin": "*"})
                else: await route.continue_()
            await page.route("**/*open-meteo.com/**", refuse); await page.route("**/om?u=*", refuse)
        def om(r): return "open-meteo.com" in r.url or "/om?u=" in r.url
        def on_req(r):
            nonlocal inflight, peak
            if not om(r): return
            inflight += 1; peak = max(peak, inflight); how, u = kind(r.url)
            q = urllib.parse.parse_qs(u.query)
            calls.append((round(time.time() - t0, 1), how, u.hostname, "minutely" if "minutely_15" in u.query else "current" if "current" in q else "hourly",
                          len((q.get("latitude", [""])[0]).split(",")), u.geturl()))
        def on_done(r):
            nonlocal inflight
            if om(r): inflight -= 1
        async def on_resp(r):
            if om(r.request): status[r.status] += 1
        errs = []; page.on("pageerror", lambda e: errs.append(str(e)[:200]))
        page.on("request", on_req); page.on("requestfinished", on_done); page.on("requestfailed", on_done)
        page.on("response", lambda r: asyncio.ensure_future(on_resp(r)))
        await page.goto(url, wait_until="domcontentloaded")
        await page.wait_for_timeout(SECONDS * 1000)
        state = await page.evaluate("typeof OM === 'object' ? {calls: OM.calls, refused: OM.refused, released: OM.released} : null")
        await b.close()
    by = collections.Counter((c[1], c[2], c[3]) for c in calls)
    print(f"{'local checkout' if LOCAL else 'live'} {url}: {len(calls)} Open-Meteo calls in {SECONDS} s "
          f"({sum(1 for c in calls if c[1] == 'direct')} direct, {sum(1 for c in calls if c[1] == 'forwarder')} via forwarder); "
          f"most in flight {peak}; answers {dict(status)}" + (f"; all refused for the first {REFUSE} s" if REFUSE else ""))
    for k, n in by.most_common(): print(f"  {n:3d}  {k[0]:9s} {k[1]:28s} {k[2]}")
    print("  page errors:", errs or "none", "| app's own counter:", state)
    if "--v" in sys.argv:
        for c in calls: print("   ", c[0], c[1], c[5][:90], "...", re.sub(r"(latitude|longitude)=[^&]*", "", c[5])[30:260])
    print(f"  distinct requests {len({c[5] for c in calls})};", "first 10 s:", sum(1 for c in calls if c[0] <= 10), "| points per call:", sorted(collections.Counter(c[4] for c in calls).items()))


if __name__ == "__main__":
    asyncio.run(main())
