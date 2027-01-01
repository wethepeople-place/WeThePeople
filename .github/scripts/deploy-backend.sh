#!/usr/bin/env bash
set -euo pipefail
ssh -o ServerAliveInterval=30 -o ServerAliveCountMax=10 "$HETZNER_USER@$HETZNER_HOST" 'bash -s' <<'REMOTE'
  set -Eeuo pipefail

  legacy_api_container="wtp-api"
  proxy_container="wtp-api-proxy"
  api_network="wtp-api-internal"
  proxy_state_dir="/run/wtp-api-proxy"
  proxy_target_file="$proxy_state_dir/target"
  api_container="$legacy_api_container"
  checkout="/opt/wethepeople/app"
  lda_key_file="/tmp/wtp-lda-api-key"
  fec_key_file="/tmp/wtp-fec-api-key"
  regulations_key_file="/tmp/wtp-regulations-gov-api-key"
  openrouter_key_file="/tmp/wtp-openrouter-api-key"
  cicero_key_file="/tmp/wtp-cicero-api-key"
  usajobs_key_file="/tmp/wtp-usajobs-api-key"
  usajobs_email_file="/tmp/wtp-usajobs-email"
  webshare_username_file="/tmp/wtp-webshare-username"
  webshare_password_file="/tmp/wtp-webshare-password"
  google_oauth_id_file="/tmp/wtp-google-oauth-client-id"
  google_oauth_secret_file="/tmp/wtp-google-oauth-client-secret"
  github_oauth_id_file="/tmp/wtp-github-oauth-client-id"
  github_oauth_secret_file="/tmp/wtp-github-oauth-client-secret"
  cloudflare_token_file="/tmp/wtp-cloudflare-stream-api-token"
  cloudflare_webhook_secret_file="/tmp/wtp-cloudflare-stream-webhook-secret"
  cloudflare_account_file="/tmp/wtp-cloudflare-account-id"
  cloudflare_customer_host_file="/tmp/wtp-cloudflare-stream-customer-host"
  creator_video_enabled_file="/tmp/wtp-creator-video-enabled"
  congress_key_file="/tmp/wtp-congress-api-key"
  test -s "$lda_key_file"
  test -s "$fec_key_file"
  test -s "$regulations_key_file"
  test -s "$congress_key_file"
  test -s "$openrouter_key_file"
  test -s "$cicero_key_file"
  test -s "$usajobs_key_file"
  test -s "$usajobs_email_file"
  test -e "$webshare_username_file"
  test -e "$webshare_password_file"
  test -s "$google_oauth_id_file"
  test -s "$google_oauth_secret_file"
  test -s "$github_oauth_id_file"
  test -s "$github_oauth_secret_file"
  test -s "$cloudflare_token_file"
  test -s "$cloudflare_webhook_secret_file"
  test -s "$cloudflare_account_file"
  test -s "$cloudflare_customer_host_file"
  test -s "$creator_video_enabled_file"
  chmod 600 "$lda_key_file" "$fec_key_file" "$regulations_key_file" "$congress_key_file" "$openrouter_key_file" "$cicero_key_file" "$usajobs_key_file" "$usajobs_email_file" "$webshare_username_file" "$webshare_password_file" "$google_oauth_id_file" "$google_oauth_secret_file" "$github_oauth_id_file" "$github_oauth_secret_file" "$cloudflare_token_file" "$cloudflare_webhook_secret_file" "$cloudflare_account_file" "$cloudflare_customer_host_file" "$creator_video_enabled_file"
  trap 'rm -f "$lda_key_file" "$fec_key_file" "$regulations_key_file" "$congress_key_file" "$openrouter_key_file" "$cicero_key_file" "$usajobs_key_file" "$usajobs_email_file" "$webshare_username_file" "$webshare_password_file" "$google_oauth_id_file" "$google_oauth_secret_file" "$github_oauth_id_file" "$github_oauth_secret_file" "$cloudflare_token_file" "$cloudflare_webhook_secret_file" "$cloudflare_account_file" "$cloudflare_customer_host_file" "$creator_video_enabled_file"' EXIT

  # Recover either the blue/green proxy deployment or the legacy
  # direct-port container. The proxy target file is the source of
  # truth for the active release after the first blue/green cutover.
  if docker inspect "$proxy_container" > /dev/null 2>&1; then
    test -s "$proxy_target_file"
    api_container="$(tr -d '\r\n' < "$proxy_target_file")"
    test -n "$api_container"
    docker inspect "$api_container" > /dev/null
    docker start "$api_container" > /dev/null 2>&1 || true
    docker start "$proxy_container" > /dev/null 2>&1 || true
  else
    api_container="$legacy_api_container"
    if ! docker inspect "$api_container" > /dev/null 2>&1; then
      recovery_container="$(
        docker ps -a --filter 'name=^/wtp-api-rollback-' \
          --format '{{.CreatedAt}}\t{{.Names}}' |
          sort -r | head -n 1 | cut -f 2-
      )"
      if [ -z "$recovery_container" ]; then
        echo "No API or rollback container is available for recovery" >&2
        exit 1
      fi
      echo "Recovering API from $recovery_container"
      docker rename "$recovery_container" "$api_container"
    fi
    docker start "$api_container" > /dev/null 2>&1 || true
  fi

  recovered=0
  for attempt in $(seq 1 18); do
    if curl --fail --silent --show-error http://127.0.0.1:8006/health > /dev/null; then
      echo "API health check passed on attempt $attempt"
      recovered=1
      break
    fi
    sleep 5
  done
  test "$recovered" = "1"

  # A disconnect during the one-time proxy bootstrap can leave the
  # former direct-port container running without traffic. Once the
  # proxy is healthy, retain that orphan as the rollback instead of
  # letting it consume production resources indefinitely.
  if docker inspect "$proxy_container" > /dev/null 2>&1 \
    && [ "$api_container" != "$legacy_api_container" ] \
    && docker inspect "$legacy_api_container" > /dev/null 2>&1; then
    legacy_id="$(docker inspect -f '{{ .Id }}' "$legacy_api_container" | cut -c1-12)"
    legacy_rollback="wtp-api-rollback-$legacy_id"
    docker stop "$legacy_api_container" > /dev/null 2>&1 || true
    if [ "$legacy_api_container" != "$legacy_rollback" ] \
      && ! docker inspect "$legacy_rollback" > /dev/null 2>&1; then
      docker rename "$legacy_api_container" "$legacy_rollback"
    fi
  fi

  # Retain only the live container before building. Older rollback
  # images and build cache are reproducible from Git and otherwise
  # accumulate until SQLite backups run out of disk.
  while IFS= read -r stale_container; do
    [ -z "$stale_container" ] || docker rm "$stale_container" > /dev/null
  done < <(docker ps -a --filter 'name=^/wtp-api-rollback-' --format '{{.Names}}')
  if ! docker image prune --all --force > /dev/null; then
    echo "::warning::Docker image prune is already running or unavailable; continuing"
  fi
  if ! docker builder prune --all --force > /dev/null; then
    echo "::warning::Docker builder prune is already running or unavailable; continuing"
  fi

  docker inspect "$api_container" > /dev/null
  git -C "$checkout" rev-parse --is-inside-work-tree > /dev/null
  if [ -n "$(git -C "$checkout" status --porcelain --untracked-files=no)" ]; then
    echo "Refusing to deploy over tracked production changes" >&2
    git -C "$checkout" status --short --untracked-files=no >&2
    exit 1
  fi

  previous_checkout="$(git -C "$checkout" rev-parse HEAD)"
  git -C "$checkout" fetch --prune origin main
  target="$(git -C "$checkout" rev-parse origin/main)"
  if ! git -C "$checkout" merge-base --is-ancestor "$previous_checkout" "$target"; then
    echo "::warning::Production checkout history diverged; deploying the clean commit fetched from origin/main"
  fi
  short_target="$(printf '%s' "$target" | cut -c1-7)"
  # Release directories are immutable. Use the full SHA so an old
  # seven-character directory can never collide with a new release.
  release_root="/opt/wethepeople/releases"
  release="$release_root/$target"
  image_tag="wethepeople-api:$short_target"
  case "$target" in
    ""|*[!0-9a-f]*)
      echo "Refusing unsafe release target: $target" >&2
      exit 1
      ;;
  esac
  if [ -e "$release" ]; then
    resolved_release="$(readlink -f "$release")"
    case "$resolved_release" in
      "$release_root"/*) ;;
      *)
        echo "Refusing to remove release outside $release_root: $resolved_release" >&2
        exit 1
        ;;
    esac
    echo "Removing incomplete release from an earlier attempt: $resolved_release"
    rm -rf -- "$resolved_release"
  fi
  mkdir "$release"
  git -C "$checkout" archive "$target" | tar -x -C "$release"

  docker build               --label "org.opencontainers.image.revision=$target"               --tag "$image_tag"               "$release"

  inspect_file="/run/wtp-api-inspect-$short_target.json"
  env_file="/run/wtp-api-env-$short_target"
  docker inspect "$api_container" > "$inspect_file"
  if docker inspect "$proxy_container" > /dev/null 2>&1; then
    proxy_inspect_file="/run/wtp-api-proxy-inspect-$short_target.json"
    docker inspect "$proxy_container" > "$proxy_inspect_file"
    python3 - "$inspect_file" "$proxy_inspect_file" <<'PY'
import json
import pathlib
import sys

active_path = pathlib.Path(sys.argv[1])
active = json.loads(active_path.read_text())
proxy = json.loads(pathlib.Path(sys.argv[2]).read_text())
active[0]["HostConfig"]["PortBindings"] = proxy[0]["HostConfig"]["PortBindings"]
active_path.write_text(json.dumps(active))
PY
    rm -f "$proxy_inspect_file"
  fi
  port_spec="$(python3 - "$inspect_file" "$env_file" "$lda_key_file" "$fec_key_file" "$openrouter_key_file" "$usajobs_key_file" "$usajobs_email_file" "$webshare_username_file" "$webshare_password_file" "$google_oauth_id_file" "$google_oauth_secret_file" "$github_oauth_id_file" "$github_oauth_secret_file" "$congress_key_file" "$cicero_key_file" "$cloudflare_token_file" "$cloudflare_webhook_secret_file" "$cloudflare_account_file" "$cloudflare_customer_host_file" "$creator_video_enabled_file" "$regulations_key_file" <<'PY'
import json
import pathlib
import re
import sys

config = json.loads(pathlib.Path(sys.argv[1]).read_text())[0]
values = config["Config"].get("Env") or []
lda_key = pathlib.Path(sys.argv[3]).read_text()
fec_key = pathlib.Path(sys.argv[4]).read_text()
openrouter_key = pathlib.Path(sys.argv[5]).read_text()
usajobs_key = pathlib.Path(sys.argv[6]).read_text()
usajobs_email = pathlib.Path(sys.argv[7]).read_text()
webshare_username = pathlib.Path(sys.argv[8]).read_text()
webshare_password = pathlib.Path(sys.argv[9]).read_text()
google_oauth_id = pathlib.Path(sys.argv[10]).read_text()
google_oauth_secret = pathlib.Path(sys.argv[11]).read_text()
github_oauth_id = pathlib.Path(sys.argv[12]).read_text()
github_oauth_secret = pathlib.Path(sys.argv[13]).read_text()
congress_key = pathlib.Path(sys.argv[14]).read_text()
cicero_key = pathlib.Path(sys.argv[15]).read_text()
cloudflare_token = pathlib.Path(sys.argv[16]).read_text()
cloudflare_webhook_secret = pathlib.Path(sys.argv[17]).read_text()
cloudflare_account_id = pathlib.Path(sys.argv[18]).read_text()
cloudflare_customer_host = pathlib.Path(sys.argv[19]).read_text().lower()
creator_video_enabled = pathlib.Path(sys.argv[20]).read_text()
regulations_key = pathlib.Path(sys.argv[21]).read_text()
if not lda_key or any(char in lda_key for char in "\r\n"):
    raise SystemExit("LDA API key is empty or contains unsupported newlines")
if not fec_key or any(char in fec_key for char in "\r\n"):
    raise SystemExit("FEC API key is empty or contains unsupported newlines")
if not regulations_key or any(char in regulations_key for char in "\r\n"):
    raise SystemExit("Regulations.gov API key is empty or contains unsupported newlines")
if not congress_key or any(char in congress_key for char in "\r\n"):
    raise SystemExit("Congress API key is empty or contains unsupported newlines")
if not openrouter_key or any(char in openrouter_key for char in "\r\n"):
    raise SystemExit("OpenRouter API key is empty or contains unsupported newlines")
if not cicero_key or any(char in cicero_key for char in "\r\n"):
    raise SystemExit("Cicero API key is empty or contains unsupported newlines")
for name, value in (
    ("Cloudflare Stream API token", cloudflare_token),
    ("Cloudflare Stream webhook secret", cloudflare_webhook_secret),
):
    if not value or any(char in value for char in "\r\n"):
        raise SystemExit(f"{name} is empty or contains unsupported newlines")
if not re.fullmatch(r"[0-9a-f]{32}", cloudflare_account_id):
    raise SystemExit("Cloudflare account ID is invalid")
if not re.fullmatch(r"[a-z0-9-]+\.cloudflarestream\.com", cloudflare_customer_host):
    raise SystemExit("Cloudflare Stream customer host is invalid")
if creator_video_enabled not in {"0", "1"}:
    raise SystemExit("Creator video feature flag must be 0 or 1")
if not usajobs_key or any(char in usajobs_key for char in "\r\n"):
    raise SystemExit("USAJOBS API key is empty or contains unsupported newlines")
if not usajobs_email or any(char in usajobs_email for char in "\r\n"):
    raise SystemExit("USAJOBS email is empty or contains unsupported newlines")
if bool(webshare_username) != bool(webshare_password):
    raise SystemExit("Both Webshare proxy credentials must be configured together")
if any(char in webshare_username or char in webshare_password for char in "\r\n"):
    raise SystemExit("Webshare proxy credentials contain unsupported newlines")
for name, value in (
    ("Google OAuth client ID", google_oauth_id),
    ("Google OAuth client secret", google_oauth_secret),
    ("GitHub OAuth client ID", github_oauth_id),
    ("GitHub OAuth client secret", github_oauth_secret),
):
    if not value or any(char in value for char in "\r\n"):
        raise SystemExit(f"{name} is empty or contains unsupported newlines")
values = [
    value for value in values
    if not value.startswith((
        "LDA_API_KEY=",
        "FEC_API_KEY=",
        "REGULATIONS_GOV_API_KEY=",
        "API_KEY_CONGRESS=",
        "CONGRESS_API_KEY=",
        "OPENROUTER_API_KEY=",
        "CICERO_API_KEY=",
        "CICERO_API_KEY_FILE=",
        "WTP_CICERO_LOOKUP_ENABLED=",
        "WTP_CICERO_DAILY_CREDIT_LIMIT=",
        "WTP_CIVIC_ADDRESS_CACHE_DAYS=",
        "USAJOBS_API_KEY=",
        "USAJOBS_EMAIL=",
        # The production importer is approved and must not silently
        # inherit a disabled value from an older release.
        "WTP_ENABLE_CONGRESS_LEGISLATION_SYNC=",
        # Congress is derived from the date. Drop any inherited
        # fixed value so production rolls over automatically.
        "WTP_CURRENT_CONGRESS=",
        # Share authenticated sessions across the canonical root,
        # the legacy app host, and sibling civic tools.
        "WTP_COOKIE_DOMAIN=",
        # Domain cutover values must not be inherited from the
        # previous app.wethepeople.place container.
        "CORS_ALLOW_ORIGINS=",
        "WTP_PUBLIC_APP_URL=",
        "WTP_PUBLIC_API_URL=",
        "WTP_PUBLIC_ORIGIN=",
        "WTP_PUBLIC_WEB_ORIGIN=",
        "GOOGLE_OAUTH_CLIENT_ID=",
        "GOOGLE_OAUTH_CLIENT_SECRET=",
        "GITHUB_OAUTH_CLIENT_ID=",
        "GITHUB_OAUTH_CLIENT_SECRET=",
        "CLOUDFLARE_ACCOUNT_ID=",
        "CLOUDFLARE_STREAM_API_TOKEN=",
        "CLOUDFLARE_STREAM_WEBHOOK_SECRET=",
        "CLOUDFLARE_STREAM_CUSTOMER_HOST=",
        "WTP_CREATOR_VIDEO_UPLOADS_ENABLED=",
        "WTP_CREATOR_VIDEO_PLAYBACK_ORIGINS=",
    ))
]
values.append(
    "CORS_ALLOW_ORIGINS="
    "https://wethepeople.place,"
    "https://www.wethepeople.place,"
    "https://app.wethepeople.place"
)
values.append("WTP_COOKIE_DOMAIN=.wethepeople.place")
values.append("WTP_PUBLIC_APP_URL=https://wethepeople.place")
values.append("WTP_PUBLIC_API_URL=https://api.wethepeople.place")
values.append("WTP_PUBLIC_ORIGIN=https://wethepeople.place")
values.append("WTP_PUBLIC_WEB_ORIGIN=https://wethepeople.place")
values.append("WTP_ENABLE_CONGRESS_LEGISLATION_SYNC=1")
values.append(f"LDA_API_KEY={lda_key}")
values.append(f"FEC_API_KEY={fec_key}")
values.append(f"REGULATIONS_GOV_API_KEY={regulations_key}")
values.append(f"CONGRESS_API_KEY={congress_key}")
values.append(f"OPENROUTER_API_KEY={openrouter_key}")
values.append(f"CICERO_API_KEY={cicero_key}")
values.append("WTP_CICERO_LOOKUP_ENABLED=1")
values.append("WTP_CICERO_DAILY_CREDIT_LIMIT=25")
values.append("WTP_CIVIC_ADDRESS_CACHE_DAYS=30")
values.append(f"USAJOBS_API_KEY={usajobs_key}")
values.append(f"USAJOBS_EMAIL={usajobs_email}")
values.append(f"GOOGLE_OAUTH_CLIENT_ID={google_oauth_id}")
values.append(f"GOOGLE_OAUTH_CLIENT_SECRET={google_oauth_secret}")
values.append(f"GITHUB_OAUTH_CLIENT_ID={github_oauth_id}")
values.append(f"GITHUB_OAUTH_CLIENT_SECRET={github_oauth_secret}")
values.append(f"CLOUDFLARE_ACCOUNT_ID={cloudflare_account_id}")
values.append(f"CLOUDFLARE_STREAM_API_TOKEN={cloudflare_token}")
values.append(f"CLOUDFLARE_STREAM_WEBHOOK_SECRET={cloudflare_webhook_secret}")
values.append(f"CLOUDFLARE_STREAM_CUSTOMER_HOST={cloudflare_customer_host}")
values.append(f"WTP_CREATOR_VIDEO_UPLOADS_ENABLED={creator_video_enabled}")
values.append(
    "WTP_CREATOR_VIDEO_PLAYBACK_ORIGINS="
    "https://wethepeople.place,"
    "https://www.wethepeople.place,"
    "https://app.wethepeople.place"
)
if webshare_username:
    values = [
        value for value in values
        if not value.startswith((
            "WEBSHARE_PROXY_USERNAME=",
            "WEBSHARE_PROXY_PASSWORD=",
        ))
    ]
    values.append(f"WEBSHARE_PROXY_USERNAME={webshare_username}")
    values.append(f"WEBSHARE_PROXY_PASSWORD={webshare_password}")
environment = dict(value.split("=", 1) for value in values if "=" in value)
if not (environment.get("API_KEY_CONGRESS") or environment.get("CONGRESS_API_KEY")):
    raise SystemExit("Congress API key is not configured in the production container")
if any("\n" in value or "\r" in value for value in values):
    raise SystemExit("container environment contains unsupported newlines")
pathlib.Path(sys.argv[2]).write_text("\n".join(values) + "\n")
binding = (config["HostConfig"].get("PortBindings") or {}).get("8006/tcp") or []
if len(binding) != 1 or not binding[0].get("HostPort"):
    raise SystemExit("expected one 8006/tcp host binding")
host = binding[0].get("HostIp") or ""
port = binding[0]["HostPort"]
print(f"{host + ':' if host else ''}{port}:8006")
PY
  )"
  chmod 600 "$inspect_file" "$env_file"
  restart_policy="$(docker inspect -f '{{ .HostConfig.RestartPolicy.Name }}' "$api_container")"
  migration_network="$(docker inspect -f '{{ .HostConfig.NetworkMode }}' "$api_container")"
  previous_api_container="$api_container"
  test "$restart_policy" = "unless-stopped"

  # A deploy must be able to activate new importer limits even when an older,
  # unbounded systemd invocation is still running. Stop the timers first so
  # they cannot restart an importer during the long image build and migration
  # window. Remember the active timers so any failed rollout can restore them.
  importer_timers=(
    wtp-congress-legislation-sync.timer
    wtp-house-votes-sync.timer
    wtp-senate-votes-sync.timer
    wtp-creator-video-publisher.timer
  )
  paused_importer_timers=()
  for importer_timer in "${importer_timers[@]}"; do
    if systemctl is-active --quiet "$importer_timer"; then
      paused_importer_timers+=("$importer_timer")
    fi
    systemctl stop "$importer_timer" 2>/dev/null || true
  done
  restore_paused_importer_timers() {
    for importer_timer in "${paused_importer_timers[@]}"; do
      systemctl start "$importer_timer" 2>/dev/null || true
    done
    paused_importer_timers=()
  }
  restore_importer_timers_on_error() {
    code=$?
    trap - ERR
    restore_paused_importer_timers
    exit "$code"
  }
  trap restore_importer_timers_on_error ERR

  for importer_unit in \
    wtp-congress-legislation-sync.service \
    wtp-house-votes-sync.service \
    wtp-senate-votes-sync.service \
    wtp-creator-video-publisher.service; do
    systemctl stop --no-block "$importer_unit" 2>/dev/null || true
  done

  signal_container_importers() {
    local signal_name="$1"
    docker exec "$previous_api_container" /bin/sh -c '
      signal_name="$1"
      for process_path in /proc/[0-9]*; do
        process_id="${process_path##*/}"
        if [ "$process_id" = "1" ]; then
          continue
        fi
        command_line="$(tr "\000" " " < "$process_path/cmdline" 2>/dev/null || true)"
        case "$command_line" in
          *importer-signal*)
            continue
            ;;
          *jobs.sync_donations*|*jobs/sync_donations*|\
          *jobs.sync_congress_legislation*|*jobs/sync_congress_legislation*|\
          *jobs.sync_votes*|*jobs/sync_votes*|\
          *jobs.sync_senate_votes*|*jobs/sync_senate_votes*|\
          *jobs.publish_creator_videos*|*jobs/publish_creator_videos*)
            kill "-$signal_name" "$process_id" 2>/dev/null || true
            ;;
        esac
      done
    ' importer-signal "$signal_name"
  }

  # Stopping the host unit only terminates the docker-exec wrapper. Signal the
  # matching child process inside the old container so SQLite can roll back its
  # current transaction and the bounded release can take over.
  signal_container_importers TERM

  importer_cleared=0
  for attempt in $(seq 1 12); do
    processes="$(docker top "$previous_api_container" -eo pid,args)"
    if ! grep -Eq '[j]obs[./](sync_donations|sync_congress_legislation|sync_votes|sync_senate_votes)' <<< "$processes"; then
      importer_cleared=1
      break
    fi
    echo "Waiting for production importer shutdown ($attempt/12)."
    sleep 10
  done
  if [ "$importer_cleared" != "1" ]; then
    echo "Importer ignored TERM; forcing the exact importer process to stop."
    signal_container_importers KILL
    sleep 2
    processes="$(docker top "$previous_api_container" -eo pid,args)"
    if grep -Eq '[j]obs[./](sync_donations|sync_congress_legislation|sync_votes|sync_senate_votes)' <<< "$processes"; then
      echo "Deploy blocked: importer process survived TERM and KILL."
      exit 1
    fi
  fi

  # Migrations and data preparation run while the current API keeps
  # serving. These jobs are additive/idempotent and share the live
  # SQLite volume. The old application is not stopped first.
  docker run --rm --network "$migration_network" --volumes-from "$previous_api_container" --env-file "$env_file" "$image_tag" python -m jobs.migrate_oauth_identities
  docker run --rm --network "$migration_network" --volumes-from "$previous_api_container" --env-file "$env_file" "$image_tag" python -m jobs.migrate_usernames
  docker run --rm --network "$migration_network" --volumes-from "$previous_api_container" --env-file "$env_file" "$image_tag" python -m jobs.migrate_direct_messaging
  docker run --rm --network "$migration_network" --volumes-from "$previous_api_container" --env-file "$env_file" "$image_tag" python -m jobs.migrate_creator_video_uploads
  docker run --rm --network "$migration_network" --volumes-from "$previous_api_container" --env-file "$env_file" "$image_tag" python -m jobs.migrate_discussion_comment_images
  docker run --rm --network "$migration_network" --volumes-from "$previous_api_container" --env-file "$env_file" "$image_tag" python -m jobs.migrate_community_video_posters
  docker run --rm --network "$migration_network" --volumes-from "$previous_api_container" --env-file "$env_file" "$image_tag" python -m jobs.migrate_facebook_share_video_links
  docker run --rm --network "$migration_network" --volumes-from "$previous_api_container" --env-file "$env_file" "$image_tag" python -m jobs.migrate_discussion_links
  docker run --rm --network "$migration_network" --volumes-from "$previous_api_container" --env-file "$env_file" "$image_tag" python -m jobs.backfill_community_video_posters --limit 100 --workers 4
  docker run --rm --network "$migration_network" --volumes-from "$previous_api_container" --env-file "$env_file" "$image_tag" python -m jobs.migrate_act_contact_actions
  docker run --rm --network "$migration_network" --volumes-from "$previous_api_container" --env-file "$env_file" "$image_tag" python -m jobs.migrate_community_agenda_topics
  docker run --rm --network "$migration_network" --volumes-from "$previous_api_container" --env-file "$env_file" "$image_tag" python -m jobs.migrate_agenda_proposals
  docker run --rm --network "$migration_network" --volumes-from "$previous_api_container" --env-file "$env_file" "$image_tag" python -m jobs.migrate_agenda_importance_votes
  docker run --rm --network "$migration_network" --volumes-from "$previous_api_container" --env-file "$env_file" "$image_tag" python -m jobs.migrate_promise_evidence_reviews
  docker run --rm --network "$migration_network" --volumes-from "$previous_api_container" --env-file "$env_file" "$image_tag" python -m jobs.migrate_community_forecasts
  docker run --rm --network "$migration_network" --volumes-from "$previous_api_container" --env-file "$env_file" "$image_tag" python -m jobs.migrate_government_directory
  docker run --rm --network "$migration_network" --volumes-from "$previous_api_container" --env-file "$env_file" "$image_tag" python -m jobs.migrate_system_event_source_controls
  docker run --rm --network "$migration_network" --volumes-from "$previous_api_container" --env-file "$env_file" "$image_tag" python -m jobs.backfill_government_system_events
  docker run --rm --network "$migration_network" --volumes-from "$previous_api_container" --env-file "$env_file" "$image_tag" python jobs/seed_promises.py
  docker run --rm --network "$migration_network" --volumes-from "$previous_api_container" --env-file "$env_file" "$image_tag" python -m jobs.reconcile_phase4_system_events --apply --candidate-limit 1000 --public-limit 2 --backfill-status backfilled
  docker run --rm --network "$migration_network" --volumes-from "$previous_api_container" --env-file "$env_file" "$image_tag" python -m jobs.reconcile_phase5_system_events --apply --candidate-limit 500 --public-limit 2 --backfill-status backfilled
  docker run --rm --network "$migration_network" --volumes-from "$previous_api_container" --env-file "$env_file" "$image_tag" python jobs/rebuild_search_index.py

  docker network inspect "$api_network" > /dev/null 2>&1 || docker network create "$api_network" > /dev/null
  if ! docker inspect -f '{{json .NetworkSettings.Networks}}' "$previous_api_container" | grep -Fq "\"$api_network\""; then
    docker network connect "$api_network" "$previous_api_container"
  fi

  candidate_container="wtp-api-release-$short_target"
  if docker inspect "$candidate_container" > /dev/null 2>&1; then
    if [ "$candidate_container" = "$previous_api_container" ]; then
      candidate_container="${candidate_container}-refresh-$(date +%s)"
      echo "Refreshing the active revision as $candidate_container to apply updated runtime configuration"
    else
      docker rm -f "$candidate_container" > /dev/null
    fi
  fi
  docker run --detach \
    --name "$candidate_container" \
    --restart "$restart_policy" \
    --network "$api_network" \
    --volumes-from "$previous_api_container" \
    --env-file "$env_file" \
    --env DISABLE_STARTUP_FETCH=1 \
    "$image_tag" > /dev/null

  candidate_healthy=0
  for attempt in $(seq 1 18); do
    if docker exec "$candidate_container" python -c \
      "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8006/health', timeout=4).read()" > /dev/null 2>&1; then
      echo "Candidate health check passed on attempt $attempt"
      candidate_healthy=1
      break
    fi
    sleep 5
  done
  test "$candidate_healthy" = "1"

  # The generic health route does not touch Agenda tables. Exercise the
  # signed-out Agenda route against the candidate before the proxy can switch,
  # and require every native topic from the fixture plus the four supplemental
  # topics to be present. Approved member topics may increase the total.
  docker exec -i "$candidate_container" python - <<'PY'
