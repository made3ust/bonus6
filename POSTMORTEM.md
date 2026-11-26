# Postmortem: checkout failures after payments 1.1.0 and a 2-minute payments outage

Date of incident: 2026-11-24, 17:58 to 18:20 UTC. Status: resolved. Format: blameless.
Reproduced on the ShopLab stack as the lab's Final Challenge (Variant A).

## Summary

Payments 1.1.0 was deployed at 17:58 and rejected every UnionPay payment with
`currency KZT not supported by the new unionpay client`, so about 9 % of all checkouts failed with
a 502. At 18:13 the payments service stopped for two minutes, and every checkout in that time
failed after hanging for about 4 seconds. Rolling back to 1.0.0 at 18:20 ended the incident:
**158 checkouts failed in 22 minutes, about 1.1 % of the 30-day error budget**.

## Impact

```promql
# failed and total checkouts, 17:58:13 to 18:30:13
sum by (status) (increase(http_requests_total{job="shop",route="/api/checkout"}[32m]))   @ 2026-11-24T18:30:13Z
```

```
{status="200"}  1569
{status="502"}  158.4
```

The shop's own container log for the same window agrees: 1742 checkouts, 158 failed.

| | |
|---|---|
| Failed checkouts | **158** of ~1730 (9.2 %) |
| Rejected UnionPay payments (payments 1.1.0 answered 500) | 130 |
| "payments unreachable" (no answer from payments) | 28: 26 during the outage, 1 at the deploy, 1 at the rollback |
| Duration of user impact | 17:58:17 to 18:20:27, **22 min 10 s** |
| Who was affected | every UnionPay customer for 22 min; every customer for 2 min (18:13:20 to 18:15:22) |
| Latency during the outage | each failed checkout took ~4 s (p95 of checkout 3.97 s instead of 97 ms) |

Error budget (SLO 99.5 % of checkouts over 30 days):

```
checkout traffic before the deploy: sum(rate(http_requests_total{job="shop",route="/api/checkout"}[30m])) @ 17:58 = 1.119 req/s
checkouts in 30 days  = 1.119 × 2 592 000 s       ≈ 2 900 000
error budget          = 0.5 % of that              ≈ 14 500 failed checkouts  (= 216 min of full outage)
this incident         = 158 / 14 500               ≈ 1.1 % of the budget      (= 2.4 min of full outage)
```

The same release had already run from 17:18 to 17:53 during the SLO test (Task 2 of the lab),
so the bug burned budget twice on the same day.

![dashboard 17:50 to 18:30](screenshots/final-dashboard.png)

## Timeline (UTC)

| Time | Event | Evidence |
|---|---|---|
| 17:53:07 | Previous test of 1.1.0 rolled back; 1h burn rate still 11.7 | `slo:checkout_burn_rate:rate1h` @ 17:58 = 11.7 |
| **17:58:13** | **Deploy payments 1.1.0** | `docker compose` timeline; `changes(process_start_time_seconds{job="payments"}[40m])` @ 18:30 = 4 (rollback 17:53, deploy 17:58, start 18:15, rollback 18:20) |
| 17:58:17 | **First error**: a checkout gets `No address associated with hostname` while the payments container is replaced | LogQL `{service="shop"} \| json \| status=502`, first line 17:58:17.096 |
| 17:58:46 | First rejected UnionPay payment (shop 502, `upstream_status: 500`) | shop log; the same error in Loki earlier that day: `{service="payments"} \| json \| level="ERROR" \| msg != "request"` |
| 18:05 | 5m burn rate 20.5, no alert yet | `slo:checkout_burn_rate:rate5m` @ 18:05 = 20.5 |
| **18:06:16** | **First alert, and the first useful one**: `/pager HighErrorRatio {job="payments"}`, "payments: 8.902% of requests fail with 5xx" | `docker compose logs -t webhook`; `ALERTS` @ 18:12 |
| 18:08:33 | `/pager CheckoutErrorBudgetFastBurn`, "14.7x too fast (1h window)" | webhook log |
| **18:13:16** | **Payments stops** (outage begins); checkouts drop from ~63/min to 12/min, all fail | timeline; shop log: 33 checkouts at 18:13, 12 at 18:14 |
| 18:14:23 | `/pager TargetDown payments` | webhook log; Alertmanager shows HighErrorRatio, FastBurn and SlowBurn as **suppressed** (inhibited by TargetDown) |
| **18:15:19** | **Payments starts again** (still 1.1.0); last "unreachable" at 18:15:21.7 | timeline; shop log |
| 18:19:23 | `/pager [RESOLVED] TargetDown` | webhook log |
| **18:20:23** | **Rollback to 1.0.0** | timeline; `changes(process_start_time_seconds...)` |
| 18:20:26.8 | Last failed checkout (one more "unreachable" during the restart) | shop log |
| 18:23:33 | `/pager [RESOLVED] CheckoutErrorBudgetFastBurn` | webhook log |
| 18:25 | **Resolved**: 5m burn rate 1.8, `HighErrorRatio` no longer firing; `CheckoutErrorBudgetSlowBurn` (ticket) still firing on its 6h window, as designed | `ALERTS{alertstate="firing"}` @ 18:25 |

