# Lab 14 report: incidents, alerts, SLOs and logs (Variant A)

All times are UTC. Grafana screenshots show the browser's local time (UTC+5), so 14:47 on a
Grafana screenshot is 09:47 UTC. Raw outputs of every query are in `evidence/`, screenshots in
`screenshots/`.

Stack: Prometheus v3.16.0, Alertmanager v0.35.0, Loki 3.6.22, Alloy v1.22.0, Grafana 13.3.1,
Docker 28.5.1 on Windows 11. Measured traffic (17:28 to 17:58): ~3.8 req/s to the shop (2.6 searches and 1.1
checkouts per second) and ~1.1 req/s to payments.

Queries were run in Prometheus / Grafana Explore and, for the text outputs, through the HTTP APIs
(`/api/v1/query` on Prometheus, `/loki/api/v1/query_range` on Loki) with a small helper script.

## Task 1: "Search is slow"

Measured at 09:48, after 6 minutes of traffic on payments 1.0.0.

### Average and percentiles per route

```promql
# average
sum by (route) (rate(http_request_duration_seconds_sum{job="shop"}[5m]))
  / sum by (route) (rate(http_request_duration_seconds_count{job="shop"}[5m]))

# p50 / p95 / p99
histogram_quantile(0.50, sum by (route, le) (rate(http_request_duration_seconds_bucket{job="shop"}[5m])))
histogram_quantile(0.95, sum by (route, le) (rate(http_request_duration_seconds_bucket{job="shop"}[5m])))
histogram_quantile(0.99, sum by (route, le) (rate(http_request_duration_seconds_bucket{job="shop"}[5m])))
```

| Route | Average | p50 | p95 | p99 |
|---|---|---|---|---|
| `/api/search` | 148 ms | 43 ms | **1.58 s** | 2.32 s |
| `/api/checkout` | 59 ms | 63 ms | 96 ms | 99 ms |
| whole shop (no `by route`) | 118 ms | | | |

The average for the whole shop (118 ms) and the p50 of search (43 ms) look healthy. The p95 of
search is 1.58 s, more than ten times the average. Checkout has no tail at all: its p95 is close
to its p50.

![p95, p50 and average per route](screenshots/task1-p95-p50-avg.png)

### Share of slow searches

```promql
1 - sum(rate(http_request_duration_seconds_bucket{job="shop",route="/api/search",le="0.5"}[5m]))
  / sum(rate(http_request_duration_seconds_count{job="shop",route="/api/search"}[5m]))
```

Result: **0.090**, so about 9 % of searches take longer than 0.5 s.

The raw buckets show the shape: nothing between 0.1 s and 1 s, then a second group above 1 s.

```promql
sum by (le) (http_request_duration_seconds_bucket{job="shop",route="/api/search"})
```

| le | 0.025 | 0.05 | 0.1 | 0.25 | 0.5 | 0.75 | 1 | 2.5 | 5 | +Inf |
|---|---|---|---|---|---|---|---|---|---|---|
| count | 97 | 650 | 890 | 890 | 890 | 890 | 902 | 978 | 978 | 978 |

890 of 978 searches finished under 100 ms, 88 took between 0.75 and 2.5 s, and no request fell in
between. That is two populations, not a slow tail of one.

### Logs: what the slow searches have in common

```logql
{service="shop"} | json | path="/api/search" and duration_ms > 500
  | line_format "{{.duration_ms}}ms q={{.query}}"
```

```
09:47:52 1431.5ms q=lamp bag pen tea bag phone
09:47:47 1177.0ms q=shoes kazakh pen phone chair book
09:47:42 1253.1ms q=tea kazakh bag chair kazakh tea
09:47:40 961.9ms q=bag bag lamp pen kazakh chair
09:47:38 1164.8ms q=phone book kazakh tea pen lamp
...
```

Fast searches for comparison (`duration_ms <= 500`):

```
09:47:56 45.3ms q=tea pen
09:47:56 51.5ms q=shoes
09:47:55 46.0ms q=phone
```

Every slow search has a six-word query; every fast one has one or two words. A six-word query is
always longer than 20 characters (the shortest is 23), a two-word query never is (the longest,
`kazakh kazakh`, is 13).

![slow searches in Loki](screenshots/task1-logql-slow-searches.png)

### Bonus: the pattern in one LogQL metric query