import json
import urllib.request

from jobs.load_agenda_priorities import AGENDA_FIXTURE_PATH
from services.community_agenda import ADDITIONAL_AGENDA_TOPICS

with urllib.request.urlopen("http://127.0.0.1:8006/issues", timeout=10) as response:
    agenda = json.load(response)
fixture = json.loads(AGENDA_FIXTURE_PATH.read_text(encoding="utf-8"))
expected = {str(item["slug"]) for item in fixture["items"]}
expected.update(str(item["slug"]) for item in ADDITIONAL_AGENDA_TOPICS)
actual = {str(item["slug"]) for item in agenda["items"]}
missing = sorted(expected - actual)
if missing:
    raise SystemExit(f"Candidate signed-out Agenda is missing topics: {missing}")
if agenda["total"] != len(agenda["items"]):
    raise SystemExit("Candidate Agenda total does not match returned items")
print(f"Candidate signed-out Agenda verified ({len(expected)} native topics)")
PY

  install -d -m 0755 "$proxy_state_dir"
  write_proxy_target() {
    local target_name="$1"
    local temporary_target
    temporary_target="$(mktemp "$proxy_state_dir/target.XXXXXX")"
    printf '%s\n' "$target_name" > "$temporary_target"
    chmod 0644 "$temporary_target"
    mv -f "$temporary_target" "$proxy_target_file"
  }

  proxy_preexisting=0
  if docker inspect "$proxy_container" > /dev/null 2>&1; then
    proxy_preexisting=1
  fi
  rollback_needed=1
  rollback() {
    code=$?
    if [ "$rollback_needed" = "1" ]; then
      echo "Blue/green deployment failed; restoring $previous_api_container" >&2
      if [ "$proxy_preexisting" = "1" ]; then
        docker start "$previous_api_container" > /dev/null 2>&1 || true
        write_proxy_target "$previous_api_container"
      else
        docker rm -f "$proxy_container" > /dev/null 2>&1 || true
        docker start "$previous_api_container" > /dev/null 2>&1 || true
      fi
      docker rm -f "$candidate_container" > /dev/null 2>&1 || true
    fi
    restore_paused_importer_timers
    rm -f "$inspect_file" "$env_file"
    exit "$code"
  }
  trap rollback ERR

  if [ "$proxy_preexisting" = "1" ]; then
    # Atomic rename: new TCP connections immediately resolve the new
    # target while established connections continue draining through
    # the previous release container.
    write_proxy_target "$candidate_container"
  else
    # One-time bootstrap: replace the legacy direct port binding with
    # the permanent proxy. All later releases use the zero-downtime
    # branch above and never release the public port.
    docker stop "$previous_api_container" > /dev/null
    write_proxy_target "$candidate_container"
    docker run --detach \
      --name "$proxy_container" \
      --restart unless-stopped \
      --network "$api_network" \
      --publish "$port_spec" \
      --volume "$proxy_state_dir:/run/wtp-api-proxy:ro" \
      "$image_tag" python /app/deploy/tcp_proxy.py > /dev/null
  fi

  public_healthy=0
  for attempt in $(seq 1 18); do
    if curl --fail --silent --show-error http://127.0.0.1:8006/health > /dev/null; then
      echo "Blue/green health check passed on attempt $attempt"
      public_healthy=1
      break
    fi
    sleep 2
  done
  test "$public_healthy" = "1"

  api_container="$candidate_container"
  git -C "$checkout" switch --detach "$target" > /dev/null

  # Take an online SQLite backup before activating any importer.
  # sqlite3.Connection.backup() is safe while the API is serving.
  backup_path="$(docker exec -i "$api_container" python - <<'PY'
