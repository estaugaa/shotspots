"""What would a model pick (app/modelpick.js) change? Ranks the next sunrise and sunset on the live site twice, as it is
and with the pick forced (default: ECMWF for every lead day in the region), and prints the top 5 side by side with each
spot's cloud and colour score. Read-only: nothing is saved but ux/pickab.txt.

    python tools/pickab.py [region] [model]      (region east|west, default east; model default ecmwf_ifs025)
"""
import asyncio, json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import scoretest   # noqa: E402

CASES = {"east": [("Great Smoky Mountains", (35.653, -83.507), {"maxDrive": 45}), ("Acadia", (44.35, -68.22), {"maxDrive": 45}),
                  ("Shenandoah", (38.53, -78.44), {"maxDrive": 45}), ("Chicago", (41.88, -87.63), {"maxDrive": 45})],
         "west": [c for c in scoretest.LIVE_CASES if c[1][1] < -100][:4]}
AB = """(async ([kinds, pick]) => {
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  for (let i = 0; i < 120 && !WX; i++) await sleep(250);
  for (let i = 0; i < 120 && typeof FEED !== "undefined" && !FEED.eager; i++) await sleep(250);
  if (!WX) return { err: "no forecast" };
  const top = () => kinds.map(kind => { const w = allWindows(LOC, PLAN_HOURS).find(x => x.kind === kind && !x.live); if (!w) return { kind };
    if (typeof __skyMemoAt !== "undefined") __skyMemoAt = -1;
    return { kind, ahead: Math.round((w.peak - Date.now()) / 36e5), top: rankFor(w).slice(0, 5).map(x => { const k = skyAt(x.s, w) || {};
      return { name: x.s.name, score: x.f.n, low: k.low, mid: k.mid, high: k.high, q: k.q, model: k.model || "best_match" }; }) }; });
  const a = top();
  LEADPICK = pick; PICKWX = null; await loadPicked();
  for (let i = 0; i < 80 && !PICKWX; i++) await sleep(250);
  if (!PICKWX) return { a, err: "the picked model did not load" };
  return { a, b: top() }; })"""


async def main(region, model):
    from playwright.async_api import async_playwright
    pick = {f"{region}|{d}": model for d in (1, 2, 3)}
    lines = [f"Pick A/B on the live site: {region}, {model} for lead days 1-3 (B) vs as served (A). Top 5, score (low/mid/high cloud, colour q)."]
    async with async_playwright() as p:
        br = await p.chromium.launch()
        for name, (lat, lon), prefs in CASES[region]:
            r = await scoretest.live_eval(br, name, lat, lon, prefs, AB, [["sunrise", "sunset"], pick])
            lines.append(f"\n{name}" + (f"  ERROR {r['err']}" if r.get("err") else ""))
            for wa, wb in zip(r.get("a") or [], r.get("b") or []):
                lines.append(f"  {wa['kind']} (~{wa.get('ahead')} h ahead)")
                for i in range(5):
                    f = lambda x: f"{x['name'][:34]:34s} {x['score']:5.1f} ({x['low']}/{x['mid']}/{x['high']}, q {x['q']})" if x else ""
                    xa = (wa.get("top") or [None] * 5)[i] if i < len(wa.get("top") or []) else None
                    xb = (wb.get("top") or [None] * 5)[i] if i < len(wb.get("top") or []) else None
                    lines.append(f"    {i + 1}. A {f(xa) if xa else '-':60s} | B {f(xb) if xb else '-'}")
        await br.close()
    out = "\n".join(lines); print(out)
    d = scoretest.ROOT / "ux" if hasattr(scoretest, "ROOT") else pathlib.Path("ux"); d.mkdir(exist_ok=True)
    (d / "pickab.txt").write_text(out + "\n", encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "east", sys.argv[2] if len(sys.argv) > 2 else "ecmwf_ifs025"))
