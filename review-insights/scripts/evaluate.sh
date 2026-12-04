#!/usr/bin/env bash
# Imports data/reviews.csv into a running app, waits for the labels and scores them.
# Use on an EMPTY database:  docker compose down -v && docker compose up --build -d && ./scripts/evaluate.sh
set -euo pipefail
API="http://localhost:${API_PORT:-8000}"

until curl -sf "$API/api/health" > /dev/null; do echo "waiting for the API..."; sleep 2; done
curl -s -F "file=@data/reviews.csv" "$API/api/import"; echo

for _ in $(seq 1 300); do
  code=$(curl -s -o my_labels.csv -w "%{http_code}" "$API/api/export/labels.csv")
  [ "$code" = "200" ] && break
  echo "export returned $code, waiting..."; sleep 3
done
[ "$code" = "200" ] || { echo "gave up waiting; last response:"; cat my_labels.csv; exit 1; }
python3 check_labels.py my_labels.csv
