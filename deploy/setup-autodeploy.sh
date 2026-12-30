#!/usr/bin/env bash
# One-time: lets GitHub Actions put tested commits of main live. Run as root on the VPS, from an up-to-date /srv/bought:
#
#   BOUGHT_DOMAIN=bought.example ./deploy/setup-autodeploy.sh
#
# It makes a "bought-deploy" account whose key can do one thing, run deploy/release.sh, and prints that key once for GitHub.
# Run it again to replace the key. To switch auto-deploy off for good: userdel -r bought-deploy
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
ssh-keygen -q -t ed25519 -N '' -C bought-github-deploy -f "$TMP/key"
# the account can't edit its own list of keys
install -d -m 755 -o root -g root /var/lib/bought-deploy /var/lib/bought-deploy/.ssh
printf 'restrict,command="sudo -n /usr/local/sbin/bought-deploy \\"$SSH_ORIGINAL_COMMAND\\"" %s\n' "$(cat "$TMP/key.pub")" > /var/lib/bought-deploy/.ssh/authorized_keys
chmod 644 /var/lib/bought-deploy/.ssh/authorized_keys

HOSTKEY=$(cut -d' ' -f1,2 /etc/ssh/ssh_host_ed25519_key.pub)
echo "127.0.0.1 $HOSTKEY" > "$TMP/known"
echo "== trying the new key on this server (this changes nothing)"
ssh -i "$TMP/key" -o IdentitiesOnly=yes -o BatchMode=yes -o UserKnownHostsFile="$TMP/known" bought-deploy@127.0.0.1 check ||
  echo "The line above says what to put right before the first deploy."

cat <<DONE

In GitHub: Settings > Environments > New environment, "production". Limit its deployment branches to main, then add there

  secret BOUGHT_DEPLOY_HOST          $DOMAIN
  secret BOUGHT_DEPLOY_KNOWN_HOSTS   $DOMAIN $HOSTKEY
  secret BOUGHT_DEPLOY_KEY           everything below, with the BEGIN and END lines. It is shown only now; paste it nowhere else.

$(cat "$TMP/key")

Deploys start once the repository variable BOUGHT_AUTO_DEPLOY is "on" (Settings > Secrets and variables > Actions > Variables).
DONE
