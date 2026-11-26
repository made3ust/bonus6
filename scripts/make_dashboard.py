import json, sys
P = {"type": "prometheus", "uid": "prometheus"}
L = {"type": "loki", "uid": "loki"}
def ts(id, title, x, y, w, h, targets, unit, extra=None, desc=""):
    d = {"id": id, "type": "timeseries", "title": title, "description": desc, "datasource": P,
         "gridPos": {"x": x, "y": y, "w": w, "h": h},
         "fieldConfig": {"defaults": {"unit": unit, "min": 0,
                                      "custom": {"lineWidth": 2, "fillOpacity": 10, "axisSoftMin": 0}},
                         "overrides": []},
         "options": {"legend": {"displayMode": "table", "placement": "bottom", "calcs": ["lastNotNull", "max"]},
                     "tooltip": {"mode": "multi"}},
         "targets": [dict(t, datasource=P, refId=chr(65 + i)) for i, t in enumerate(targets)]}
    if extra: d["fieldConfig"]["defaults"].update(extra)
    return d
panels = [
  {"id": 100, "type": "row", "title": "Users: is the shop healthy? (RED)", "collapsed": False,
   "gridPos": {"x": 0, "y": 0, "w": 24, "h": 1}, "panels": []},
  ts(1, "Rate by service / route", 0, 1, 8, 9,
     [{"expr": 'sum by (job, route) (rate(http_requests_total{route!="/metrics"}[1m]))', "legendFormat": "{{job}} {{route}}"}],
     "reqps", desc="Requests per second per service and route."),
  ts(2, "5xx ratio by service", 8, 1, 8, 9,
     [{"expr": 'sum by (job) (rate(http_requests_total{status=~"5.."}[5m])) / sum by (job) (rate(http_requests_total[5m]))', "legendFormat": "{{job}}"}],
     "percentunit", {"thresholds": {"mode": "absolute", "steps": [{"color": "green", "value": None}, {"color": "red", "value": 0.05}]},
                     "custom": {"lineWidth": 2, "fillOpacity": 10, "axisSoftMin": 0, "thresholdsStyle": {"mode": "line+area"}}},
     desc="Share of 5xx answers per service. HighErrorRatio fires above 5 % for 5 minutes."),
  ts(3, "p95 latency by route", 16, 1, 8, 9,
     [{"expr": 'histogram_quantile(0.95, sum by (job, route, le) (rate(http_request_duration_seconds_bucket[5m])))', "legendFormat": "p95 {{job}} {{route}}"},
      {"expr": 'histogram_quantile(0.50, sum by (job, route, le) (rate(http_request_duration_seconds_bucket{route="/api/search"}[5m])))', "legendFormat": "p50 {{job}} {{route}}"}],
     "s", desc="95th percentile per route; p50 of search for comparison."),
  {"id": 101, "type": "row", "title": "On-call: SLO and what the logs say", "collapsed": False,
   "gridPos": {"x": 0, "y": 10, "w": 24, "h": 1}, "panels": []},
  ts(4, "Checkout error budget: burn rate", 0, 11, 12, 10,
     [{"expr": "slo:checkout_burn_rate:rate5m", "legendFormat": "burn rate 5m"},
      {"expr": "slo:checkout_burn_rate:rate30m", "legendFormat": "burn rate 30m"},
      {"expr": "slo:checkout_burn_rate:rate1h", "legendFormat": "burn rate 1h"},
      {"expr": "slo:checkout_burn_rate:rate6h", "legendFormat": "burn rate 6h"}],
     "none", {"decimals": 1, "thresholds": {"mode": "absolute", "steps": [
         {"color": "transparent", "value": None}, {"color": "orange", "value": 6}, {"color": "red", "value": 14.4}]},
              "custom": {"lineWidth": 2, "fillOpacity": 0, "axisSoftMin": 0, "thresholdsStyle": {"mode": "line+area"}}},
     desc="Burn rate = checkout error ratio / 0.005. Orange line 6x = slow burn (ticket), red line 14.4x = fast burn (page)."),
  {"id": 5, "type": "logs", "title": "Errors in logs (shop + payments)", "datasource": L,
   "gridPos": {"x": 12, "y": 11, "w": 12, "h": 10},
   "options": {"showTime": True, "wrapLogMessage": True, "sortOrder": "Descending", "enableLogDetails": True},
   "targets": [{"expr": '{service=~"shop|payments"} | json | level="ERROR"', "refId": "A", "datasource": L}]},
  {"id": 6, "type": "stat", "title": "Checkout availability (1h)", "datasource": P,
   "gridPos": {"x": 0, "y": 21, "w": 6, "h": 5},
   "fieldConfig": {"defaults": {"unit": "percentunit", "decimals": 2, "min": 0, "max": 1,
       "thresholds": {"mode": "absolute", "steps": [{"color": "red", "value": None}, {"color": "green", "value": 0.995}]}}, "overrides": []},
   "options": {"reduceOptions": {"calcs": ["lastNotNull"]}, "colorMode": "background"},
   "targets": [{"expr": "1 - slo:checkout_error_ratio:rate1h", "refId": "A", "datasource": P}]},
  ts(7, "5xx per service / route / status", 6, 21, 18, 5,
     [{"expr": 'sum by (job, route, status) (rate(http_requests_total{status=~"5.."}[5m]))', "legendFormat": "{{job}} {{route}} {{status}}"}],
     "reqps"),
]
dash = {"uid": "shoplab-red", "title": "ShopLab \u2014 RED", "tags": ["lab14"], "timezone": "utc",
        "schemaVersion": 39, "version": 1, "editable": True, "refresh": "10s",
        "time": {"from": "now-1h", "to": "now"}, "panels": panels, "templating": {"list": []},
        "annotations": {"list": []}}
json.dump(dash, open(sys.argv[1], "w", encoding="utf-8"), indent=2, ensure_ascii=True)