```logql
avg by (long) (avg_over_time({service="shop"} | json | path="/api/search"
  | label_format long=`{{ if gt (len .query) 20 }}yes{{ else }}no{{ end }}`
  | unwrap duration_ms [5m]))
```

At 09:48 this returned **41 ms** for `long="no"` and **1184 ms** for `long="yes"`.

The same split with `count_over_time`, `min_over_time` and `max_over_time` (instant queries
over the last 5 minutes, run at 11:56 in the second run of the stack):

```logql
sum by (long) (count_over_time({service="shop"} | json | path="/api/search"
  | label_format long=`{{ if gt (len .query) 20 }}yes{{ else }}no{{ end }}` [5m]))
# the same with "and duration_ms > 500" after path="/api/search"
min by (long) (min_over_time(... | unwrap duration_ms [5m]))
max by (long) (max_over_time(... | unwrap duration_ms [5m]))
```

| long | searches | of them > 500 ms | fastest | slowest |
|---|---|---|---|---|
| no (query ≤ 20 chars) | 249 | 0 | 20.9 ms | 60.6 ms |
| yes (query > 20 chars) | 17 | 17 | 1052.5 ms | 1426.3 ms |

The two groups do not overlap at all: the slowest short query is faster than the fastest long
one.

![average duration by query length](screenshots/task1-logql-bonus.png)

Only after this did I open `app.py`: `search()` sleeps an extra 0.9 to 1.4 s when `len(q) > 20`.
The traffic generator sends six-word queries in 8 % of searches, which matches the 9 % measured
above.

### Explain

**Why does the average look fine while some users wait more than a second?** The average mixes
92 % of requests at ~40 ms with 8 % at ~1.2 s and lands at ~150 ms, a value that no real request
has. The p50 only describes the middle request, so it stays at 43 ms whatever the slowest 49 %
do. The p95 asks "how long do the slowest 5 % wait", and because more than 5 % of searches are
slow it falls inside the slow group. Users who search with a long phrase hit the slow path
every time, so for them the shop "hangs" on every long search.

**Why both metrics and logs?** Metrics told me where (route `/api/search`), when (all the time,
not a spike) and how much (9 %, p95 1.6 s). They cannot tell why, because `query` is not a
metric label and must not be one: free text would create a new time series per query. Logs keep
the full request, including the query text, so they showed what the slow requests have in
common. The metric found the problem cheaply over all traffic; the logs explained it.

## Task 2: An SLO for checkout, and a burn-rate alert

### Error budget

SLO: 99.5 % of checkouts succeed over 30 days, so 0.5 % may fail.

```
30 days = 30 × 24 × 60 = 43 200 minutes
error budget = 0.005 × 43 200 = 216 minutes of full outage (3 h 36 min) per 30 days
```

In requests: checkout traffic was 1.12 req/s before the Final Challenge
(`sum(rate(http_requests_total{job="shop",route="/api/checkout"}[30m]))`), so 30 days hold
~2.9 million checkouts and the budget is ~14 500 failed checkouts.

Burn rate = error ratio / 0.005. A burn rate of 1 uses exactly the budget in 30 days; 14.4 uses
2 % of it in one hour (budget gone in 30/14.4 ≈ 2 days); 6 uses 5 % in six hours (gone in 5 days).

### Recording rules and alerts

`monitoring/rules.yml`, groups `checkout-slo-recording` and `checkout-slo-alerts`:

```yaml
- record: slo:checkout_error_ratio:rate5m      # same for 30m, 1h, 6h
  expr: |
    (sum(rate(http_requests_total{job="shop",route="/api/checkout",status=~"5.."}[5m])) or vector(0))
    / sum(rate(http_requests_total{job="shop",route="/api/checkout"}[5m]))
- record: slo:checkout_burn_rate:rate5m        # same for 30m, 1h, 6h
  expr: slo:checkout_error_ratio:rate5m / 0.005

- alert: CheckoutErrorBudgetFastBurn
  expr: slo:checkout_burn_rate:rate1h > 14.4 and slo:checkout_burn_rate:rate5m > 14.4
  for: 1m
  labels: { severity: page, slo: checkout-availability, job: shop }
  annotations:
    summary: "Checkout burns its error budget {{ $value | printf \"%.1f\" }}x too fast (1h window, threshold 14.4x): budget gone in < 2 days"
    runbook_url: ".../runbooks/checkout-slo.md"

- alert: CheckoutErrorBudgetSlowBurn
  expr: slo:checkout_burn_rate:rate6h > 6 and slo:checkout_burn_rate:rate30m > 6
  for: 5m
  labels: { severity: ticket, slo: checkout-availability, job: shop }
  annotations:
    summary: "Checkout burns its error budget {{ $value | printf \"%.1f\" }}x too fast (6h window, threshold 6x): budget gone in < 5 days"
    runbook_url: ".../runbooks/checkout-slo.md"
```