Webhook output for the incident (`docker compose logs -t webhook`):

```
17:56:37 /pager [RESOLVED] HighErrorRatio {'job': 'payments', 'severity': 'page'} :: payments: 5.146% of requests fail with 5xx (threshold 5 % for 5m)
18:06:16 /pager [FIRING]   HighErrorRatio {'job': 'payments', 'severity': 'page'} :: payments: 8.902% of requests fail with 5xx (threshold 5 % for 5m)
18:08:33 /pager [FIRING]   CheckoutErrorBudgetFastBurn {'job': 'shop', 'severity': 'page', 'slo': 'checkout-availability'} :: Checkout burns its error budget 14.7x too fast (1h window, threshold 14.4x): budget gone in < 2 days
18:14:23 /pager [FIRING]   TargetDown {'instance': 'payments:8000', 'job': 'payments', 'severity': 'page'} :: payments is down: Prometheus cannot scrape payments:8000 for 30s
18:19:23 /pager [RESOLVED] TargetDown {'instance': 'payments:8000', 'job': 'payments', 'severity': 'page'} :: payments is down: Prometheus cannot scrape payments:8000 for 30s
18:23:33 /pager [RESOLVED] CheckoutErrorBudgetFastBurn {'job': 'shop', 'severity': 'page', 'slo': 'checkout-availability'} :: Checkout burns its error budget 18.7x too fast (1h window, threshold 14.4x): budget gone in < 2 days
```

The `RESOLVED` for `HighErrorRatio` is missing because the Docker engine on the lab laptop stopped
at 18:30:30, before Alertmanager's next group interval.

![Prometheus: 5xx per route, burn rates, payments up, restarts](screenshots/final-prometheus.png)

## Detection

**Which alert told us first?** `HighErrorRatio{job="payments"}` at 18:06:16, 8 minutes after the
deploy. It was also the most useful one: it named the service (payments, not shop) and gave the
number. The fast-burn page came 2 minutes later and said how urgent it was for the SLO.

**Was the fast-burn alert really "fast"?** Only because of the earlier test: the 1h window still
contained the errors of the 17:18 to 17:53 run (burn rate 11.7 at the moment of the deploy). On a
clean hour, a 10 % failure of one card type takes about 43 minutes to pass 14.4× over 1h (see
REPORT.md, Task 2).

**Which alerts were noise?** None of the six notifications was noise: each was one page about one
problem, with a number. With the starter config the same 22 minutes would have produced dozens
of `ErrorsDetected` pages, one per route and status every minute (57 in a comparable 30-minute
window, see REPORT.md, Task 3). During the outage the inhibition rule did its job: one page
(`TargetDown`) instead of three, because the checkout and error-ratio alerts were symptoms of it.
`CheckoutErrorBudgetSlowBurn` stayed on as a ticket after the rollback; that is correct for a 6h
window but should be documented in the runbook so nobody reads it as "still broken".

## Root cause

Payments 1.1.0 ships a new UnionPay client that does not support the KZT currency. Every payment
with `card=unionpay` (about 1 in 10 checkouts) is answered with 500, and the shop turns any
upstream error into a 502 for the customer.

Proof, from metrics to logs:

