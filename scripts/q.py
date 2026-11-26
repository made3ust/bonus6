"""Tiny query helper.
  python q.py prom '<promql>' [time]            instant query
  python q.py loki '<logql>' [minutes] [limit]  log lines (or metric query) over the last N minutes
"""
import json, sys, time, urllib.parse, urllib.request
from datetime import datetime, timezone


def get(url, params):
    with urllib.request.urlopen(url + "?" + urllib.parse.urlencode(params), timeout=60) as r:
        return json.load(r)


def fmt_metric(m):
    return "{" + ", ".join(f'{k}="{v}"' for k, v in sorted(m.items())) + "}" if m else "{}"


def prom(q, t=None):
    p = {"query": q}
    if t: p["time"] = t
    d = get("http://localhost:9090/api/v1/query", p)
    if d["status"] != "success":
        print(d); return
    res = d["data"]["result"]
    if not res: print("(empty result)")
    for r in res:
        v = r["value"][1]
        try: v = f"{float(v):.4g}"
        except ValueError: pass
        print(f"{fmt_metric(r['metric'])}  {v}")


def loki(q, minutes=15, limit=20):
    end = time.time_ns(); start = end - int(minutes) * 60 * 10**9
    d = get("http://localhost:3100/loki/api/v1/query_range",
            {"query": q, "start": start, "end": end, "limit": limit, "direction": "backward",
             "step": "60s"})
    data = d["data"]
    if data["resultType"] == "streams":
        lines = []
        for s in data["result"]:
            for ts, line in s["values"]:
                lines.append((int(ts), line))
        lines.sort(reverse=True)
        for ts, line in lines[:int(limit)]:
            t = datetime.fromtimestamp(ts / 1e9, timezone.utc).strftime("%H:%M:%S")
            print(t, line)
        if not lines: print("(no lines)")
    else:  # matrix: print last value per series
        for s in data["result"]:
            last = s["values"][-1]
            tot = sum(float(v) for _, v in s["values"])
            print(f"{fmt_metric(s['metric'])}  last={float(last[1]):.4g}")
        if not data["result"]: print("(empty result)")


if __name__ == "__main__":
    kind, q, *rest = sys.argv[1:]
    print(f"# {kind}: {q}")
    (prom if kind == "prom" else loki)(q, *rest)
