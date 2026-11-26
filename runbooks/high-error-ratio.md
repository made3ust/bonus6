# Runbook: HighErrorRatio

**Fires when** more than 5 % of the requests of one service (`job`) answer 5xx for 5 minutes,
and the service has real traffic (> 0.2 req/s). Severity: **page**.

It replaces the old `ErrorsDetected` (`rate(5xx) > 0`) that fired on every single random 500.

## 1. Which route, which status?

```promql
sum by (job, route, status) (rate(http_requests_total{status=~"5.."}[5m]))
```

- `shop` 502 on `/api/checkout` → shop is only the messenger, look at `payments`.
- `payments` 500 on `/api/pay` → payments itself.
- `shop` 500 on `/api/search` above 5 % → search itself (normal background is ~0.5 %).

## 2. What do the failing requests have in common?

```logql
{service="payments"} | json | level="ERROR" | msg != "request"
sum by (card) (count_over_time({service="payments"} | json | status >= 500 [10m]))
{service="shop"} | json | status >= 500 | line_format "{{.request_id}} {{.path}} {{.status}} {{.upstream_status}}{{.upstream_error}}"
```

Follow one request across both services: `{service=~"shop|payments"} |= "<request_id>"`.

## 3. Mitigate

- Recent deploy (`changes(process_start_time_seconds[1h]) > 0`) → roll back.
- Otherwise escalate to the owning team with the queries above.
