# Roadmap (plan of Nov 23, 2026)

Goal: the best photo spot near you at any moment, forecast as accurately as the data allows, with the area's unique
moments (fog, rainbows, alignments, bird gatherings, aurora, fresh snow...) found and graded automatically.
Rules: free data only; each change is applied by an automatic held-out test, not by review; Eric reads one weekly report.

How to use this file: claim an item before starting (status `doing`, your branch), update it in the same commit as the
work, and mark it `done` only with the measured result. One item per session; items touching the same files wait.
Status: `todo`, `doing (<branch>)`, `done (<date>: <result>)`, `dropped (<reason>)`.

## Phase 0: hygiene
- 0.1 Alert settings KeyError 'aurora_kp' (swallowed each run). done (Nov 23: a key missing from an older form keeps its default)
- 0.2 Forecast check: airport 'M' values logged as errors. done (Nov 23: cover without a height skipped quietly, as before)
- 0.3 App: 26 empty catches -> noteErr() (CLAUDE.md rule). done (Nov 23: 12 that guard work now noteErr; storage/vibrate ones stay silent on purpose; scoring test 6/6)
- 0.4 Smoke test: find the HTTP 429 source (WebKit). done (Nov 30: api.open-meteo.com/v1/forecast, 3 a load in webkit and chromium; Open-Meteo's free limit is per IP and GitHub's runners share IPs with the pipeline's own calls. The app already falls back to the forwarder (omFetch), so smoke.py now counts 429s and forwarder answers and flags only 'forecast unavailable')
- 0.5 Nightly expectation 'Acadia sunrise: Cadillac near the top' failed Nov 23: weather or regression? done (Nov 23: weather. Nov 24
  sunrise overcast: 'flat light' gives surf beaches 30, summits 16; the failing run predates the 1.1 change. Also: the
  name match hit the eBird hotspot 'Acadia NP: Cadillac Mountain' (rank 16), not the summit (rank 19); see 1.1 issues)
- 0.6 Remove dead Flickr paths (photos, originality: no key exists). deferred (low value: both jobs skip in under a second; touches 5 files)

## Phase 1: national coverage (fixes most ties)
- 1.1 Spot quality for all 75k spots from the Commons dump: distinct photographers within ~350 m, golden-hour share
  (learned light), busiest months; replaces photostats' API crawl and seedpop's Commons part. Metric: share of spots with
  measured quality (19% now); scoring test top 3 sane. done by another session (Nov 23, 0816f544: feed/spotphotos.json,
  22,830 spots published, app/phototime.js). Open issues (Nov 23 check, Cadillac summit): (a) one 12% golden-hour baseline
  for sunrise and sunset, though sunrise shooting is rarer everywhere (Commons: Cadillac 18% of photo days at sunrise vs
  ~5% typical, yet penalised for 1 of 14); (b) 'lift-adjusted' quality compares a spot with its area, so the most famous
  spot inside a famous park reads ordinary (Cadillac summit x0.87). Fix: per-event baselines with a binomial test (only
  act when the evidence is clear), and quality on absolute photographers with area lift as a tie-breaker.
  Found Nov 23, fixed: tz_for() defaulted every state outside 10 western ones to Pacific time, so camera times east of
  the Rockies were read 1-3 h off (spots with 10+ photographers: median sunrise share 2%, sunset 24%). Now the nearest
  airport station's zone (all states, split states correct), fallback table for 51; spotphotos publishes per-event
  baselines and runs daily (job_daily, ~30 s). Next: after the Nov 24 rebuild, re-record the scoring-test data, then
  switch phototime.js to the per-event baseline with shrinkage (tested Nov 23 on the old data: changes small, but the
  old data can't judge it). Lift: an 'urban only' rule (300-1,000 photographers within 5 km) put Crystal Springs
  Rhododendron Garden first at sunrise and sunset, so it was not shipped; to be fitted on data (5.1).
  Nov 24: per-event baseline (sunrise 5%, sunset 20%) with shrinkage shipped; #1 unchanged in all 6 scoring-test cases
  (Mather Point sunrise 90->99, Multnomah 39->44; sunset boosts shrink: Tunnel View 77->70). Scoring test now waits for
  the eager feeds (a capture had ranked before spotphotos arrived). Lift: still open (5.1). done
- 1.2 Curate spots by data (non-photo places out; birding hotspots to the Wildlife filter only). done Nov 23 (claude/gifted-sanderson-3f3abb):
  of 75,346 starter spots, 19 control towers and 13 park-ride towers dropped, 785 lose fame borrowed from another Wikidata item
  (job=seedclean, monthly); Denver sunset top 8 all views on the same forecast (was a ride tower #1). Birding hotspots unchanged
  (they already score x0.55 outside Wildlife).
- 1.3 National layers: GOES grid for the lower 48, airport reports nationwide, fog model trained per region, eBird
  notable + counts in tiles (needs an EBIRD_KEY secret, Eric). done (Dec 11: eBird key in, 3,249 notable sightings in 476 tiles daily). Airport reports: already national
  (metar.py 5-degree obsnow tiles). Satellite gap grid: GOES-19 (East) added east of 105W, grid now 130W-65W, 24N-50N (was
  the West only); falls back to the western grid if the East scan fails (tested with stand-in data; first real run on
  the next GOES job). Fog model per region: see 2.4.
- 1.4 Alerts per area for every user, not per home. done in the app (Nov 24: app/moments.js finds moments in the next
  48 h from the app's own ranking, anywhere: rainbow chance, above the fog, fresh snow on a peak, moon on the horizon,
  aurora watch; one per kind, up to 4, in the alert line and alerts sheet; outside coverage the line used to be off.
  Checked in the scoring-test replay: Washougal moon + rainbow at Multnomah Falls, Grand Canyon and Yosemite moon.)
  Left: push notifications still come from the pipeline's home-area alerts; grading the moments (4.1).
- 1.5 Terrain horizons for every spot with photo evidence; light.json split into tiles loaded on demand. built (branch claude/horizons-light-tiles): deepnat now covers every starter spot with Commons photographers (about 9,650 more than the ~10.5k done; not hotspots, refuges, caves) and is scheduled daily until done; light in 1-degree tiles, same data and rankings as the whole file on the live site (Washougal, Moab, Cannon Beach), Washougal fetches 9 tiles instead of 1.38 MB. Left: the first deepnat/light runs on Actions and a load profile after publishing.

## Phase 2: forecast accuracy
- 2.1 Ensemble cloud forecasts: chance of a gap toward the sun and of colour; confidence by lead time. doing (claude/ensemble):
  ECMWF 51-member ensemble (the only free one with low/mid/high cloud) at 60 webcams + 60/150 km toward the sun, nightly in
  job=leadgrade (data/archive/ensfc), graded vs webcam warm sky next to the app's own sky score on the same events
  (feed/leadgrade.json `ens`, by lead day). App (app/ensemble.js): 'Chance of colour' line under the window, MODELED,
  display only. Left: score and confidence label use it only once ens.use (beats the app's score by 0.05+ relative rho,
  300+ events, 10+ days; ~Dec 15).
- 2.2 Lead-time grading: nightly day-ahead forecasts at camera and airport points, graded; best model per region/lead. doing (claude/leadgrade):
  job=leadgrade nightly 6 PM PT saves 4 models x 1-3 day leads at ~600 airports + ~600 webcams (data/archive/leadfc), grades
  low/mid cloud, rain (Brier), fog hits, webcam grey/warm (feed/leadgrade.json); app/modelpick.js swaps in a model only where
  it is clearly better (paired, day-bootstrapped; none yet). Left: first picks after ~2 weeks of graded events (~Dec 15).
  Dec 6: gate held only by the 7-day rule (east ECMWF: 2.9-5.4 points lower low-cloud error, p 1.0, 4-6 days); picks now
  apply only at the hours ahead they were graded (day 1 ~9-24 h); webcam grades on ridge cameras only. tools/pickab.py A/B.
- 2.3 0-3 h satellite nowcast nationwide incl. cloud-top height (cirrus vs low deck). doing (claude/nowcast-23, Nov 30):
  goes_grid.json gains h9 (cloud topping >= 6 km, the colour canvas) beside d9 (below 4 km, blocks low sun), cloud motion
  per 4-degree block from consecutive scans (pipeline/nowcast.py), and a grade of moved vs unmoved grids at 1/2/3 h against
  every US airport report; the app's sun-path check looks upstream only once moving wins at every lead (>= 2,000 reports
  each). On Nov 30 scans, moving cut the error vs the next scan by ~30% where motion was found. Left: h9 in the app's canvas
  (needs its own grade, e.g. webcams), webcams as a second truth.
  Dec 7 graded: moving beats not moving at 1-3 h over ~500,000 airport reports per lead (Brier 0.299 vs 0.301 at 1 h), so
  it stays on; satellite-vs-forecast weight fitted per lead. Nowcast done; h9 canvas and webcam truth still left.
- 2.4 Fog model out of shadow wherever it beats climatology (PNW now: Brier 0.116 vs 0.152). doing (claude/fog-national, Nov 30):
  pipeline/fognat.py, 11 regions x ~20 airports, held-out dawns from 2025-09; a region goes live only after it also beats
  climatology and the visibility rule on >= 300 live shadow dawns (the rule can't be backtested: no free archive of
  day-ahead visibility). App hook in skyAt (fogModelAt) is inert until a region is live.
  Dec 3 held-out (dawns from 2025-09, ~8,500 per region): the model beats climatology on Brier in 10 of 11 regions
  (e.g. Upper Midwest 0.079 vs 0.093, Northeast 0.065 vs 0.078, Southwest 0.027 vs 0.034; AUC 0.80-0.92 vs 0.62-0.89);
  Hawaii ties (fog on 1% of dawns). Live shadow: 3 dawns so far; no region is past the 300-dawn gate yet.
  Dec 11: live in Ohio Valley and Northeast (model beats climatology and the visibility rule live); the rest stay in
  shadow and switch themselves when they pass (Dec 7 rule: Brier 2%+ better and ETS 0.02+ above the rule).

## Phase 3: one data-fitted scoring model
- 3.1 Unified feature model (cloud by level, sun gap, rain/clearing, sun breaks, fog vs height, snow, wind; spot facts as
  inputs), fitted on sun-facing ridge cams + road cams + rated sky photos, held out by day/region; shadow, then switch. doing: shadow from Nov 30 (pipeline/unified.py, in the weekly tuner
  job; first run photos 0.29 vs formula 0.191 held out, webcams 10 days; Dec 8 colour source: the model loses on day-ahead HRRR cloud, 0.033 vs 0.119). Left: truth for fog/snow cover/wind/spot facts;
  switch once better on 2+ sources (~Dec 10+): table as a data file the app reads, gated on the scoring test.
- 3.2 Event models with their own truth: rainbows (Commons 'rainbow' photos), fog (airports), fresh snow (SNODAS),
  aurora (OVATION), wildlife gatherings (eBird counts vs normal). done for rainbow, snow, aurora (Dec 1: rainbow rule 1.8x usual on 447 Commons rainbows; fresh snow 83% caught, 69% confirmed by SNODAS; aurora: Commons too thin, 191 photographer-nights; no score change, reasons labelled modeled with the skill). Wildlife: bird gatherings vs the hotspot's normal (4.1, merged Dec 11), hidden until graded
- 3.3 Night and Wildlife scoring onto measured truth (v1 today). doing (claude/night-33, Dec 1), Night part: pipeline/nightcal.py
  measures how often night skies were clear (airport reports through the dark hours, below 12,000 ft) for each same-day
  forecast low/mid cloud amount, ~88 airports in 11 regions since 2025-03, held out from 2026-03; app/sky.js uses the curve
  in place of the old step only if it beats it on held-out nights (feed nightcal.json live). High cloud stays forecast
  only; darkness (VIIRS) and the moon are physics/model.
  Wildlife half: doing (pipeline/wildscore.py, merged Dec 11): which eBird measure predicts next week's species at a hotspot.
  Dec 8, 43 hotspots (eBird ~4.6 s a request capped the run): species in the last 7 days rank 0.72 / 0.63 (Spearman, two
  anchors) vs the current score 0.53 / 0.42; +-0.1 at this size. Left: grow to ~150 hotspots across runs, then (only if it
  holds) rank the Wildlife filter by recent activity with 'N species reported here this week (eBird, MEASURED)'.

## Phase 4: moments engine + Moments view
- 4.1 Daily per-tile list of the week's moments with chance, confidence and the source that grades it: alignments behind
  peaks/landmarks, above-the-fog sunrises, bird gatherings, rainbow windows, aurora, meteor showers / Milky Way, fresh
  snow then clearing, fall colour and wildflower peaks. partly done (branch claude/moments-engine, Dec 1): job 'moments' (daily, pipeline/moments.py) lists per tile the sun or moon rising/setting behind a skyline peak (from the 10 m horizons), aurora nights (SWPC Kp vs the area's need), meteor-shower peaks and the best Milky Way night, with the clear-sky chance (10-yr airport climatology), confidence and grading source; archived and graded against airport low cloud and observed Kp (feed/moments/grades.json); shown in 'Moments this week'. Local run on 8 tiles: 15 alignments in 5 (Moab: sun behind Mount Waas from Balanced Rock, Castleton Tower from Fiery Furnace), 2 s. Satellite truth Dec 11 (job momsat): GOES cloud at every lower-48 moment, published by source; not mixed into hit rates, as satellite and airports agree only 66% (kappa 0.22) where both exist (DECISIONS). Bird gatherings added Dec 8 (branch claude/bird-moments, pipeline/gatherings.py): eBird counts of 12 congregating species at public hotspots, called when 3x the hotspot's median for that week in the past 5 years, graded by whether later eBird reports from there still had half the count; hidden until graded like the rest. Winter kinds Dec 11 (branch claude/winter-moments, pipeline/winter.py): above-the-fog sunrises (fog model's live regions, a summit or viewpoint 300 m above the airport, mid/high cloud under 70%; graded by the airport's fog report) and fresh snow then clearing (3 cm / 48 h at the summit, stopped, under 30% cloud at a sunrise/sunset; graded by SNODAS and the airport sky); hidden until they pass the show rule. Left: rainbow, fall colour and wildflower peaks as pipeline moments (the app's forecast moments cover rainbows for now); satellite truth with the clear-sky mask (ABI-L2-ACMC) instead of cloud-top height, in case it agrees with airports (on hold); hit rates published per kind (grades.json; Dec 3: alignments 67% of 136, aurora 65% of 287) and the app shows only kinds with 15+ graded and 50%+ seen.
- 4.2 'Moments near you' 7-day timeline in the app; push alerts by area. done (Nov 30: 'Moments this week' under the list on Now at every place, from the planner's own week ranking; confidence by lead time and model agreement; scoring test unchanged, no added layout shift (branch load profile, Washougal and Moab); timeline shown at 4 of 4 test places. push alerts by area done Dec 7 (pipeline/momentpush.py: only kinds the grading shows, 6-36 h ahead, quiet hours, 1 a day per device, opt-in; unit tests pass, scoring test 6/6, load profile unchanged; live delivery not yet seen, as no device has the new opt-in until it ships))

## Phase 5: self-improvement loop
- 5.1 Weekly tuner: refit weights on rolling truth, held-out test, publish as a data file only if better on 2+ sources
  with the scoring test and expectations passing; changelog line; automatic rollback. doing: shadow mode running from Nov 30 (pipeline/tuner.py, weekly; first run: photos gain held out,
  webcams 10 days, no proposal; Dec 8: colour source added, 2+ sources = both truth families). Left: app reads feed/weights.json; publish gated on the scoring test and expect.py;
  leave shadow ~Dec 10 once webcams have 20+ days and forward checks agree.
- 5.2 Calibration on/off per region and model, extended to mid/high cloud and ensembles. doing (claude/calib-auto): leadgrade.py
  fits low and mid cloud per model, region and lead day nightly (even/odd days held out) and switches each on only where
  held-out error falls 1+ point with 200+ test pairs (feed/leadgrade.json `cal`); app/modelpick.js applies mid where on.
  High cloud: no truth (airports see to 12,000 ft). Low cloud: median bins gated on MAE (Eric, Dec 7).
  Merged Nov 30. Dec 3 check: runs inside job=leadgrade, 32 decisions, none on (held-out error never fell 1+ point); the
  live app loads them. The forecast check's low-cloud switch is off in all 4 regions/models. Left: ensembles (2.1 grading
  first); first switch-ons need ~2 weeks of graded events (~Dec 15).
  Dec 6: mid cloud switched on in 12 combinations by erasing mid cloud airports can't see (they report to 12,000 ft);
  mid is now report-only and the app applies none of it.
  Dec 7: median-bin calibration, GFS+ECMWF blend and low-deck chance per region and lead (pipeline/mos.py, held out,
  self-switching); ICON and GEM captured. On for day 1 east and west from the first run; tools/mosexp.py re-runs the test.
  Dec 8: refit on years of history (data/hist, tools/histmos.py) loses to the nightly fit on the same events (history has
  total cloud only, no ECMWF layers), so it stays off; GOES checks high cloud (fair) and mid (weak truth). Left: ensemble gate.
- 5.3 Staleness monitor: re-run or flag jobs whose status is older than expected. done (Nov 30, claude/staleness-weekly-report: pipeline/staleness.py after every GOES run -> feed/staleness.json; scheduler re-starts one stale job a pass; Settings shows the list. Dry run on the Nov 30 data: nothing stale)
- 5.4 Weekly one-page report (accuracy by source, changes, rollbacks): Eric's only review. done (Nov 30, claude/staleness-weekly-report: pipeline/review.py at the end of Monday's weekly run -> feed/review.json; Settings > Weekly review or #review. First real one Dec 7)
- 5.5 One-tap outing rating after each sunrise/sunset (colour + fog) for spots opened or saved that day, sent only on tap through the outcome form, so real outcomes reach the tuner. done (Nov 30: app/rateout.js; checked in a local preview; first real rows to read once Eric logs some)

## Phase 6: UI
- 6.1 Confidence label per pick (lead time, ensemble spread, data depth). done (Dec 7: 'how sure' graded on 3,231 camera
  sunrises/sunsets: when sure the score ranks colour (rho 0.23), when unsure it doesn't (-0.01); the pick raise was dropped
  for golden hour, the ensemble raise waits for leadgrade ens.use)
- 6.2 Scores calibrated so 80+ means what it says (v2 reads low). doing (claude/score-calibration; Dec 6: no rescale, it made 82-86% of windows 80+; measuring vivid colour by score band in imagerate.json first)
- 6.3 Conditions and moments on the map. done (Dec 7: spots already coloured by score for the chosen window; added lower-48 low cloud now from the GOES-18/19 grid (measured, under 90 min old) and moment markers for kinds the moments feed shows (alignments, 55% seen); grid at 4 of 4 test places, markers at 3, no page errors; scoring test 6/6; first list unchanged (branch load profile))
- 6.4 No API keys for users anywhere. done (Dec 11: eBird key form removed Dec 6; the pipeline's key is in and its tiles publish daily)

## Phase 7: user-test fixes (Dec 11-12: 7 testers as users on the live site)
Personas: Gorge landscape, Colorado snow, Florida/Skagit wildlife, Moab night sky, LA-Yosemite-Grand Canyon road trip, Acadia
trip planner, Chicago/NYC first-timer. Caveats: 6 shared one browser profile (saved place/filter overwritten) and all one IP
(Open-Meteo 429s inflated). "Confirmed" = re-checked in a clean Playwright context or in code. Order = priority.
- 7.1 Place change is atomic. setLoc clears and refetches every per-place cache (RBOW, MTN, LOCAL, eBird list, moments),
  every reader ignores data whose key != locKey(), and a forecast from another place never scores (show "busy, retrying").
  Gorge-only cards (mountains at midday, fresh snow on Hood/Adams/St. Helens, alerts-sheet close calls) only near the
  Gorge, or local peaks (SNODAS peak list). Seen by 6 of 7; confirmed: Washougal -> Santa Monica / Bar Harbor without a
  reload still shows Mt. Hood and fresh-snow cards after 25 s, RBOW/MTN keyed to Washougal (app/extras.js, no key check at
  read, line 47 keeps old data on failure). Test: expect.py case "switch place, no Gorge text". DONE Dec 13 (claude/place-atomic): PLACE_DROP / dropStale()
  in app.js run on setLoc and at every redraw (WX, NWS, HZN, MTN, LOCAL, SEA, AIR, RBOW, LIVE inat/ebird/aq, SEVEN, NOW,
  ENS); every loader keeps its answer only if the place is unchanged; setLoc refetches extras, rainbow ring, live, 7Timer.
  Alerts close calls only for reachable spots. Mountains/fresh snow use peaksNear (national list + local starter peaks).
- 7.2 Open-Meteo politeness: one shared back-off after a 429 (60 s on "minutely"), a cap on calls in flight, merged point
  calls, the forwarder not tried in the same second; fewer calls before a place is chosen (~70 on first open); find why
  the forwarder also answers 429 (shared egress) and 400 on ensemble requests. Seen by 5 of 7 (inflated by one IP; the
  1-2 s retry loop is real). done on branch claude/om-polite (Dec 13), waiting to merge: omFetch (app/app.js) holds every
  direct call for 60 s after a 429 (Retry-After if sent; 10 min hourly, 30 min daily limit), at most 4 in flight, identical
  requests share one answer for 60 s, the forwarder once per call and >= 1 s after a failed direct one, forced forecast
  reloads within 700 ms share one request, the two air-quality calls are one; a guest still on the default place gets
  only the forecast and current weather until they pick a place, answer the welcome, touch the page or 30 s pass. The
  forwarder's 400 on ensembles: ensemble-api.open-meteo.com was missing from its allowed hosts (worker/src/index.js);
  it now also passes Open-Meteo's refusal reason on. Measured (tools/omcount.py, fresh Playwright context, first open):
  before 17-22 calls (live 17, this checkout 22), 17-20 of them in the first 10 s, up to 5 in flight; after 15-16,
  3 in the first 10 s, 4 in flight. With every call refused for 60 s: before 64 calls in 2 min (40 in the first 10 s,
  9 in flight), after 17 (5, 4). The ~70 testers saw was the retry storm, not the clean first open.
- 7.3 Missing data looks missing: no "sure", "leave now" or scores without a forecast (flat 43/54/56 on every day seen);
  greyed placeholders; "Current weather unavailable" falls back to the airport report it already quotes; a new place's
  list sorts itself on first load (was lowest first until "tap to re-sort"); nothing re-ranks under the reader without a
  mark; week view and "Moments this week" say why when they can't fill (Acadia stuck on "Checking the week..."). Seen by 6.
  DONE Dec 13 (claude/missing-data): haveWx() gates every score (rows, window chips, day tabs show a greyed "–"), the
  how-sure label and "leave"; the now line falls back to the nearest airport report (OBSNOW, within 40 km, 90 min,
  measured); a list shown before the forecast (placeholders) sorts itself when it arrives (the scores appear in the
  same redraw, so the change is visible); the open "more options" list keeps its order behind the
  re-sort pill; Moments this week says why it can't fill (busy / waiting / N windows left). Not reproduced clean: the
  Acadia stuck case (fills in ~45 s with a forecast); it now says what it is waiting for. Tests: expect.py "Moab with
  the weather service down", tests/test_missing_data.py.
- 7.4 Time-zone safety: the persisted sun-time cache (ss2:dayev) and laDate's offset/base/step caches are keyed by place
  and date, not zone; key them by TZ too. Reported +3 h at Bar Harbor and -3 h at Moab; not reproduced clean (likely
  shared-profile), so hardening plus a test: Eastern place on a Pacific-zone phone. done (Dec 27: cause found: day caches
  keyed by date only reused a Pacific offset after a move; keyed by zone, sun-time store v2, zone set on place change;
  expect.py: Washougal -> Bar Harbor and -> Moab on a Pacific phone vs NOAA sunrise.)
- 7.5 First open and travel: ask where you are (or GPS) instead of opening on Washougal; welcome line names the current
  place (app/forms.js:80 is fixed text); quick picks = recent places + near the current place; zone label when the place's
  zone differs from the phone's; search results labelled by type ("Chicago" showed "South Chicago Township"; two identical
  "New York" rows: city vs state) and no distances before a place is known; an add-to-home-screen hint; Oregon Hikers links only in OR/WA; alerts sheet says
  plainly what works outside the Gorge. Seen by all 7. todo
- 7.6 Honest headlines and explanations: "Why this score" header from the final layers (showed 52 = 52 x 0.86) and the
  sun-path cut under its own name (was "Alerts and closures"); no rainbow call when the sun path is blocked; colour % that
  matches its own text (0% vs "gap in 18% of runs"; "96% odds" next to a 40); "soft light" on high overcast scores (blue
  hour 84, morning 93 under a deck); damped day 5-7 headlines when unsure ("Strong color odds", 100 at 138 h); Chicago
  "Clear now 0%" vs airport SCT/BKN cirrus (show the live layers, and say why when now and the window differ: front
  arriving); the headline follows the active filter (City filter read "waterfalls, forest and birds"); one plain verdict
  per window, internals behind "Why this score". Gorge, road trip, city testers. todo
- 7.7 Spot data: seasonal road closures (Tioga Rd, Glacier Point Rd: NPS status or a hand list) drop or mark spots; types
  (Mather Point typed as a birding hotspot, a cave #1 for a light window, Union Station "out of season"); subtropical
  seasons (Anhinga Trail "out of season" in December) and duplicate spots; boat-only spots (Boca Chita) not given drive
  times; rare birds by true distance, no private locations, no duplicates. partly done (Dec 27: seasonal closures for
  Tioga, Glacier Point, Trail Ridge, North Rim, Going-to-the-Sun, Crater Lake rim, Rainier Sunrise (always-closed windows
  from NPS); boat-only spots off lists (7.10); bird hotspots duplicating a mapped view hidden outside Wildlife (48);
  caves already halved in light windows. Left: Union Station season, subtropical seasons, rare-bird distance/privacy.)
- 7.8 Event rules: wet-sand reflections only at low tide <= ~2 ft (claimed at 4.3 ft); bird-gathering normal from visits
  that reported the species (Samish Flats swans/eagles "usually none": a median over non-reports) before it is graded;
  moments respect the travel range (Rainier snow under a 2 h limit). todo
- 7.9 Night list essentials: darkness class, moon-free window and Milky Way core window per spot, Kp as "visible at your
  latitude?" on the list, not behind "Night sky details". done (Dec 27: each night card shows Bortle and the Milky Way
  core window; the header adds the core window here and aurora likely / possible low north / not at your latitude from
  Kp (estimate); checked live at Little Rock with tools/nightcheck.py. 7.11: the "sure" label no longer runs into the
  next word.)
- 7.10 Ranking checks at national parks: Acadia sunrise top 6 tied at 67 with a birding reason leading, Cadillac #11, Bass
  Harbor Head Light and Jordan Pond missing; re-check in a clean context with the All filter (may be a leftover filter),
  then tie-break on facing and horizon. done (Dec 24: Bear, Baker and Egg Rock lights led as 8-20 min 'drives' (OSRM routes to
  the nearest shore); job boatonly (monthly, OSM islands with no road crossing the shore and no proper road on them) keeps
  boat-only spots off ranked lists, first pass 124 spots on 26 coastal tiles incl. Boca Chita, Dry Tortugas, Channel
  Islands; Acadia sunrise top 3 now Sand Beach, Man O War Waterfall, Echo Lake Beach; expect.py case added, 21/22 pass.
  Ties at the same shown score: fit to the light, then photographers. Cadillac check fails on overcast/rain mornings by
  design. Left: Castle Island (Boston) still flagged; ferry islands with roads not caught.)
- 7.11 Polish: "sureest" / "sureWaterfalls" run-together labels (accessibility), "Clearest sunsets: ... Aug the 2x"
  garbled, moon rise times that disagree on one page, "from ... from", offline "Updated now" without the data's age,
  the "Kp forecast ... reading 'replace'" soft error on every load (fixed Dec 13 with 7.3: SWPC now sends a list of
  objects; the app read only the old header-row format, so the aurora forecast was empty everywhere). todo
- 7.14 Calendar is Gorge-only outside the Northwest: at Acadia (Dec 13, clean context) "Next 45 days" lists Columbia
  eagles, Naches elk, Skagit eagles, "big moon over the Gorge", and the full moon twice (Dec 22 and 23). Seasons and
  wildlife events need a region (or to hide outside it). done (Dec 24: NW wildlife within 200 km of its spots, Gorge guide
  within 400 km, one full moon per cycle on the right day, new moon on the darkest day; tools/calcheck.py at Little Rock,
  Acadia, Washougal. Regional wildlife calendars elsewhere: the eBird key is in (since Dec 11), but the API gives recent sightings, not
  seasons; a seasonal calendar would need a job building month-by-month counts per region from eBird historic checklists.)
- 7.15 State parks tagged as wildlife refuges: OSM nature_reserve made ~1,370 starter spots "refuge / wildlife" (333 state
  parks, 187 forests, Glen Canyon NRA, Padre Island NS), so outside the Wildlife filter they sank below views; found at
  Little Rock (Pinnacle Mountain, Petit Jean, Mount Nebo SPs). Now kind "park" (view first, wildlife second) for state and
  national units (state park/forest, recreation area, national park/monument/seashore, wilderness) unless the
  name says wildlife/refuge/WMA/sanctuary/marsh... (app/seed.js on load; pipeline/seed.py for rebuilds). done (Dec 24:
  Little Rock sunrise now has Pinnacle Mountain SP 3rd and Petit Jean SP 8th, sunset Pinnacle 2nd; Beacon Rock SP up at
  Washougal. Left at Little Rock: Big Dam Bridge and Mount Nebo overlooks still rank low; night list thin, a Hot Springs
  fountain is on it.)
- 7.12 Transit for city users without a car: needs a free source (GTFS feeds are per agency); look before promising. todo
- 7.13 Repeat these user tests on Actions monthly: one fresh Playwright context per persona, paced for one IP, results
  to the weekly review; the fixed bugs above become expect.py cases. todo

## Baseline (Nov 23) to measure against
Formula vs colour: webcams 0.12, rated sky photos 0.09. Spots with measured quality ~19%. Fog (old check) hit 0.09,
false alarms 0.75. Nightly expectations 14/15. Return-visit picks 1.8-2.2 s (phone profile).
