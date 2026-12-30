#!/usr/bin/env bash
# One-time: lets GitHub Actions put tested commits of main live. Run as root on the VPS, from an up-to-date /srv/bought:
#
#   BOUGHT_DOMAIN=bought.example ./deploy/setup-autodeploy.sh
#
# It makes a "bought-deploy" account whose key can only run deploy/release.sh.
# Supply BOUGHT_DEPLOY_PUBLIC_KEY_FILE to install a key generated on the configuring machine.
# Otherwise the private key is saved, never printed, in BOUGHT_DEPLOY_KEY_OUTPUT (default /root/bought-github-deploy.key).
# Run it again to replace the key. Disable deployments with BOUGHT_AUTO_DEPLOY=off in GitHub.
set -euo pipefail

DOMAIN=${BOUGHT_DOMAIN:?set BOUGHT_DOMAIN to the site address, e.g. bought.example}
[ "$(id -u)" = 0 ] || { echo "run as root"; exit 1; }
cd /srv/bought

install -m 755 -o root -g root deploy/release.sh /usr/local/sbin/bought-deploy
id bought-deploy >/dev/null 2>&1 || useradd --system --create-home --home-dir /var/lib/bought-deploy --shell /bin/sh bought-deploy
printf 'bought-deploy ALL=(root) NOPASSWD: /usr/local/sbin/bought-deploy\n' > /etc/sudoers.d/bought-deploy.new
chmod 440 /etc/sudoers.d/bought-deploy.new
visudo -cqf /etc/sudoers.d/bought-deploy.new
mv /etc/sudoers.d/bought-deploy.new /etc/sudoers.d/bought-deploy

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
if [ -n "${BOUGHT_DEPLOY_PUBLIC_KEY_FILE:-}" ]; then
  cp "$BOUGHT_DEPLOY_PUBLIC_KEY_FILE" "$TMP/key.pub"
else
  OUTPUT=${BOUGHT_DEPLOY_KEY_OUTPUT:-/root/bought-github-deploy.key}
  [ ! -e "$OUTPUT" ] || { echo "key output already exists; use another BOUGHT_DEPLOY_KEY_OUTPUT path"; exit 1; }
  ssh-keygen -q -t ed25519 -N '' -C bought-github-deploy -f "$TMP/key"
  install -m 600 "$TMP/key" "$OUTPUT"
fi
ssh-keygen -lf "$TMP/key.pub" >/dev/null
# the account can't edit its own list of keys
install -d -m 755 -o root -g root /var/lib/bought-deploy /var/lib/bought-deploy/.ssh
printf 'restrict,command="sudo -n /usr/local/sbin/bought-deploy \\"$SSH_ORIGINAL_COMMAND\\"" %s\n' "$(cat "$TMP/key.pub")" > /var/lib/bought-deploy/.ssh/authorized_keys
chmod 644 /var/lib/bought-deploy/.ssh/authorized_keys

HOSTKEY=$(cut -d' ' -f1,2 /etc/ssh/ssh_host_ed25519_key.pub)
echo "127.0.0.1 $HOSTKEY" > "$TMP/known"
if [ -f "$TMP/key" ]; then
  echo "== trying the new key on this server (this changes nothing)"
  ssh -i "$TMP/key" -o IdentitiesOnly=yes -o BatchMode=yes -o UserKnownHostsFile="$TMP/known" bought-deploy@127.0.0.1 check ||
    echo "The line above says what to put right before the first deploy."
fi

cat <<DONE

In GitHub: Settings > Environments > New environment, "production". Limit its deployment branches to main, then add there

  secret BOUGHT_DEPLOY_HOST          $DOMAIN
  secret BOUGHT_DEPLOY_KNOWN_HOSTS   $DOMAIN $HOSTKEY
  secret BOUGHT_DEPLOY_KEY           the matching private key (keep it out of chat and logs).

Deploys start once the repository variable BOUGHT_AUTO_DEPLOY is "on" (Settings > Secrets and variables > Actions > Variables).
DONE
if [ -n "${OUTPUT:-}" ]; then echo "Private key saved to $OUTPUT (mode 600). Remove it after adding it as the GitHub environment secret."; fi
