#!/usr/bin/env bash
# Puts one tested commit of main live on the VPS. deploy/setup-autodeploy.sh installs it as /usr/local/sbin/bought-deploy, and
# the "deploy" job in .github/workflows/test.yml calls it over SSH:   bought-deploy <40-character commit> | check
#
# It waits until nothing is being made, published or sent, refuses rather than overwrite edits made on the server, and puts the
# previous version back if the new one does not answer. It never touches keys, databases, issues or systemd units.
# What it prints ends up in a public log, so details go to $LOG only.
set -Eeuo pipefail

ROOT=${BOUGHT_ROOT:-/srv/bought}
OWNER=${BOUGHT_USER:-bought}
LOG=${BOUGHT_DEPLOY_LOG:-/var/log/bought-deploy.log}
LOCK=${BOUGHT_DEPLOY_LOCK:-/run/bought-deploy.lock}
WAIT=${BOUGHT_DEPLOY_WAIT:-2400}            # seconds to wait for a quiet moment
TRIES=${BOUGHT_DEPLOY_TRIES:-60}            # seconds to wait for the new version to answer
MODELS=$ROOT/models
KEPT=$ROOT/backups/web-before-deploy
TIMERS=(bought-prepare.timer bought-production.timer bought-mail.timer bought-social.timer bought-backup.timer)
WORKERS=(bought-prepare.service bought-production.service bought-mail.service bought-social.service bought-backup.service)

[ "$(id -u)" = 0 ] || { echo "run as root"; exit 1; }
umask 077
trap '' HUP PIPE                             # a dropped connection must not leave a deploy half done
exec 3>&1 >>"$LOG" 2>&1
say() { echo "== $(date -u +%FT%TZ) $*"; echo "$*" >&3 || true; }
stop() { say "STOPPED: $*"; told=1; exit 1; }
told='' code=0

as_bought() { sudo -u "$OWNER" -H sh -c 'umask 022; exec "$@"' sh env BOUGHT_HOME="$MODELS" PLAYWRIGHT_BROWSERS_PATH="$MODELS/ms-playwright" NEXT_TELEMETRY_DISABLED=1 nice -n 10 "$@"; }
repo() { sudo -u "$OWNER" -H git -C "$ROOT" "$@"; }

WANT=${1:-}
[[ $WANT = check || $WANT =~ ^[0-9a-f]{40}$ ]] || stop "expected a full commit id"
exec 9>"$LOCK"
flock -n 9 || stop "another deploy is running"
cd "$ROOT"

repo fetch -q origin main || stop "could not fetch main from GitHub"
[ "$WANT" != check ] || WANT=$(repo rev-parse origin/main)
BEFORE=$(repo rev-parse HEAD)
repo merge-base --is-ancestor "$WANT" origin/main || stop "that commit is not on main"
[ "$(repo symbolic-ref -q --short HEAD)" = main ] || stop "the server's checkout is not on main"
if [ -n "$(repo status --porcelain --untracked-files=no)" ]; then
  repo status --short --untracked-files=no
  stop "the server has edits that are not in Git. See them with: git -C $ROOT status"
fi
if repo merge-base --is-ancestor "$WANT" HEAD; then say "already live: ${BEFORE:0:7}"; exit 0; fi
repo merge-base --is-ancestor HEAD "$WANT" || stop "the server has commits that are not on main"
changed() { ! repo diff --quiet "$BEFORE" "$WANT" -- "$@"; }
! changed deploy ':!deploy/backup.py' || stop "this version changes the server's own setup (deploy/). Pull it and run deploy/setup.sh by hand"
# Git may replace ignored files at newly tracked paths. Preserve those too.
while IFS= read -r -d '' file; do
  [ ! -e "$file" ] && [ ! -L "$file" ] || stop "a new tracked path already exists on the server; preserve it before deploying"
done < <(repo diff --name-only --diff-filter=A -z "$BEFORE" "$WANT")
if [ "${1:-}" = check ]; then say "ready: ${BEFORE:0:7} can move to ${WANT:0:7}"; exit 0; fi