from datetime import datetime, timezone
from pathlib import Path
import sqlite3

from models.database import engine

if engine.url.get_backend_name() != "sqlite":
    raise SystemExit("legislative activity activation expects SQLite")
database = Path(engine.url.database).resolve()
backup_dir = database.parent / "backups"
backup_dir.mkdir(parents=True, exist_ok=True)
# Remove interrupted copies, discard corrupt backups, and keep
# only the newest verified backup. A fresh copy is written to a
# temporary file and atomically promoted after quick_check passes.
for stale in backup_dir.glob("pre-legislative-activity-sync-*.tmp"):
    stale.unlink(missing_ok=True)
valid_backups = []
for candidate in backup_dir.glob("pre-legislative-activity-sync-*.db"):
    try:
        probe = sqlite3.connect(candidate)
        result = probe.execute("PRAGMA quick_check").fetchone()
    except sqlite3.DatabaseError:
        result = None
    finally:
        if "probe" in locals():
            probe.close()
            del probe
    if result and result[0] == "ok":
        valid_backups.append(candidate)
    else:
        candidate.unlink(missing_ok=True)
for stale in sorted(valid_backups, key=lambda item: item.stat().st_mtime, reverse=True)[1:]:
    stale.unlink()

destination = backup_dir / (
    "pre-legislative-activity-sync-"
    + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    + ".db"
)
temporary = destination.with_suffix(".tmp")
source = sqlite3.connect(database)
check = source.execute("PRAGMA quick_check").fetchone()
if not check or check[0] != "ok":
    source.close()
    raise SystemExit(f"SQLite quick_check failed: {check}")
