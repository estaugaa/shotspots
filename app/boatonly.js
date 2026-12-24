/* Boat-only spots (MEASURED, OpenStreetMap; feed/boatonly.json, pipeline/boatonly.py): a starter spot on an island with
   no drivable road. Road times route to the nearest mainland road, so Baker Island Light and Egg Rock Light read as
   8-20 min drives and led Acadia's sunrise list (Dec 23); testers saw the same at Boca Chita. Kept off the ranked lists
   (they still show on the map and the spot page, halved and said plainly: the drive shown is to the nearest shore).
   Halving alone was not enough: on a storm-surf morning they still led at 20-25. Roadmap 7.10. */
"use strict";
const _fitPT = fitFor;
function boatOnly(s) { const f = fd("boatonly"); return f && f.spots ? f.spots[s.id] || null : null; }
fitFor = function (s, w) {
  const f = _fitPT(s, w), isl = f && boatOnly(s);
  if (!isl) return f;
  return { ...f, n: Math.round(f.n * 0.5), why: [...(f.why || []), `on ${isl}, which has no road: boat access, or a distant view from shore (the drive shown is to the nearest shore; OpenStreetMap, measured)`] };
};
const _rankBoat = rankFor;
rankFor = function (w, filter) { return _rankBoat(w, s => !boatOnly(s) && (!filter || filter(s))); };
