"""Statistics of one client over a period: day by day, per service, per scenario step."""
import json
import time

from . import db as dbm

DAY = 86400


def p95(values):
    values = sorted(v for v in values if v is not None)
    return values[min(len(values) - 1, int(round(0.95 * (len(values) - 1))))] if values else None


def org_stats(store, monitors, days, now=None):
    now = time.time() if now is None else now
    start = now - (now % DAY) - (days - 1) * DAY
    ids = {dbm.check_id(m): m for m in monitors}
    daily = {start + i * DAY: {"checks": 0, "failed": 0, "times": [], "incidents": 0, "down_s": 0.0}
             for i in range(days)}
    per = {cid: {"checks": 0, "failed": 0, "times": []} for cid in ids}
    steps = {}
    if ids:
        marks = ",".join("?" * len(ids))
        rows = store.db.execute(f"SELECT monitor, ts, ok, ms, steps FROM checks WHERE monitor IN ({marks}) AND ts>=? "
                                "ORDER BY ts", (*ids, start))
        for cid, ts, ok, ms, raw_steps in rows:
            d = daily.get(start + int((ts - start) // DAY) * DAY)
            for bucket in (d, per[cid]):
                if bucket is None:
                    continue
                bucket["checks"] += 1
                if ok:
                    bucket["times"].append(ms)
                else:
                    bucket["failed"] += 1
            if raw_steps:
                try:
                    for s in json.loads(raw_steps):
                        key = (cid, s.get("name", "?"))
                        st = steps.setdefault(key, {"times": [], "runs": 0, "failed": 0})
                        st["runs"] += 1
                        if s.get("ok"):
                            st["times"].append(s.get("ms"))
                        else:
                            st["failed"] += 1
                except (ValueError, TypeError, AttributeError):
                    pass
    incidents = [i for i in store.incidents(since=start - 30 * DAY) if i["monitor"] in ids]
    per_incidents = {cid: [] for cid in ids}
    for i in incidents:
        end = i["ended"] or now
        if end < start:
            continue
        per_incidents[i["monitor"]].append(i)
        if i["started"] >= start:
            daily[start + int((i["started"] - start) // DAY) * DAY]["incidents"] += 1
        t = max(i["started"], start)   # downtime cut by day
        while t < end:
            day = start + int((t - start) // DAY) * DAY
            nxt = min(end, day + DAY)
            if day in daily:
                daily[day]["down_s"] += nxt - t
            t = nxt
    closed = [i["ended"] - i["started"] for i in incidents if i["ended"] and i["started"] >= start]

    def summary(b):
        return {"checks": b["checks"], "failed": b["failed"],
                "uptime": round(100 * (b["checks"] - b["failed"]) / b["checks"], 3) if b["checks"] else None,
                "avg_ms": round(sum(b["times"]) / len(b["times"])) if b["times"] else None, "p95_ms": p95(b["times"])}
    total = {"checks": sum(b["checks"] for b in daily.values()), "failed": sum(b["failed"] for b in daily.values()),
             "times": [t for b in daily.values() for t in b["times"]]}
    return {
        "days": days,
        "totals": dict(summary(total), incidents=sum(b["incidents"] for b in daily.values()),
                       downtime_s=round(sum(b["down_s"] for b in daily.values())),
                       mttr_s=round(sum(closed) / len(closed)) if closed else None),
        "daily": [dict(summary(b), day=day, incidents=b["incidents"], downtime_s=round(b["down_s"]))
                  for day, b in sorted(daily.items())],
        "monitors": [dict(summary(per[cid]), id=m["id"], name=m["name"], type=m["type"],
                          incidents=len(per_incidents[cid]),
                          downtime_s=round(sum(min(i["ended"] or now, now) - max(i["started"], start)
                                               for i in per_incidents[cid])))
                     for cid, m in ids.items()],
        "steps": [{"monitor_id": ids[cid]["id"], "monitor": ids[cid]["name"], "step": name, "runs": s["runs"],
                   "failed": s["failed"], "avg_ms": round(sum(s["times"]) / len(s["times"])) if s["times"] else None,
                   "p95_ms": p95(s["times"])}
                  for (cid, name), s in steps.items()],
    }