`or vector(0)` matters: before the first 5xx there is no error series at all, and without it the
ratio would be "no data" instead of 0 (and the dashboard panel would be empty).

```
$ docker run --rm -v "$PWD/monitoring:/m" --entrypoint promtool prom/prometheus:v3.16.0 check rules /m/rules.yml
Checking /m/rules.yml
  SUCCESS: 12 rules found
```

Runbook: [runbooks/checkout-slo.md](runbooks/checkout-slo.md).

### Deploy payments 1.1.0 for 35 minutes

```bash
PAYMENTS_VERSION=1.1.0 docker compose up -d payments    # 17:18:00
docker compose up -d payments                           # 17:53:07 rollback to 1.0.0
```

The laptop hibernated from 12:29 to 17:00 (see Task 3), so the 1h and 6h windows contain only the
data after 17:00, plus a little from the "before" run at 12:10 to 12:25 inside the 6h window.

Burn rates and alerts during the deploy:

```promql
{__name__=~"slo:checkout_burn_rate:.*"}
ALERTS
```

| Time | 5m | 30m | 1h | 6h | Alerts |
|---|---|---|---|---|---|
| 17:28:05 (10 min after deploy) | 19.4 | 7.2 | 7.2 | 8.1 | `CheckoutErrorBudgetSlowBurn` pending, `HighErrorRatio{job="payments"}` firing |
| 17:31:23 | | | | | **`CheckoutErrorBudgetSlowBurn` FIRING**, sent to `/tickets` with "8.6x too fast" |
| 17:52:30 (just before rollback) | 18.9 | 19.8 | **12.9** | 11.3 | SlowBurn firing, HighErrorRatio firing, **FastBurn never fired** |

Webhook output for the whole deploy:

```
17:26:37 /pager   [FIRING] HighErrorRatio {'job': 'payments', 'severity': 'page'} :: payments: 10.43% of requests fail with 5xx (threshold 5 % for 5m)
17:31:23 /tickets [FIRING] CheckoutErrorBudgetSlowBurn {'job': 'shop', 'severity': 'ticket', 'slo': 'checkout-availability'} :: Checkout burns its error budget 8.6x too fast (6h window, threshold 6x): budget gone in < 5 days
```

**Which alert fired and when:** the slow-burn alert, at 17:31:23, 13 minutes after the deploy, with
a burn rate of 8.6× over 6h (30m window above 6× as well). The fast-burn alert did not fire in
35 minutes: the real burn rate was ~19× from the first minutes (5m window), but the 1h window
reached only 12.9× before the rollback. With ~10 % of checkouts failing (burn ≈ 20×), the 1h
window crosses 14.4× after about 0.72 × 60 ≈ 43 minutes of errors. The fast-burn alert did fire
in the Final Challenge at 18:08:33 ("14.7x too fast"), 10 minutes after the next deploy of
1.1.0, but only because its 1h window still held the errors of this run (1h burn rate 11.7 at
the moment of that deploy). See [POSTMORTEM.md](POSTMORTEM.md).

Prometheus at 18:06, last hour: the 5m burn rate (red) crosses 14.4 about four minutes after the 17:18 deploy, the 1h line (green) climbs slowly and is still under 14.4 at the 17:53 rollback. The second rise after 17:58 is the Final Challenge deploy.

![burn rates and alerts](screenshots/task2-burn-rate.png)

![Prometheus alerts page](screenshots/task2-prom-alerts.png)

### Explain

**Why alert on the burn rate instead of "error ratio > 0.5 %"?** "> 0.5 %" fires on every small
spike (5 minutes at 1 % uses almost nothing of a 216-minute budget) and says nothing about
urgency. The burn rate measures how fast the monthly budget is being spent, so the threshold
maps directly to impact: 14.4× means 2 % of the budget per hour, which is worth waking someone
for; 6× over 6 hours is a ticket for working hours. The same error ratio can then be a page or a
ticket depending on how long it lasts.