busy() {                                     # prints why now is a bad time, or nothing
  local now unit pid group command
  now=$((10#$(TZ=Pacific/Chatham date +%H%M)))
  if [ $now -ge 840 ] && [ $now -lt 910 ]; then echo "the daily release is due"; return; fi
  for unit in "${WORKERS[@]}"; do
    case $(systemctl show -p ActiveState --value "$unit") in active|activating|deactivating) echo "$unit is working"; return ;; esac
  done
  if [ -f pipeline/data/desk.db ] && [ "$(sudo -u "$OWNER" sqlite3 -cmd '.timeout 5000' pipeline/data/desk.db "SELECT count(*) FROM jobs WHERE status='running'")" != 0 ]; then
    echo "a desk job is running"; return
  fi
  for pid in $(pgrep -u "$OWNER" || true); do      # a render or an editorial run started by hand
    group=$(cat "/proc/$pid/cgroup" 2>/dev/null) || continue
    command=$(tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null) || continue
    case $group in
      */bought-bluesky.service*) ;;
      */bought.service*)
        case $command in
          *" -m pipeline serve "*|*"--import tsx server.ts"*|*"next-server "*|*"next start "*|*"/esbuild "*) ;;
          *) echo "background work is running"; return ;;
        esac ;;
      *) echo "background work is running"; return ;;
    esac
  done
}

PAUSED=()
pause() { local t; for t in "${TIMERS[@]}"; do if systemctl is-active --quiet "$t"; then PAUSED+=("$t"); systemctl stop "$t"; fi; done; }
resume() { [ ${#PAUSED[@]} = 0 ] || systemctl start "${PAUSED[@]}"; PAUSED=(); }
cleanup() {
  code=$?
  [ "${MARKED:-}" != 1 ] || rm -f "$ROOT/.deploying"
  resume
  [ "$code" = 0 ] || [ -n "$told" ] || say "STOPPED: an unexpected error. See $LOG on the server"
}
trap cleanup EXIT
[ ! -e "$ROOT/.deploying" ] || stop "a maintenance marker already exists; check the previous deploy on the server"
# Existing jobs can finish, but the desk clock must not start another job or release.
install -m 644 /dev/null "$ROOT/.deploying"
MARKED=1

said='' deadline=$((SECONDS + WAIT))
while :; do
  why=$(busy)
  if [ -z "$why" ]; then
    pause
    why=$(busy)
    [ -n "$why" ] || break
    resume
  fi
  [ $SECONDS -lt $deadline ] || stop "still busy ($why). Nothing changed; run the deploy again later"
  [ "$why" = "$said" ] || say "waiting: $why"
  said=$why
  sleep 5
done

install_changed() {                          # what differs between the two versions, whichever way we are going
  local f
  if changed pipeline/requirements.lock; then as_bought .venv/bin/pip install -q -r pipeline/requirements.lock; fi
  if changed pipeline/requirements-models.lock; then as_bought "$MODELS/tts/venv/bin/pip" install -q -r pipeline/requirements-models.lock; fi
  if changed package.json package-lock.json; then as_bought npm ci --no-audit --no-fund; as_bought npx playwright-core install chromium; fi
  if changed backend/package.json backend/package-lock.json; then as_bought npm --prefix backend ci --no-audit --no-fund; fi
  if changed web/package.json web/package-lock.json; then as_bought npm --prefix web ci --no-audit --no-fund; fi
  while read -r f; do
    # Regenerate even after rollback: an older source may have a newer bad .br/.gz.
    as_bought gzip -9 -k -f "$f"
    as_bought brotli -q 11 -f -o "$f.br" "$f"
  done < <(find public/js public/fonts public/styles.css -type f \( -name '*.js' -o -name '*.css' \))
}

restart_and_check() {
  local i
  systemctl restart bought.service
  systemctl try-restart bought-bluesky.service
  for ((i = 0; i < TRIES; i++)); do
    if curl -fsS -m 5 -o /dev/null http://127.0.0.1:8000/healthz && curl -fsS -m 10 -o /dev/null http://127.0.0.1:8000/ &&
       curl -fsS -m 5 -o /dev/null http://127.0.0.1:8100/admin/login; then return 0; fi
    sleep 1
  done
  return 1
}

go_back() {
  trap - ERR INT TERM
  set +e
  say "the new version failed, putting ${BEFORE:0:7} back"
  repo reset -q --hard "$BEFORE"             # nothing to lose: the checkout was clean when we started
  install_changed
  if [ -d "$KEPT" ]; then rm -rf web/.next; mv "$KEPT" web/.next; fi
  if restart_and_check; then stop "${WANT:0:7} did not work. ${BEFORE:0:7} is live again"; fi
  stop "${WANT:0:7} did not work and ${BEFORE:0:7} is not answering either: sign in to the server now"
}

say "deploying ${WANT:0:7} (now ${BEFORE:0:7})"
rm -rf "$KEPT"
trap go_back ERR
trap go_back INT TERM
systemctl stop bought.service
repo merge -q --ff-only "$WANT"
install_changed
if changed web; then
  if [ -d web/.next ]; then as_bought cp -a web/.next "$KEPT"; fi
  as_bought npm --prefix web run build
fi
restart_and_check
trap - ERR
rm -rf "$KEPT"
say "live: ${WANT:0:7}"
