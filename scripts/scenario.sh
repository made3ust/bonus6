#!/usr/bin/env bash
# Runs the whole lab timeline and writes every action with its UTC time to evidence/timeline.log
# usage: bash scripts/scenario.sh   (from the repo root, stack already up with the starter config)
set -u
LOG=evidence/timeline.log
now() { date -u +%FT%TZ; }
mark() { echo "$(now) $* [running=$(docker compose ps -q --status running | wc -l)]" | tee -a "$LOG"; }
wait_min() { sleep $(( $1 * 60 )); }
count() {  # $1 since $2 until $3 file
  docker compose logs --no-log-prefix -t --since "$1" --until "$2" webhook > "$3"
  echo "notifications=$(grep -cE '\[(FIRING|RESOLVED)\]' "$3") firing=$(grep -c FIRING "$3") resolved=$(grep -c RESOLVED "$3")"
}

: > "$LOG"
# ---------------- Task 3 BEFORE: starter config, 15 min 1.0.0 + 15 min 1.1.0
B0=$(now); mark "BEFORE window start (starter rules + starter alertmanager), payments 1.0.0"
wait_min 15
PAYMENTS_VERSION=1.1.0 docker compose up -d payments >/dev/null 2>&1; mark "DEPLOY payments 1.1.0 (task3-before)"
wait_min 15
B1=$(now); mark "BEFORE window end; $(count "$B0" "$B1" evidence/webhook-before.log)"

# ---------------- switch to the final config, roll back
cp monitoring/rules.final.yml monitoring/rules.yml
cp monitoring/alertmanager.final.yml monitoring/alertmanager.yml
curl -s -X POST localhost:9090/-/reload; curl -s -X POST localhost:9093/-/reload
docker compose up -d payments >/dev/null 2>&1; mark "ROLLBACK payments 1.0.0 + final rules/alertmanager reloaded"
sleep 20
curl -s localhost:9090/api/v1/rules | python -c "import sys,json;print('rule groups:',[g['name'] for g in json.load(sys.stdin)['data']['groups']])" | tee -a "$LOG"

# ---------------- Task 3 AFTER (+ Task 2): 15 min 1.0.0 + 30 min 1.1.0
A0=$(now); mark "AFTER window start (final config), payments 1.0.0"
wait_min 15
PAYMENTS_VERSION=1.1.0 docker compose up -d payments >/dev/null 2>&1; mark "DEPLOY payments 1.1.0 (task2 + task3-after)"
wait_min 15
A1=$(now); mark "AFTER window end (30 min); $(count "$A0" "$A1" evidence/webhook-after.log)"
wait_min 20
mark "Task2: payments 1.1.0 has run 35 min"
docker compose up -d payments >/dev/null 2>&1; mark "ROLLBACK payments 1.0.0 (end of task 2)"
docker compose logs --no-log-prefix -t --since "$A0" webhook > evidence/webhook-task2.log
wait_min 5

# ---------------- Final Challenge
F0=$(now)
PAYMENTS_VERSION=1.1.0 docker compose up -d payments >/dev/null 2>&1; mark "FINAL: DEPLOY payments 1.1.0"
wait_min 15
docker compose stop payments >/dev/null 2>&1; mark "FINAL: STOP payments (outage)"
wait_min 2
PAYMENTS_VERSION=1.1.0 docker compose start payments >/dev/null 2>&1; mark "FINAL: START payments (still 1.1.0)"
wait_min 5
docker compose up -d payments >/dev/null 2>&1; mark "FINAL: ROLLBACK payments 1.0.0"
wait_min 8
mark "FINAL: end of observation"
docker compose logs --no-log-prefix -t --since "$F0" webhook > evidence/webhook-final.log
mark "DONE"
