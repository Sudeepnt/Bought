#!/usr/bin/env bash
# Sets up (or updates) Bought on a fresh Ubuntu 24.04 VPS. Run as root from the checkout at /srv/bought:
#
#   BOUGHT_DOMAIN=bought.example ./deploy/setup.sh
#
# Safe to run again: it updates packages, dependencies and services and restarts them.
# It never touches /etc/bought/bought.env once it exists (keys live there), nor pipeline/data (the databases).
set -euo pipefail

ROOT=/srv/bought
MODELS=$ROOT/models
DOMAIN=${BOUGHT_DOMAIN:?set BOUGHT_DOMAIN to the site address, e.g. bought.example}
cd "$ROOT"
[ "$(id -u)" = 0 ] || { echo "run as root"; exit 1; }

say() { printf '\n== %s\n' "$*"; }

say "system packages"
apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-dev ffmpeg potrace git curl ca-certificates gnupg debian-keyring debian-archive-keyring apt-transport-https brotli sqlite3 \
  ufw fail2ban unattended-upgrades qrencode >/dev/null
if ! command -v node >/dev/null || ! node -e 'process.exit(+process.versions.node.split(".")[0] >= 22 ? 0 : 1)'; then
  curl -fsSL https://deb.nodesource.com/setup_22.x | bash - >/dev/null
  apt-get install -y -qq nodejs >/dev/null
fi
if ! command -v caddy >/dev/null; then
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' > /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -qq && apt-get install -y -qq caddy >/dev/null
fi

say "security updates install themselves"
echo 'APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";' > /etc/apt/apt.conf.d/20auto-upgrades
systemctl enable --now unattended-upgrades >/dev/null

say "firewall: only the web (80, 443) and SSH, which is rate-limited"
SSH_PORT=$(sshd -T 2>/dev/null | awk '/^port /{print $2; exit}'); SSH_PORT=${SSH_PORT:-22}
ufw --force default deny incoming >/dev/null
ufw --force default allow outgoing >/dev/null
ufw limit "$SSH_PORT/tcp" >/dev/null
ufw allow 80/tcp >/dev/null
ufw allow 443/tcp >/dev/null
ufw allow 443/udp >/dev/null            # HTTP/3
ufw --force enable >/dev/null
systemctl enable --now fail2ban >/dev/null

