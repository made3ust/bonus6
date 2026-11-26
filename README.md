# lab14-incidents

Lab work 14: observability, incidents, alerts, SLOs and logs. **Variant A** (tasks A1 to A5 plus the Final Challenge).

ShopLab is two Flask services (`shop`, `payments`) built from one image, a traffic generator, and a
monitoring stack: Prometheus, Alertmanager, a webhook receiver, Loki, Alloy and Grafana.

## Start

Docker with Compose v2 is all you need.

```bash
docker compose up -d --build
docker compose ps                 # 9 services, all Up
docker compose logs -f webhook    # alert notifications land here
```

| What | URL |
|---|---|
| Shop | http://localhost:8000/healthz |
| Prometheus | http://localhost:9090 |
| Alertmanager | http://localhost:9093 |
| Grafana (no login, local only) | http://localhost:3000, dashboard **lab14 / ShopLab — RED** |
| Loki API | http://localhost:3100 |

Releases of payments:

```bash
PAYMENTS_VERSION=1.1.0 docker compose up -d payments   # deploy 1.1.0
docker compose up -d payments                          # roll back to 1.0.0
```

Check the configs after editing them:

```bash
docker run --rm -v "$PWD/monitoring:/m" --entrypoint promtool prom/prometheus:v3.16.0 check rules /m/rules.yml
docker run --rm -v "$PWD/monitoring:/m" --entrypoint amtool prom/alertmanager:v0.35.0 check-config /m/alertmanager.yml
curl -X POST localhost:9090/-/reload
curl -X POST localhost:9093/-/reload
```

## Layout

| Path | Content |
|---|---|
| `compose.yaml` | the stack |
| `app/` | `app.py` (shop + payments), `traffic.py`, `Dockerfile` |
| `monitoring/rules.yml` | final rules: checkout SLO recording rules, fast/slow burn alerts, `HighErrorRatio` (replaces `ErrorsDetected`), `TargetDown` |
| `monitoring/alertmanager.yml` | final routing: `/pager` for `severity=page`, `/tickets` for the rest, `group_by: [alertname, job]`, inhibition |
| `monitoring/*.starter.yml` | the inherited starter config, kept for the before/after comparison in Task 3 |
| `dashboards/shoplab.json` | Grafana dashboard "ShopLab — RED", provisioned from the file |
| `runbooks/` | one runbook per alert |
| `scripts/` | helpers used for the lab: `scenario.sh` (the timed deploy/rollback scenario), `q.py` (PromQL/LogQL from the shell), `shot.sh`/`gshot.sh` (headless Chrome screenshots), `make_dashboard.py` (generates `dashboards/shoplab.json`) |
| `evidence/` | raw outputs: query results, webhook logs, the timeline of deploys |
| `screenshots/` | screenshots used in the report |
| `REPORT.md` | the lab report (all tasks) |
| `POSTMORTEM.md` | postmortem of the Final Challenge incident |

## Clean up

```bash
docker compose down
docker image rm shoplab-app:1
```