```promql
sum by (job, route, status) (rate(http_requests_total{status=~"5.."}[5m]))
# shop /api/checkout 502 and payments /api/pay 500 rise together after 17:58: payments causes, shop returns

sum by (job) (rate(http_requests_total{status=~"5.."}[5m])) / sum by (job) (rate(http_requests_total[5m]))
# payments ~10 %, shop ~3 % (only checkouts fail)
```

```logql
sum by (card, version) (count_over_time({service="payments"} | json | status >= 500 [10m]))   @ 12:25
# {card="unionpay", version="1.1.0"}  70      <- only one card type, only the new version

{service="payments"} | json | level="ERROR" | msg != "request"
# "currency KZT not supported by the new unionpay client"

{service=~"shop|payments"} |= "5a51aa80ff594551"
# shop 502 (upstream_status=500) and payments 500 + the KZT message for the same request
```

The shop's log for the incident window, split by cause (130 rejected payments are all
`card=unionpay`; the 28 "unreachable" have any card type):

```
130 payment_500 unionpay
 18 unreachable visa
  5 unreachable mastercard
  5 unreachable unionpay
```

Second cause, the outage: payments was stopped for two minutes. The shop has no fallback; it
waits for DNS (`Name or service not known`) and answers 502 after ~4 s, so during the outage
customers both failed and waited.

How the system allowed it:

- nothing tested payments against every card type and currency before the release;
- the release went to 100 % of traffic at once, with no canary and no automatic rollback;
- metrics have no `version` label, so the error rate of 1.1.0 could not be compared with 1.0.0
  directly; the version is visible only in logs;
- every deploy is a stop-and-start of the only payments container, which itself fails a
  checkout or two (17:58:17, 18:20:26).

## What went well

- The new alerts worked: the first page came 8 minutes after the deploy, named the right
  service and gave the error percentage. Six notifications in total, all of them meaningful.
- Inhibition turned a payments outage into one `TargetDown` page instead of three.
- The `request_id` passed from shop to payments made it possible to read one failing checkout
  across both services.
- Rollback was one command and the error ratio was back to zero within seconds.

## What went badly

- 8 minutes from the first error to the first alert, and 22 minutes of user impact in total.
- **Logs were lost.** After the lab laptop woke from hibernation at 17:00, Alloy stopped shipping
  the payments container's logs to Loki and lost about half of the shop's lines (Loki: ~550 shop
  lines per 5 minutes, Prometheus: ~1100 requests). Nothing alerted on it. The payments logs of
  the 1.1.0 container were also gone from Docker, because the rollback replaces the container. The
  root cause could be shown only with logs from the earlier runs of the same release.
- Payments 1.1.0 logs the full 16-digit `card_number` of every payment (visible in the trace of
  request `5a51aa80ff594551`). That is a data leak independent of this outage.
- During the outage each failing checkout hung for 4 s instead of failing fast.

## Action items

| # | Action | Type | Owner |
|---|---|---|---|
| 1 | Canary release for payments (from week 12): 10 % of traffic on the new version for 15 minutes, automatic rollback if its 5xx ratio is above 1 % | prevent | me |
| 2 | Integration test in CI: one payment per card type (visa, mastercard, unionpay) and per currency, including KZT; the release fails if any returns 5xx | prevent | me |
| 3 | Redact card numbers in payments logs: log at most the last 4 digits; add a LogQL check `{service="payments"} \|~ "[0-9]{16}"` to the release checklist | prevent | me |
| 4 | Add a `version` label (or an `app_info{version=...}` metric) so the dashboard and `HighErrorRatio` can show errors per version | detect | me |
| 5 | Alert on the log pipeline: fire when Loki receives far fewer lines per service than Prometheus counts requests, or when a scraped service has no log lines for 5 minutes | detect | me |
| 6 | Shop: fail fast when payments is unreachable (short connect timeout, circuit breaker) and return a clear "try again" message instead of a 4 s hang | mitigate | me |
| 7 | Deploy payments without downtime (two replicas, rolling update with a readiness check) so a release does not fail checkouts by itself | mitigate | me |
| 8 | Runbook `checkout-slo.md`: explain that the slow-burn ticket stays on for hours after a fix | detect | me |