say "SSH: keys only"
if ls /root/.ssh/authorized_keys /home/*/.ssh/authorized_keys 2>/dev/null | xargs -r grep -lE '^(ssh-|ecdsa-|sk-)' >/dev/null 2>&1; then
  cat > /etc/ssh/sshd_config.d/10-bought.conf <<'SSHD'
# deploy/setup.sh: passwords can't be guessed if there are none to guess
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin prohibit-password
PermitEmptyPasswords no
MaxAuthTries 3
LoginGraceTime 20
X11Forwarding no
AllowAgentForwarding no
# -L only: the desk is reached through a local tunnel
AllowTcpForwarding local
SSHD
  sshd -t && systemctl reload ssh
else
  echo "No SSH key is set up for any account, so password sign-in is left on (to not lock you out)."
  echo "Add your key to ~/.ssh/authorized_keys and run this script again."
fi

say "service user"
id bought >/dev/null 2>&1 || useradd --system --home-dir "$ROOT" --shell /usr/sbin/nologin bought
mkdir -p "$MODELS" "$ROOT/backups" "$ROOT/pipeline/data" "$ROOT/pipeline/out" "$ROOT/public/issues" /etc/bought /var/log/caddy
chown -R bought:bought "$ROOT"
chown caddy:caddy /var/log/caddy
# Caddy reads public/ through the group; the databases, secrets and backups stay the service's alone
usermod -aG bought caddy
chmod 750 "$ROOT"
chmod 700 "$ROOT/pipeline/data" "$ROOT/backups"
git config --global --get-all safe.directory | grep -qx "$ROOT" || git config --global --add safe.directory "$ROOT"   # root can still git pull

as_bought() { sudo -u bought -H env BOUGHT_HOME="$MODELS" PLAYWRIGHT_BROWSERS_PATH="$MODELS/ms-playwright" "$@"; }

say "python: site, admin, funnel"
[ -x .venv/bin/python ] || as_bought python3 -m venv .venv
as_bought .venv/bin/pip install -q --upgrade pip
as_bought .venv/bin/pip install -q -r pipeline/requirements.lock

say "python: voice and translation models' runtime"
# kokoro-onnx supports Python 3.10 to 3.13 only; Ubuntu 26.04 ships 3.14 and has no older package, so use a standalone 3.12 (uv from PyPI)
MODELS_PY=/opt/python/cpython-3.12-linux-x86_64-gnu/bin/python3.12
if [ ! -x "$MODELS_PY" ] && ! python3 -c 'import sys; sys.exit(0 if sys.version_info < (3, 14) else 1)'; then
  python3 -m venv /opt/uvenv && /opt/uvenv/bin/pip install -q uv
  UV_PYTHON_INSTALL_DIR=/opt/python /opt/uvenv/bin/uv python install 3.12
  chmod -R a+rX /opt/python
fi
[ -x "$MODELS_PY" ] || MODELS_PY=python3
[ -x "$MODELS/tts/venv/bin/python" ] || as_bought "$MODELS_PY" -m venv "$MODELS/tts/venv"
as_bought "$MODELS/tts/venv/bin/pip" install -q --upgrade pip
as_bought "$MODELS/tts/venv/bin/pip" install -q -r pipeline/requirements-models.lock

say "node: the explainer renderer, ads backend, the page (web/, Next.js), Chromium"
as_bought npm ci --no-audit --no-fund
as_bought npm --prefix backend ci --no-audit --no-fund
as_bought npm --prefix web ci --no-audit --no-fund
as_bought env NEXT_TELEMETRY_DISABLED=1 npm --prefix web run build    # without a build the server keeps serving public/index.html
npx --yes playwright-core install-deps chromium >/dev/null
as_bought npx playwright-core install chromium

say "country list for the sign-up form (a missing list only means the form falls back to the browser's region)"
[ -f pipeline/data/geo/country.bin ] || as_bought .venv/bin/python -m pipeline.geo update || echo "could not download the country list: run: .venv/bin/python -m pipeline.geo update"

say "models"
missing=0
for f in tts/kokoro-v1.0.int8.onnx tts/voices-v1.0.bin m2m100_ct2/model.bin; do
  [ -s "$MODELS/$f" ] || { echo "missing: $MODELS/$f"; missing=1; }
done
if [ $missing = 1 ]; then
  echo "Copy the models from the laptop that has them, then run this again:"
  echo "  rsync -a ~/.cache/bought/tts/kokoro-v1.0.int8.onnx ~/.cache/bought/tts/voices-v1.0.bin root@$DOMAIN:$MODELS/tts/"
  echo "  rsync -a ~/.cache/bought/m2m100_ct2 root@$DOMAIN:$MODELS/"
  echo "The site runs without them; making videos, audio and translations needs them."
fi

say "precompressed copies of the big static files (Caddy serves .br/.gz when the browser accepts them)"
find public/js public/fonts public/styles.css -type f \( -name '*.js' -o -name '*.css' \) | while read -r f; do
  [ "$f.gz" -nt "$f" ] || gzip -9 -k -f "$f"
  [ "$f.br" -nt "$f" ] || brotli -q 11 -f -o "$f.br" "$f"
done
chown -R bought:bought public

say "settings file"
if [ ! -f /etc/bought/bought.env ]; then
  {
    echo "# Bought's settings and keys. Only root and the service read this file."
    echo "SITE_URL=https://$DOMAIN"
    echo "APP_ORIGIN=https://$DOMAIN"
    echo "BOUGHT_ADMIN_PASSWORD=$(head -c 24 /dev/urandom | base64 | tr -d '/+=')"
    echo "CRON_SECRET=$(head -c 32 /dev/urandom | base64 | tr -d '/+=')"
    echo "# Email (pipeline/mailer.py)"
    echo "BOUGHT_SMTP_HOST="
    echo "BOUGHT_SMTP_PORT=587"
    echo "BOUGHT_SMTP_USER="
    echo "BOUGHT_SMTP_PASS="
    echo "BOUGHT_SMTP_FROM="
    echo "# Media and ads: fill these from backend/.env.example (Cloudflare R2, Supabase, Upstash, Stripe, Razorpay)."
    grep -E '^[A-Z_]+=' backend/.env.example | grep -vE '^(APP_ORIGIN|CRON_SECRET)=' | sed 's/=.*/=/'
  } > /etc/bought/bought.env
  echo "wrote /etc/bought/bought.env: the admin password is in it"
