// omFetch (app/app.js, roadmap 7.2): one shared back-off after a 429, a cap on calls in flight, identical requests
// shared, the forwarder once per call and not in the same second, and the first-open gate. Run: node tests/js/omfetch.test.js
const fs = require("fs"), path = require("path"), assert = require("assert");
const src = fs.readFileSync(path.join(__dirname, "..", "..", "app", "app.js"), "utf8");
const a = src.indexOf("const WORKER_URL"), b = src.indexOf("// how well-known a starter spot is");
assert(a > 0 && b > a, "omFetch block not found in app.js");
const block = src.slice(a, b);

function load(fetchImpl, env = {}) {
  const st = { welcomed: env.welcomed !== undefined ? env.welcomed : true };
  const f = new Function("fetch", "LOC", "store", "addEventListener", "isOwner",
    block + "\nreturn { omFetch, OM, omHoldFor };");
  return f(fetchImpl, env.LOC || { src: "search" }, { get: (k, d) => (k in st ? st[k] : d) }, () => {}, () => false);
}
const ok = body => ({ ok: true, status: 200, headers: new Map(), text: async () => body, clone() { return this; }, json: async () => JSON.parse(body) });
const refused = (reason, ra) => { const h = new Map(ra ? [["Retry-After", String(ra)]] : []);
  return { ok: false, status: 429, headers: h, clone() { return this; }, json: async () => ({ error: true, reason }), text: async () => "" }; };
const sleep = ms => new Promise(r => setTimeout(r, ms));
const OMU = n => "https://api.open-meteo.com/v1/forecast?latitude=" + n;

(async () => {
  // 1. a "Minutely" 429 holds direct calls for 60 s; with the forwarder refused too, the next call fails without any request
  {
    const seen = [];
    const { omFetch, OM } = load(async url => { seen.push(url); return refused("Minutely API request limit exceeded. Please try again in one minute."); });
    await assert.rejects(omFetch(OMU(1)));
    const hold = OM.hold - Date.now();
    assert(hold > 55000 && hold <= 60000, "minutely hold " + hold);
    assert(seen.filter(u => u.includes("/om?u=")).length === 1, "forwarder asked once: " + seen.length);
    const before = seen.length;
    await assert.rejects(omFetch(OMU(1)), /busy/);
    assert.strictEqual(seen.length, before, "no request while both are held");
    await omFetch(OMU(2)).catch(() => {});
    assert(seen.slice(before).every(u => u.includes("/om?u=")), "only the forwarder during a back-off");
  }
  // 2. Retry-After wins; hourly and daily limits hold longer
  {
    const { omHoldFor } = load(async () => ok("{}"));
    assert.strictEqual(omHoldFor(refused("x", 7), { reason: "Minutely" }), 7000);
    assert.strictEqual(omHoldFor(refused("x"), { reason: "Hourly API request limit exceeded" }), 600000);
    assert.strictEqual(omHoldFor(refused("x"), { reason: "Daily API request limit exceeded" }), 1800000);
    assert.strictEqual(omHoldFor(refused("x"), null), 60000);
  }
  // 3. at most 4 in flight; identical requests share one call
  {
    let live = 0, peak = 0, n = 0;
    const { omFetch } = load(async () => { n++; live++; peak = Math.max(peak, live); await sleep(30); live--; return ok('{"a":1}'); });
    const rs = await Promise.all([...Array(10)].map((_, i) => omFetch(OMU(i))).concat([omFetch(OMU(3)), omFetch(OMU(3))]));
    assert.strictEqual(peak, 4, "peak in flight " + peak);
    assert.strictEqual(n, 10, "identical requests shared: " + n);
    assert.deepStrictEqual(await rs[11].json(), { a: 1 });
    await omFetch(OMU(3)); assert.strictEqual(n, 10, "a recent answer is reused");
  }
  // 4. the forwarder is not asked in the same second as a direct call that just failed
  {
    const t = []; const t0 = Date.now();
    const { omFetch } = load(async url => { t.push([url.includes("/om?u=") ? "fwd" : "direct", Date.now() - t0]);
      if (url.includes("/om?u=")) return ok("{}"); throw new Error("network"); });
    await omFetch(OMU(9));
    const fwd = t.filter(x => x[0] === "fwd");
    assert.strictEqual(fwd.length, 1); assert(fwd[0][1] >= 950, "forwarder after " + fwd[0][1] + " ms");
  }
  // 5. first open (guest on the default place): only calls marked early go before the gate opens
  {
    const seen = [];
    const { omFetch, OM } = load(async url => { seen.push(url); return ok("{}"); }, { welcomed: false, LOC: { src: "home" } });
    const early = omFetch(OMU("e"), { early: true }), late = omFetch(OMU("l"));
    await early; await sleep(50);
    assert.deepStrictEqual(seen, [OMU("e")], "only the early call went");
    OM.released = true; await late;
    assert.strictEqual(seen.length, 2);
  }
  console.log("omfetch: all passed");
})().catch(e => { console.error(e); process.exit(1); });