**Why two windows per alert?** The long window (1h / 6h) makes sure enough budget was really
burned, so a one-minute spike does not page. The short window (5m / 30m) makes sure it is still
happening: after a rollback the 1h ratio stays high for up to an hour, but the 5m ratio drops in
minutes and the alert resolves. Long window for significance, short window for a fast reset.

**Why did the fast-burn alert not fire soon after the deploy, although the error ratio jumped at
once?** The 5m burn rate was above 14.4 within minutes, but the 1h window averages the errors over
an hour that started before the deploy. With a burn rate of ~20× the 1h average needs ~43 minutes
of errors to pass 14.4×; at the rollback (35 minutes) it was 12.9×. This is the intended
trade-off: a 10 % failure of one card type spends 2.8 % of the monthly budget per hour, and the
fast alert waits until the damage is significant. The slow-burn ticket and the `HighErrorRatio`
page caught it earlier.


## Task 3: The noisy alert

### Before: the starter config

Window 11:55:23 to 12:25:32 with `rules.starter.yml` and `alertmanager.starter.yml`:
payments 1.0.0 until 12:10:28, then 1.1.0.

```bash
docker compose logs --no-log-prefix -t --since 2026-11-24T11:55:23Z --until 2026-11-24T12:25:32Z webhook > evidence/webhook-before.log
grep -cE '\[(FIRING|RESOLVED)\]' evidence/webhook-before.log    # 57
grep -c FIRING evidence/webhook-before.log                        # 46
```

| Phase | Notification | Count | Needed a human? |
|---|---|---|---|
| 1.0.0 (15 min) | FIRING `/api/search` 500 | 9 | no: background noise, 0.5 % random 500s |
| 1.0.0 | RESOLVED `/api/search` 500 | 5 | no |
| 1.1.0 (15 min) | FIRING `/api/checkout` 502 | 13 | yes, once |
| 1.1.0 | FIRING `/api/pay` 500 | 13 | same incident as the line above |
| 1.1.0 | FIRING `/api/search` 500 | 11 | no |
| 1.1.0 | RESOLVED `/api/search` 500 | 6 | no |
| **total** | | **57** (46 FIRING) | **1** real problem |

Sample of the webhook output (`instance` label cut for width):

```
12:15:17 /everyone [FIRING] ErrorsDetected {'job': 'shop', 'method': 'GET', 'route': '/api/search', 'severity': 'page', 'status': '500'} :: errors!!!
12:15:37 /everyone [FIRING] ErrorsDetected {'job': 'payments', 'method': 'POST', 'route': '/api/pay', 'severity': 'page', 'status': '500'} :: errors!!!
12:15:42 /everyone [FIRING] ErrorsDetected {'job': 'shop', 'method': 'POST', 'route': '/api/checkout', 'severity': 'page', 'status': '502'} :: errors!!!
12:16:27 /everyone [RESOLVED] ErrorsDetected {'job': 'shop', 'method': 'GET', 'route': '/api/search', 'severity': 'page', 'status': '500'} :: errors!!!
12:16:47 /everyone [FIRING] ErrorsDetected {'job': 'payments', 'method': 'POST', 'route': '/api/pay', 'severity': 'page', 'status': '500'} :: errors!!!
12:16:52 /everyone [FIRING] ErrorsDetected {'job': 'shop', 'method': 'POST', 'route': '/api/checkout', 'severity': 'page', 'status': '502'} :: errors!!!
```

The same checkout/pay pair comes back every 65 to 70 seconds.

Only one thing in these 30 minutes needed a person: the 1.1.0 deploy broke UnionPay payments.
That one problem arrived as 26 pages (checkout 502 and pay 500, each repeated every minute by
`repeat_interval: 1m`), and it was buried in 31 notifications about single random 500s on search
that fire and resolve on their own. Even in the 15 healthy minutes the channel got 14 pages.

![Alertmanager with the starter config](screenshots/task3-before-alertmanager.png)

What is wrong with the starter rule and routing:

- `rate(...[1m]) > 0` fires on a single 500, whatever the traffic: 1 error in 10 000 requests pages
  the same as 100 %.
