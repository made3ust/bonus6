# Runbook: CheckoutErrorBudgetFastBurn / CheckoutErrorBudgetSlowBurn

**SLO:** 99.5 % of `POST /api/checkout` requests succeed (non-5xx), over 30 days.
**Error budget:** 0.5 % of checkouts = 216 minutes of full outage per 30 days.

| Alert | Condition | Severity | Meaning |
|---|---|---|---|
| `CheckoutErrorBudgetFastBurn` | burn rate > 14.4 over 1h **and** 5m | page | 2 % of the monthly budget burned in 1 h; at this speed the budget is gone in ~2 days |
| `CheckoutErrorBudgetSlowBurn` | burn rate > 6 over 6h **and** 30m | ticket | 5 % of the budget burned in 6 h; budget gone in ~5 days |

## 1. Confirm (2 min)

```promql
slo:checkout_burn_rate:rate5m          # now
slo:checkout_burn_rate:rate1h          # last hour
sum by (job, route, status) (rate(http_requests_total{status=~"5.."}[5m]))
```

- Only `shop /api/checkout 502` → the problem is downstream (payments).
- `payments /api/pay 500` as well → payments itself fails.
- `up{job="payments"} == 0` → see [target-down.md](target-down.md) (checkout alerts are inhibited then).

## 2. What changed?

```promql
changes(process_start_time_seconds{job="payments"}[1h])   # restart / deploy?
```
```logql
{service="payments"} | json | level="ERROR" | msg != "request"
sum by (version, card) (count_over_time({service="payments"} | json | status >= 500 [10m]))
```

## 3. Mitigate first, debug later

- A deploy in the last hour → **roll back**: `docker compose up -d payments` (default version 1.0.0).
- Payments unreachable → `docker compose ps payments`, `docker compose start payments`.
- Check that `slo:checkout_error_ratio:rate5m` drops to 0 within 5 minutes.

## 4. After

- Note the start/end time and `increase(http_requests_total{job="shop",route="/api/checkout",status=~"5.."}[<duration>])` for the postmortem.
- Open a postmortem if more than 5 % of the budget was burned.
