#!/usr/bin/env bash
set -euo pipefail
origin="${1:?}"; spawned_epoch="${2:?}"; output="${3:?}"
socket_epoch="$(date +%s%3N)"
first_request="$(date +%s%3N)"
for probe in {1..15}; do
  if timing="$(curl --silent --show-error --fail --output /dev/null --max-time 2 \
    --write-out '%{http_code} %{time_starttransfer} %{time_total}' \
    "$origin/api/routes" 2>"$output.stderr")" && [[ "$timing" == "200 "* ]]; then
    response_epoch="$(date +%s%3N)"
    jq -nc --argjson spawn "$spawned_epoch" --argjson socket "$socket_epoch" \
      --argjson first_request "$first_request" --argjson response "$response_epoch" \
      --argjson attempt "$probe" --arg timing "$timing" \
      '{server_spawned_epoch_ms:$spawn,socket_ready_observed_epoch_ms:$socket,
        first_http_probe_epoch_ms:$first_request,http_ready_epoch_ms:$response,
        probe_attempt:$attempt,http_curl_status_ttfb_total:$timing}' > "$output"
    exit 0
  fi
  sleep 0.05
done
cat "$output.stderr" >&2
printf 'No HTTP 200 response from /api/routes after TCP readiness.\n' >&2
exit 1