- no `for:`, so it fires on the first evaluation and flaps (FIRING, RESOLVED, FIRING).
- one alert per `route`/`status`/`method` label set, so one incident becomes several alerts.
- `group_by: ["..."]` sends each label set separately, `group_wait: 0s` sends it at once, and
  `repeat_interval: 1m` repeats it every minute.
- every alert is `severity: page`, the summary `errors!!!` has no number and no runbook.

### The replacement alert

`monitoring/rules.yml`, group `service-errors`:

```yaml
- alert: HighErrorRatio
  expr: |
    (
      sum by (job) (rate(http_requests_total{status=~"5.."}[5m]))
      / sum by (job) (rate(http_requests_total[5m]))
    ) > 0.05
    and on (job)
    sum by (job) (rate(http_requests_total[5m])) > 0.2
  for: 5m
  labels: { severity: page }
  annotations:
    summary: "{{ $labels.job }}: {{ $value | humanizePercentage }} of requests fail with 5xx (threshold 5 % for 5m)"
    runbook_url: ".../runbooks/high-error-ratio.md"
```

- a **ratio** of 5xx to all requests, so the 0.5 % background of search errors (about 0.4 % of all
  shop requests) stays far below 5 %;
- a **minimum of traffic** (`> 0.2 req/s`), so 1 failure out of 3 requests at night does not page;
- **`for: 5m`**, so a short spike does not page and the alert does not flap;
- **per service** (`by (job)`), so one broken service is one alert, not one per route and status;
- a **summary with the number** and a **runbook_url**: [runbooks/high-error-ratio.md](runbooks/high-error-ratio.md).

Where the 1.1.0 failure shows up: payments answers 500 for every UnionPay payment (1 card in 10),
so its error ratio is ~10 % and `HighErrorRatio{job="payments"}` fires. The shop's error ratio is
~3 % (30 % checkouts × 10 %), below the threshold; the user impact on checkout is covered by the
SLO alerts from Task 2.

### The fixed routing

`monitoring/alertmanager.yml`:

```yaml
route:
  receiver: tickets
  group_by: [alertname, job]
  group_wait: 30s
  group_interval: 5m
  repeat_interval: 12h
  routes:
    - matchers: [severity="page"]
      receiver: pager
      repeat_interval: 1h
receivers:
  - name: pager
    webhook_configs: [{ url: http://webhook:8080/pager, send_resolved: true }]
  - name: tickets
    webhook_configs: [{ url: http://webhook:8080/tickets, send_resolved: true }]
inhibit_rules:
  - source_matchers: [alertname="TargetDown", job="payments"]
    target_matchers: [alertname=~"CheckoutErrorBudget.*|HighErrorRatio"]
```

```
$ docker run --rm -v "$PWD/monitoring:/m" --entrypoint amtool prom/alertmanager:v0.35.0 check-config /m/alertmanager.yml
Checking '/m/alertmanager.yml'  SUCCESS
 - 1 inhibit rules
 - 2 receivers
$ amtool config routes test --config.file=/m/alertmanager.yml severity=page alertname=CheckoutErrorBudgetFastBurn job=shop
pager
$ amtool config routes test --config.file=/m/alertmanager.yml severity=ticket alertname=CheckoutErrorBudgetSlowBurn job=shop
tickets
```

- `group_by: [alertname, job]`: one notification per problem and service.
- `group_wait: 30s`: alerts that start together (checkout and payments) go out in one message.
- `group_interval: 5m`, `repeat_interval: 1h` for pages and 12h for tickets: a firing alert
  reminds, it does not spam.
- pages and tickets go to different receivers, and `TargetDown{job="payments"}` inhibits the
  error alerts that are only its symptoms.

### After: the same 30 minutes with the new config

Window 17:02:52 to 17:33:02: payments 1.0.0 until 17:18:00, then 1.1.0. (The first attempt at
this window, started 12:26, was lost: the laptop hibernated on a critical battery at 12:29 and
woke at 17:00. The rule and routing config were already the final ones.)

```
$ docker compose logs --no-log-prefix -t --since 2026-11-24T17:02:52Z --until 2026-11-24T17:33:02Z webhook
17:26:37 /pager [FIRING] HighErrorRatio {'job': 'payments', 'severity': 'page'} :: payments: 10.43% of requests fail with 5xx (threshold 5 % for 5m)
17:31:23 /tickets [FIRING] CheckoutErrorBudgetSlowBurn {'job': 'shop', 'severity': 'ticket', 'slo': 'checkout-availability'} :: Checkout burns its error budget 8.6x too fast (6h window, threshold 6x): budget gone in < 5 days
```

