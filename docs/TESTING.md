# Testing

All of these run on GitHub Actions against the live site. Run one with
`gh api -X POST repos/estaugaa/shotspots/actions/workflows/<file>/dispatches -f ref=main [-f 'inputs[script]=...']`.

| What | How | When |
|---|---|---|
| Consistency (pins, offline cache list) | `pytest tests/test_consistency.py` | every app push, nightly |
| Unit tests (terrain horizon, GOES projection, verification maths, consistency) | `pytest tests/` (tests.yml) | every push touching pipeline/, tests/, config/, requirements |
| Bird gatherings: normal from past visits, 3x rule, history cached, stayed/gone grading (eBird stubbed) | `pytest tests/test_gatherings.py`; live calls: diag.yml script=tools/ebirdprobe.py -> diag-ebirdprobe | on change |
| Moments satellite truth: sun altitude, nearest scan, agreement gate (pairs, %, kappa), satellite only where no airport and only while it agrees | `pytest tests/test_momsat.py`; live: job=momsat, sat_agreement in feed/moments/grades.json | on change |
| Winter moments: sunrise/sunset finder, fog vantage rule (live region, threshold, 300 m, 30 km), snow-then-clear rule, per-tile cap, fog-log and SNODAS grading | `pytest tests/test_winter.py` | on change |
| Scoring, repeatable: app/ code ranks 6 situations on frozen feeds + forecast at a fixed clock, must match `tests/score/expected.json` | `tools/scoretest.py` (scoretest.yml: mode check / update / capture) | every app push, blocks publishing |
| JavaScript unit tests (safeUrl) | `node tests/js/*.test.js` | every app push (app-publish) |
| Daily ops watcher (cloud routine, claude.ai/code/routines): workflow health, feed freshness, soft errors, publish gate, diag outputs; mechanical fixes on ops/ branches only | report on branch `diag-ops` (ops.md) | daily 6:30 AM PT |
| Fog rules vs airport reports at sunrise (the app's rule and variants, same-day and day-ahead) | `python tools/fogrule.py` (light: Open-Meteo previous runs + data/archive/obs, data/fc_archive.json, data/fc_archive_eve.json) -> ux/fogrule.txt | by hand, before changing the fog rule |
| How-sure label vs camera colour: does "sure" mean the score ranks real colour better, per rule (spread, pick, app), day bootstrap | `tools/suregrade.py` (local, or diag.yml) on data/archive/leadfc + camtruth | after changes to app/sure.js, and monthly as days accumulate |
| Load profile on a phone-like connection (slow 4G, CPU x4): what loads when, whether the picks list changes or is pushed (which card grew and what text it gained, or which element above it), what each layout shift moved, CPU hotspots | `tools/loadprofile.py` (loadprofile.yml) -> branch `diag-loadprofile` | after every app publish that deployed (the report names the live build) |
| Load profile of a branch before merging (this checkout's app/ + data-branch feed/, Washougal and Moab; no service worker locally) and the moments timeline text at 4 places | loadprofile-branch.yml (`tools/loadprofile.py --local`, `tools/momprobe.py`) -> branch `diag-lp-<branch>` | every branch push that changes app/ |
| Regression checks (forecast loads, nothing past the travel limit, no Washougal text elsewhere) | `tools/regress.py` | nightly (regress.yml) |
| Expectations: pass/fail on real situations (incl. a place switch in the page: no per-place cache keyed to the old place, no Gorge text; and the weather service refusing everything: placeholders, no scores) | `tools/expect.py` | nightly; history in `data/test_history.jsonl` |
| 30 situation walkthroughs (full list text) | diag.yml `tools/diag.py [numbers]` -> branch `diag-out`, `scenarios.txt` | after ranking changes |
| Old vs new scoring, same forecast | diag.yml `tools/scorecmp.py` -> branch `diag-scorecmp` | after scoring changes |
| Seasonal planner (this checkout's app/ with the data branch's feed/, spots at Moab, Yosemite, Acadia, Smokies) | season-check.yml on any branch push touching it (or diag.yml `tools/seasonprobe.py`) -> branch `diag-seasonprobe` | after planner changes |
| Why a spot ranks where it does | diag.yml `tools/whyprobe.py <place words>` -> branch `diag-whyprobe` | debugging |
| Smoke (site up, page doesn't jump while loading) | smoke.yml | every 30 min |
| Webcam truth: real sunrise/sunset colour vs the sky formula | camtruth.yml (after every GOES run) -> feed/camtruth.json | continuous |
| Night clear-sky calibration (clear reports, dark-hours window, monotone curve, held-out score) | `pytest tests/test_nightcal.py` | with the unit tests |
| Satellite nowcast (motion, upstream sampling, airport grade, no double counting) | `pytest tests/test_nowcast.py` | with the unit tests |
| Fog model (labels in the dawn window, features, ETS, the live gate) | `pytest tests/test_fognat.py` | with the unit tests |
| Sky climatology aggregation (report nearest sunrise/sunset, week of year, sky classes) | `pytest tests/test_climonat.py` | with the unit tests |
| Forecast vs reality (cloud at sunrise/sunset, nationwide) | job=skill -> feed/calib.json `skill` | daily |
| Forecasts 1-3 days ahead by model and region (low/mid cloud MAE, rain Brier, fog hits, webcam grey/warm rho) and model picks | job=leadgrade -> feed/leadgrade.json (`grades`, `tests`, `pick`, `cal` on/off with held-out error); tests/test_leadgrade.py | daily |
| Forecast post-processing (models, blend, mean vs median bins, MOS; low-deck Brier) held out by day, per region and lead | `python tools/mosexp.py [days]` or diag.yml script=mosexp.py -> ux/mosexp.txt; nightly gate in feed/leadgrade.json `mos`; tests/test_leadgrade.py | weekly, and before changing the gate |
| History vs the nightly fit (years vs 7 days held out by time; same nightly events; HRRR mid/high vs GOES) | `python tools/histmos.py` (needs data/hist) or diag.yml script=histmos.py -> ux/histmos.txt | when data/hist grows, before training on it |
| What a model pick changes: live site ranked as served vs with the pick forced, top 5 per window | `python tools/pickab.py [east|west] [model]` -> ux/pickab.txt | before and after a pick fires |
| Ensemble chance of colour vs webcam warm sky, next to the app's sky score on the same events (`ens`: rho overall and per camera, by lead; `use`) | job=leadgrade -> feed/leadgrade.json `ens`; tests/test_ensemble.py | daily |
| Prediction log: live site ranks the next sunrise/sunset for 8 places (top 20, layers, sky inputs), and the sky model at ~540 webcams | `tools/scoretest.py --live` -> data/archive/predictions, predcams | nightly (regress.yml) |
| Predictions vs truth (webcam colour, airport low cloud and fog; Spearman, spot and night level; webcam points by camera, event, lead time) | diag.yml `tools/predeval.py [days]` -> branch `diag-predeval` | weekly, once windows are over |
| Canvas curve per truth source (ridge, road, photos; also with GOES-measured and HRRR day-ahead cloud from data/hist, and photos by season), held out by day | `python tools/canvascheck.py` (needs data/ from the data branch) | before changing canvasFloor |
| Open-Meteo politeness: back-off after 429 (Retry-After, minutely/hourly/daily), 4 in flight, shared identical requests, forwarder timing, first-open gate | `node tests/js/omfetch.test.js` | every app push (app-publish, scoretest) |
| Open-Meteo calls on first open, fresh context (by host and kind, in flight, 429s; `--429=N` refuses every call for N s) | `python tools/omcount.py [--local] [--s=N] [--429=N] [--v]` | after changing anything that calls Open-Meteo |
| Unified sky model (features, beats the formula only where the truth isn't the formula, thin sources not judged) | `pytest tests/test_unified.py` | with the unit tests |
| Weekly tuner (weights from app.js, held-out fit recovers known weights, 2+ sources rule as truth families (two photo sets count once, a losing member blocks), colour set reader, forward check) | `pytest tests/test_tuner.py` | with the unit tests |
| Moment pushes by area (only graded kinds, lead window, reach, own tile for sky moments, home skip, quiet hours, 1 a day, opt-in, no repeats) | `pytest tests/test_momentpush.py` | every pipeline push |
| Archive (append, de-dup, monthly files, readers' windows, old-file migration) | `pytest tests/test_archive.py` | every pipeline push |
| Staleness monitor (age rules, failing, repeated skipped errors counted once a run) and weekly review page | `pytest tests/test_staleness_review.py`; live: feed/staleness.json, feed/review.json | every pipeline push; review weekly |
| Event rules vs their own truth: rainbow vs Commons rainbow photos (ERA5), fresh snow vs SNODAS, aurora vs Commons night-sky photos and GFZ Kp | event-check.yml on branch pushes touching tools/rainbowtruth.py, snowtruth.py, auroratruth.py -> branch `diag-eventcheck` | after changing an event rule |
| Training set #4 join (rated sky photos x nearest airport's day-ahead forecasts, HRRR, GOES; same local date + event) | `pytest tests/test_colourhist.py`; live: data/hist/colour/summary.json | every pipeline push |
| Starter-spot cleaning (control towers, park rides, borrowed Wikidata fame; clean() in place and idempotent) | `pytest tests/test_seedclean.py` | every pipeline push |
| Horizons for photographed spots (deepnat keeps cards, skips hotspots, doesn't retry no-data spots) and light tiles | `pytest tests/test_horizons_tiles.py` | every pipeline push |
| Moments engine (Kp need by latitude, summit on the skyline, steady crossings, grading against airport cloud and Kp) | `pytest tests/test_moments.py` | every pipeline push |

Weights: open the app with `#tune` for sliders (this device only; Reset restores defaults).
Score math: open the app with `#math` at the end of the URL to show the breakdown on every card (again to hide it).
Each spot page has a "Why this score" section.

Rules
- When a bug is fixed, add an expectation for it in `tools/expect.py`.
- Expectations are deliberately loose ("one of these in the top 3") so weather alone doesn't fail them.
- After an intended scoring change the scoring test fails and shows what moved: run scoretest.yml mode=update to accept (it publishes too); mode=capture refreshes the frozen data. On a branch, a commit message containing [scoretest:update] or [scoretest:capture] does the same and saves to that branch.
- Judge ranking changes on the same forecast (scorecmp), not on runs from different days.

## Latest results
- 2026-12-07: moments misses analysed on the data branch archive (scratch miss.py): alignments 55% of 470, all misses cloud; with a 70% day-ahead cloud filter 68% (174 dropped, 33% of those clear); aurora Kp reached 16% at margin 0, 66% at +1, ~100% at +2. Local run of rules v3 on 6 tiles: 3 alignments and 3 Geminids rows survive the cloud check (Pacific Northwest dropped as overcast). Tests: rules-version grading, cloud check incl. moments past the forecast.
- 2026-12-08: canvas curve with satellite cloud (tools/canvascheck.py): ridge cameras + GOES prefer a flat curve (held out 0.343 vs 0.081), rated photos + GOES over 445 days don't beat the current 0.32 held out (0.189 vs 0.204); no change (DECISIONS).
- 2026-12-06: data depth of the week's top 10s on the live site (Playwright, dataDepth per pick): one-part picks Washougal 20/70, Denver 28/75, Bend 11/54, Moab 3/38, Acadia 0/19; every one of them a starter view spot without a horizon card (fixed as deepnat runs). With road times for the week's picks and for starter spots at home: Washougal routed picks 33/70 -> 53/58, one-part 20 -> 2; Denver routed 28/77 -> 52/63, one-part 26 -> 6. Scoring test 6/6.
- 2026-12-03: moments grading re-run locally on the data branch's archive (Dec 1-3): align 67% seen of 136 graded (332 without an airport within 60 km), aurora 65% of 287 (was 0 graded: Alaska not covered). Northern Minnesota Kp 5 call for Dec 4 03 UTC dropped by the cloud check (100% forecast). Tests: show rule, night grading at the hour, cloud check.
- 2026-12-01: moments engine run locally on 8 tiles (Gorge, Rainier, Moab, Grand Canyon, Denver): 15 alignments in 5 of them, all with plausible geometry (e.g. December sunrise at 121.5 deg behind Mount Waas from Balanced Rock); first version listed grazing rise/set pairs minutes apart and the same alignment 5-7 days running (fixed, test added). In the live app with the tiles served: rows appear under 'Moments this week' at Moab, Grand Canyon and Washougal, no page errors.
- 2026-11-30: light tiles on the live site (tiles built from that day's light.json, served in place): 0 differences from the whole file and identical top 10s for Washougal, Moab and Cannon Beach; opening a far spot loads its tile. Washougal fetched 9 tiles, 756 KB (one of them for the opened far spot), instead of 1.38 MB. Note: the spot page's light/forecast box can be missing on the first open (also with the live code); calling it again shows it.
- 2026-11-24: seedclean ran on Actions (data/seedclean.json: 32 towers and rides dropped, 795 lose fame). whyprobe on the live site: Denver sunset (90 min) top 6 are bridges, passes and a lake plus a fire training tower (#6, now a rule); no control tower in SPOTS; Hood River sunrise led by Bridge of the Gods, the hatchery #39. Same forecast, live site with the hrrrId change served in place: Cannon Beach sunset Haystack Rock #1 61 vs Ecola 49 (was 61 vs Seaside 56), sunrise Tillamook Rock Light #1 -> #7; Moab and Denver unchanged (no hand-spot model rows), Washougal and Hood River seed spots now take the model too (257 and 109 borrow).
- 2026-11-23: scoring test stable: 6 runs per case agree on current main (scoretest-stress, run 45269821758), and every scoretest run since Nov 19 passed. The Nov 17-19 "unstable" failures (far Mt St Helens spots 2 points apart) came from late data: drive times and forecasts replayed by exact URL (now per point), HRRR/calibration applied only if something else redrew (now redraws when it lands), summit-cloud not refetched for peaks from late tiles (now refetched), and too short a settle wait. app-publish's one retry could hide a flake, so a retry now posts a warning and diag-publish keeps `history.txt` (one line per check: first try / RETRIED).
- 2026-11-23: starter-spot rules measured on all 75,346 seed spots (data branch tiles + Wikidata): see DECISIONS. Same forecast, live site with the clean applied in the page: Denver sunset (60 min) top 8 all views (was Elitch ride tower #1, a control tower #3); Hood River unchanged (hatchery #31, falls and viewpoints lead).
- 2026-11-19 (night): 10 walkthroughs (Washougal, Cannon Beach, Moab, Boise, Jackson, New York, Miami, Acadia, Smokies, Sedona). Found: depth.js error on load (fixed), Jenny Lake leading Jackson with Teton Park Road closed (fixed), Haystack Rock and Hug Point ranked below an unknown waterfall at Cannon Beach because hand-researched spots' quality is Commons-only (open).
- 2026-11-17 (early): expectations 13/13, smoke test passing on both browsers, full redraw 2.1 s (was 7.7 s).
- 2026-11-16 (evening): expectations 12/12. Top picks now lead with views everywhere tested: Grand Canyon (Mather, Yaki, Powell, Hopi), Smokies (Le Conte, Newfound Gap), Moab (arches), Badlands (overlooks), Washougal (Willamette Falls, fall-colour streets, Multnomah).
- 2026-11-16: 30 situations, hand-scored average about 7.3/10 (from 6.3 on 11-15). Weak: Zion in rain, Cannon Beach (cloud on the sunset path), Bend (low cloud east).
