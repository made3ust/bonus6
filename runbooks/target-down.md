# Runbook: TargetDown

**Fires when** Prometheus cannot scrape a service for 30 s (`up == 0`). Severity: **page**.
While `TargetDown{job="payments"}` fires, `CheckoutErrorBudget*` and `HighErrorRatio` are
**inhibited** in Alertmanager: they are symptoms of the same outage.

## Check

```bash
docker compose ps
docker compose logs --tail 50 payments
```
```promql
up
changes(process_start_time_seconds{job="payments"}[1h])
```
```logql
{service="shop"} | json | upstream_error != ""      # "payments unreachable" from the shop side
```

## Mitigate

```bash
docker compose start payments      # or: docker compose up -d payments
```

Wait for `up{job="payments"} == 1`, then check that the checkout error ratio drops back
(`slo:checkout_error_ratio:rate5m`).