Error ratios at 17:28 (10 minutes after the deploy):

```promql
sum by (job) (rate(http_requests_total{status=~"5.."}[5m])) / sum by (job) (rate(http_requests_total[5m]))
```
```
{job="payments"}  0.096     # above 5 % -> HighErrorRatio fires for payments
{job="shop"}      0.0368    # below 5 %: the shop is only the messenger
```

| | Before (starter) | After (final) |
|---|---|---|
| Notifications in 30 min | **57** (46 FIRING, 11 RESOLVED) | **2** (2 FIRING) |
| During 15 healthy minutes on 1.0.0 | 14 | 0 |
| During 15 minutes on 1.1.0 | 43 | 2 |
| Pages | 57 (everything is `page`) | 1 (`/pager`) |
| Tickets | 0 | 1 (`/tickets`) |
| Notifications that needed a human | 1 problem, sent 26 times | 2 of 2 |
| Time from deploy to first notification about it | 29 s (12:10:57, `/api/pay` 500) | 8 min 37 s (17:26:37, `for: 5m` + 5m window) |
| Summary | `errors!!!` | service, percentage, threshold, runbook |

The new config is slower to notify: 8.5 minutes instead of half a minute. That is the price of `for: 5m`
and a 5-minute ratio, and it is fine for a 10 % failure rate. A full outage is covered faster by
`TargetDown` (30 s) and by the fast-burn SLO alert.

![Prometheus alerts after the fix](screenshots/task3-after-prom-alerts.png)

### Explain

**What is alert fatigue and why is it dangerous?** When most alerts need no action, people stop
reading them: they mute the channel, swipe pages away, or acknowledge without looking. In the
starter config 31 of 57 notifications were random search 500s that fixed themselves, so the real
incident looked exactly like the noise around it. The danger is that the next real page is
ignored too; the on-call engineer in this lab had already muted the channel.

**What makes an alert actionable?** It fires only when a human has to do something now (or, for a
ticket, soon); it describes a symptom users feel, with a threshold based on impact (ratio, SLO
burn) rather than "any error"; it is stable (`for:`, enough traffic) so it does not flap; and it
says what is wrong, how bad (the number), and what to do (runbook link). One problem should be
one notification.

**Why does a single 500 on `/api/search` not deserve a page?** The code returns 500 for 0.5 % of
searches on purpose, and in any real system a small background of errors exists (timeouts,
restarts, bad clients). A single failed search costs one user one retry; it does not threaten the
SLO and nobody can fix it at 3 a.m. A page interrupts a person's sleep, so it is only for problems
that are big, lasting and fixable. A rising ratio of search errors would still be caught by
`HighErrorRatio`.


## Task 4: Follow one checkout across two services

Payments 1.1.0 was deployed at 09:56:58 (first run). A customer's screenshot shows
`X-Request-ID: 5a51aa80ff594551`.

### Find a failing checkout in the shop's logs

```logql
{service="shop"} | json | status=502
```

```
09:57:08 {"level":"ERROR","service":"shop","request_id":"5a51aa80ff594551","path":"/api/checkout","status":502,"duration_ms":57.5,"card":"unionpay","upstream_status":500}
09:57:08 {"level":"ERROR","service":"shop","request_id":"78d2b20287d74620","path":"/api/checkout","status":502,"duration_ms":44.3,"card":"unionpay","upstream_status":500}
09:56:57 {"level":"ERROR","service":"shop","request_id":"4644ca3d0d804443","path":"/api/checkout","status":502,"duration_ms":1.3,"card":"unionpay","upstream_error":"<urlopen error [Errno 111] Connection refused>"}
```

The last line is a side effect of the deploy itself: while the payments container was being
replaced, one checkout got `Connection refused`.

![shop 502 lines](screenshots/task4-shop-502.png)

### All lines of that request, from both services, in one query

```logql
{service=~"shop|payments"} |= "5a51aa80ff594551"
```

