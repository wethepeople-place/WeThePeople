#!/usr/bin/env bash
set -Eeuo pipefail

if [ "$#" -eq 0 ]; then
  echo "Usage: $0 <command> [args...]" >&2
  exit 64
fi

api_container="wtp-api"
proxy_container="wtp-api-proxy"
proxy_target_file="/run/wtp-api-proxy/target"

if /usr/bin/docker inspect "$proxy_container" > /dev/null 2>&1; then
  test -s "$proxy_target_file"
  api_container="$(/usr/bin/tr -d '\r\n' < "$proxy_target_file")"
  test -n "$api_container"
fi

if [[ "$api_container" != "wtp-api" && ! "$api_container" =~ ^wtp-api-release-[0-9a-f]{7}$ ]]; then
  echo "Refusing unexpected API container name: $api_container" >&2
  exit 1
fi

/usr/bin/docker inspect "$api_container" > /dev/null
if [ "$(/usr/bin/docker inspect -f '{{.State.Running}}' "$api_container")" != "true" ]; then
  echo "Active API container is not running: $api_container" >&2
  exit 1
fi

echo "using_active_container=$api_container"
exec /usr/bin/docker exec "$api_container" "$@"