target = sqlite3.connect(temporary)
try:
    source.backup(target)
    copied_check = target.execute("PRAGMA quick_check").fetchone()
    if not copied_check or copied_check[0] != "ok":
        raise SystemExit(f"backup quick_check failed: {copied_check}")
except BaseException:
    target.close()
    source.close()
    temporary.unlink(missing_ok=True)
    raise
else:
    target.close()
    source.close()
    temporary.replace(destination)
print(destination)
PY
  )"
  test -n "$backup_path"
  echo "activity_sync_backup=$backup_path"

  unit_dir="/etc/systemd/system"
  activity_units=(
    wtp-congress-legislation-sync.service
    wtp-congress-legislation-sync.timer
    wtp-house-votes-sync.service
    wtp-house-votes-sync.timer
    wtp-creator-video-publisher.service
    wtp-creator-video-publisher.timer
  )
  for unit in "${activity_units[@]}"; do
    install -m 0644 "$release/deploy/$unit" "$unit_dir/$unit"
  done
  systemd-analyze verify "${activity_units[@]/#/$unit_dir/}"
  # The legacy Senate timer calls GovTrack's retired API. Official Senate XML
  # now runs in a bounded GitHub Actions job because senate.gov blocks this host.
  systemctl disable --now wtp-senate-votes-sync.timer 2>/dev/null || true
  systemctl stop wtp-senate-votes-sync.service 2>/dev/null || true
  systemctl reset-failed wtp-senate-votes-sync.service 2>/dev/null || true
  systemctl daemon-reload

  activity_timers=(
    wtp-congress-legislation-sync.timer
    wtp-house-votes-sync.timer
    wtp-creator-video-publisher.timer
  )
  systemctl enable --now "${activity_timers[@]}"
  for timer in "${activity_timers[@]}"; do
    systemctl is-enabled --quiet "$timer"
    systemctl is-active --quiet "$timer"
  done
  paused_importer_timers=()

  # Catch up in the background, one writer at a time. Each service
  # also shares the same flock, so timer overlap cannot create a
  # second SQLite writer.
  congress_previous_start="$(systemctl show wtp-congress-legislation-sync.service \
    --property=ExecMainStartTimestampMonotonic --value)"
  systemctl reset-failed wtp-congress-legislation-sync.service || true
  catchup_unit="wtp-legislative-activity-catchup-$(date +%s)"
  systemd-run --unit "$catchup_unit" --collect /bin/bash -lc \
    'set -euo pipefail
     systemctl start wtp-congress-legislation-sync.service
     systemctl start wtp-house-votes-sync.service
     systemctl start wtp-creator-video-publisher.service'
  echo "activity_sync_catchup_unit=$catchup_unit"

  # Confirm that this deployment started a new Congress importer invocation.
  # Only non-secret systemd state is emitted on failure.
  congress_sync_started=0
  for attempt in $(seq 1 20); do
    congress_current_start="$(systemctl show wtp-congress-legislation-sync.service \
      --property=ExecMainStartTimestampMonotonic --value)"
    if [ "$congress_current_start" != "$congress_previous_start" ] \
      && [ "$congress_current_start" != "0" ]; then
      congress_active_state="$(systemctl show wtp-congress-legislation-sync.service \
        --property=ActiveState --value)"
      congress_result="$(systemctl show wtp-congress-legislation-sync.service \
        --property=Result --value)"
      congress_exec_status="$(systemctl show wtp-congress-legislation-sync.service \
        --property=ExecMainStatus --value)"
      if [ "$congress_active_state" = "failed" ]; then
        systemctl show wtp-congress-legislation-sync.service \
          --property=ActiveState,SubState,Result,ExecMainCode,ExecMainStatus \
          --no-pager
        exit 1
      fi
      if [ "$congress_active_state" = "active" ] \
        || [ "$congress_active_state" = "activating" ] \
        || { [ "$congress_active_state" = "inactive" ] \
          && [ "$congress_result" = "success" ] \
          && [ "$congress_exec_status" = "0" ]; }; then
        congress_sync_started=1
        break
      fi
    fi
    sleep 1
  done
  test "$congress_sync_started" = "1"
  echo "activity_sync_congress_state=$congress_active_state"

  # Catch posts written by the old API while the new container started.
  docker exec "$api_container" python -m jobs.migrate_discussion_links

  # The new release is healthy and all post-cutover work passed.
  # Stop the drained predecessor only now, retaining it for a fast
  # manual rollback. Cleanup failure must not disturb the live API.
  rollback_needed=0
  trap - ERR
  previous_id="$(docker inspect -f '{{ .Id }}' "$previous_api_container" | cut -c1-12)"
  previous_container="wtp-api-rollback-$previous_id"
  if docker stop "$previous_api_container" > /dev/null 2>&1; then
    if [ "$previous_api_container" != "$previous_container" ]; then
      docker rename "$previous_api_container" "$previous_container" > /dev/null 2>&1 || \
        echo "::warning::Could not rename drained API container"
    fi
  else
    echo "::warning::Could not stop drained API container"
    previous_container="$previous_api_container"
  fi
  rm -f "$inspect_file" "$env_file"
  echo "deployed_sha=$target"
  echo "active_container=$api_container"
  echo "rollback_container=$previous_container"
REMOTE