```
09:57:08.961 payments 1.1.0 ERROR "currency KZT not supported by the new unionpay client"  request_id=5a51aa80ff594551
09:57:08.961 payments 1.1.0 ERROR request  /api/pay       status=500 card=unionpay amount=34327 card_number=1419011520585840
09:57:08.963 shop     1.0.0 ERROR request  /api/checkout  status=502 card=unionpay upstream_status=500
```

![one request across both services](screenshots/task4-request-id.png)

The story reads bottom-up in time: payments 1.1.0 could not handle a UnionPay payment
(`currency KZT not supported`), answered 500, and the shop turned that into a 502 for the
customer 2 ms later. (The payments line also shows the full card number; that is the log leak
of Variant B, Task 4, and is listed as an action item in the postmortem.)

### My own request with a chosen ID

```bash
curl -si -X POST localhost:8000/api/checkout -H 'X-Request-ID: lab-student-1' \
  -H 'Content-Type: application/json' \
  -d '{"card":"unionpay","amount":1000,"card_number":"4000000000000000"}'
```

```
HTTP/1.1 502 BAD GATEWAY
X-Request-ID: lab-student-1
{"error":"payment failed","order":"failed"}
```

```logql
{service=~"shop|payments"} |= "lab-student-1"
```

```
09:57:06.263 payments ERROR "currency KZT not supported by the new unionpay client" request_id=lab-student-1
09:57:06.263 payments ERROR request /api/pay      status=500 card=unionpay amount=1000
09:57:06.265 shop     ERROR request /api/checkout status=502 upstream_status=500
```

A second request with `card=visa` and `X-Request-ID: lab-student-2` returned 200 and shows the
same pair of lines with status 200 in both services.

![own request](screenshots/task4-own-request.png)

### Where the ID is passed on

`app/app.py`:

- line 40, `start()`: the shop takes `X-Request-ID` from the incoming request, or generates one;
- line 52, `observe()`: it returns the ID to the caller in the response header and logs it;
- **line 89**, `checkout()`: it forwards the ID to payments:
  ```python
  headers={"Content-Type": "application/json",
           "X-Request-ID": g.request_id})  # pass it on!
  ```

Without line 89, payments would get no header and generate its own random ID in line 40. The
shop line and the payments line of the same checkout would then carry different IDs, and the
query `|= "5a51aa80ff594551"` would return only the shop's 502 with `upstream_status=500`.
You would know payments failed, but not which of the thousands of payments lines explains it,
so you could not see the error message or the card type of that customer.

### Why `service` is a Loki label and `request_id` is not

Loki indexes only labels; each unique label set is a separate stream with its own chunks.
`service` has a handful of values that every query filters on, so it makes a good label.
`request_id` is unique per request: as a label it would create a new stream for every line,
blow up the index and make Loki slow and expensive (high cardinality). It stays inside the line,
and `|= "..."` or `| json | request_id="..."` finds it by scanning the few streams selected by
`{service=~"shop|payments"}`.

### Explain

**How does a request_id turn logs from two services into one story?** Each service only sees its
half: the shop knows the customer got 502, payments knows why it failed. The shared ID joins the
halves, so one query returns the whole path of one request in time order, from the user-facing
symptom to the cause in another service.

**What would a trace add?** A trace records the same path as spans with start time and duration
for every hop, plus the parent/child structure. It would show how much of the 57.5 ms was spent
in the shop, on the network and in payments, would follow calls the logs don't mention (DNS,
retries, a database), and could be sampled and searched by latency instead of by text. Logs say
what happened; a trace also shows where the time went.

## Task 5: The dashboard, as code

`dashboards/shoplab.json` (uid `shoplab-red`, folder `lab14`) is provisioned by
`monitoring/grafana/dashboards/provider.yml`; nobody imports it by hand. It has two rows and
7 panels:

| Row | Panel | Query | Unit |
|---|---|---|---|
| Users: is the shop healthy? | Rate by service / route | `sum by (job, route) (rate(http_requests_total{route!="/metrics"}[1m]))` | req/s |
| | 5xx ratio by service | `sum by (job) (rate(http_requests_total{status=~"5.."}[5m])) / sum by (job) (rate(http_requests_total[5m]))`, threshold line at 5 % | percentunit |
| | p95 latency by route | `histogram_quantile(0.95, sum by (job, route, le) (rate(http_request_duration_seconds_bucket[5m])))` (+ p50 of search) | s |
| On-call: SLO and logs | Checkout error budget: burn rate | `slo:checkout_burn_rate:rate5m`, `rate30m`, `rate1h`, `rate6h`; threshold lines at **6** (orange) and **14.4** (red) | none |
| | Errors in logs (shop + payments) | Loki: `{service=~"shop\|payments"} \| json \| level="ERROR"` | logs |
| | Checkout availability (1h) | `1 - slo:checkout_error_ratio:rate1h`, green from 99.5 % | percentunit |
| | 5xx per service / route / status | `sum by (job, route, status) (rate(http_requests_total{status=~"5.."}[5m]))` | req/s |