fi
if ! grep -q '^BOUGHT_ADMIN_AUTH_MODE=password$' /etc/bought/bought.env && ! grep -q '^BOUGHT_ADMIN_TOTP=.' /etc/bought/bought.env; then
  sed -i '/^BOUGHT_ADMIN_TOTP=/d' /etc/bought/bought.env
  echo "BOUGHT_ADMIN_TOTP=$(.venv/bin/python -c 'from pipeline.security import new_totp_secret; print(new_totp_secret())')" >> /etc/bought/bought.env
  NEW_TOTP=1
fi
# Explicitly allow the canonical HTTPS Admin host; configured password/authenticator protections remain in place.
if ! grep -q '^BOUGHT_DESK_HOSTNAMES=' /etc/bought/bought.env; then
  echo "BOUGHT_DESK_HOSTNAMES=$DOMAIN" >> /etc/bought/bought.env
fi
# systemd reads this file as root before the service starts, so nobody else needs to
chown root:root /etc/bought/bought.env
chmod 600 /etc/bought/bought.env

if [ ! -f /etc/bought/editor.env ]; then
  printf '%s\n' '# The AI editor (pipeline/production/access.py, PRODUCTION.md). Empty = no AI access, nothing is spent.' \
    'BOUGHT_EDITOR=' 'BOUGHT_EDITOR_BILLING=' 'BOUGHT_EDITOR_PAID_OK=' 'BOUGHT_EDITOR_MAX_USD=' > /etc/bought/editor.env
fi
chown root:root /etc/bought/editor.env
chmod 600 /etc/bought/editor.env

say "services"
install -m 644 deploy/bought.service deploy/bought-bluesky.service deploy/bought-backup.service deploy/bought-backup.timer deploy/bought-mail.service deploy/bought-mail.timer deploy/bought-prepare.service deploy/bought-prepare.timer deploy/bought-production.service deploy/bought-production.timer deploy/bought-social.service deploy/bought-social.timer /etc/systemd/system/
install -m 644 deploy/Caddyfile /etc/caddy/Caddyfile
[ ! -f /usr/local/sbin/bought-deploy ] || install -m 755 deploy/release.sh /usr/local/sbin/bought-deploy   # once deploy/setup-autodeploy.sh has run
mkdir -p /etc/systemd/system/caddy.service.d
printf '[Service]\nEnvironment=BOUGHT_DOMAIN=%s\nEnvironment=BOUGHT_ROOT=%s\n' "$DOMAIN" "$ROOT" > /etc/systemd/system/caddy.service.d/bought.conf
systemctl daemon-reload
systemctl enable --now bought.service bought-bluesky.service bought-backup.timer bought-mail.timer bought-prepare.timer bought-production.timer bought-social.timer caddy >/dev/null
systemctl restart bought.service bought-bluesky.service
systemctl restart caddy            # a restart, not a reload: Caddy must pick up its new group to read public/

say "check"
for i in $(seq 1 30); do curl -fsS http://127.0.0.1:8000/healthz >/dev/null 2>&1 && break; sleep 1; done
curl -fsS http://127.0.0.1:8000/healthz && echo
echo "Site: https://$DOMAIN/   Logs: journalctl -u bought -f"
cat <<DESK

The authenticated desk is at https://$DOMAIN/admin/ and the email lists at
https://$DOMAIN/admin/email . Sign in with BOUGHT_ADMIN_PASSWORD (in
/etc/bought/bought.env), plus an authenticator code only when configured. The backend stays bound
to 127.0.0.1:8100. SSH tunnels and Tailscale remain available as private routes.
DESK
if [ "${NEW_TOTP:-0}" = 1 ]; then
  SECRET=$(grep '^BOUGHT_ADMIN_TOTP=' /etc/bought/bought.env | cut -d= -f2)
  URI="otpauth://totp/Bought:desk?secret=$SECRET&issuer=Bought&digits=6&period=30"
  echo "Add the desk to your authenticator app (Google Authenticator, 1Password, Authy) by scanning this. It is shown only now:"
  qrencode -t ANSIUTF8 "$URI"
  echo "or type the key: $SECRET"
fi