Every time series panel has `min: 0`, so the y-axis starts at zero and a small change does not
look like a cliff.

### Evidence

The dashboard during the Task 2 run (18:06, last hour): burn-rate lines with the 6 and 14.4
thresholds, the 5xx ratio of payments above its 5 % line, errors from Loki on the right.

![ShopLab RED during the incident](screenshots/task5-dashboard.png)

It loads by itself after the stack is recreated:

```
$ docker compose down
 Network shoplab_default  Removed
$ docker compose up -d
 Container shoplab-prometheus-1  Started
$ curl localhost:3000/api/search?query=ShopLab
{'uid': 'shoplab-red', 'title': 'ShopLab — RED', 'folderTitle': 'lab14'}
```

![dashboard list after down/up](screenshots/task5-dashboard-list.png)

![dashboard 3 minutes after down/up](screenshots/task5-after-down-up.png)

The dashboard JSON is generated by a short script and kept as `dashboards/shoplab.json`; the
first version had a broken title (`ShopLab вЂ” RED`) because the em dash was written in the
wrong encoding, which is the kind of bug a reviewed file in git makes easy to spot and fix.


### Explain

**Why keep dashboards in git?** A dashboard that lives only in Grafana's database disappears with
the container (after `docker compose down && up` it comes back only because it is a file),
has no history and no review. In git it is versioned with the rules it depends on: if someone
renames a recording rule, the same pull request has to fix the panel. A broken edit can be
reverted, and a new environment (or the Kubernetes stack in Variant B) gets the same dashboard
with no clicking.

**Who is each row for?** The first row (rate, errors, p95: the RED method) is for anyone who asks
"is the shop OK right now", including the service owners and support. The second row is for the
on-call engineer during an incident: the burn rate says how urgent it is against the SLO, the
availability stat says how much budget is left, and the logs panel shows the error messages
without leaving the dashboard.


## Final Challenge

Reproduced in order: deploy 1.1.0 at 17:58:13, `docker compose stop payments` at 18:13:16,
`docker compose start payments` at 18:15:19, rollback to 1.0.0 at 18:20:23. The full
write-up with impact, timeline, detection, root cause and action items is in
[POSTMORTEM.md](POSTMORTEM.md). Main numbers:

- 158 failed checkouts in 22 minutes (130 UnionPay payments rejected by 1.1.0, 28 "payments
  unreachable"), about 1.1 % of the 30-day error budget;
- first alert `HighErrorRatio{job="payments"}` 8 minutes after the deploy; six notifications in
  total, none of them noise; the payments outage produced one page because `TargetDown`
  inhibited the checkout alerts;
- `changes(process_start_time_seconds{job="payments"}[40m])` = 4 (rollback 17:53, deploy 17:58,
  start 18:15, rollback 18:20).

## Notes on how the lab was run

- The stack ran on a laptop. The first run (from 09:41) lost data when the laptop slept between
  09:58 and 11:03 and the containers stopped at 11:06; it was discarded and the scenario was
  restarted at 11:55. Only Task 1 (09:48) and Task 4 (09:57) use data from the first run.
- In the second run the laptop hibernated on a critical battery from 12:29 to 17:00. The "before"
  window of Task 3 (11:55 to 12:25) had finished; everything after it was repeated from 17:02.
- After the hibernation Alloy stopped shipping payments logs to Loki and lost about half of the
  shop logs (see POSTMORTEM.md, "What went badly"). Counts for the Final Challenge come from
  Prometheus and from the shop container's own log (`docker compose logs shop`), which agree
  (158 failed checkouts); payments log evidence comes from the earlier runs of the same release.
- Raw outputs: `evidence/` (timeline of every deploy in `evidence/timeline.log`, webhook logs,
  query results). The broken first attempt is kept in `evidence/attempt1-broken/`.

