# Cloud development and VPS delivery

Claude Code Cloud already has access to `Sudeepnt/Bought` on GitHub. It edits
a branch and pushes it there. Merge reviewed work into `main` to release code.
The VPS does not need a direct connection from a Claude cloud session.

The `test` GitHub Actions workflow runs all Python tests on 3.11 and 3.12,
backend tests and type checks, and deployment configuration checks. Its deploy
job runs only for a push to `main`, when those checks pass and the repository
variable `BOUGHT_AUTO_DEPLOY` is `on`. The GitHub environment `production`
must be restricted to the `main` branch. Its secrets are:

| Secret | Purpose |
| --- | --- |
| `BOUGHT_DEPLOY_HOST` | VPS hostname (`bought.media`) |
| `BOUGHT_DEPLOY_KNOWN_HOSTS` | Pinned SSH host key, read through an existing trusted VPS connection |
| `BOUGHT_DEPLOY_KEY` | Private key for the restricted `bought-deploy` account |

Cloud coding environments must not receive the production environment file,
deployment private key, subscriber databases or admin password. GitHub Actions
connects to the VPS as `bought-deploy`; its SSH key can only run the installed,
root-owned `/usr/local/sbin/bought-deploy` command with one commit ID. It cannot
open a shell, forward ports or upload files.

## One-time installation

Start with a reviewed, backed-up, clean `/srv/bought` on `main`. Preserve and
reconcile any server edits first. Never run a hard reset over unreviewed work.
Generate a dedicated deployment key on the configuring machine. Send only its
public key to the server, then run, as root:

```sh
BOUGHT_DOMAIN=bought.media BOUGHT_DEPLOY_PUBLIC_KEY_FILE=/root/deploy.pub \
  bash /srv/bought/deploy/setup-autodeploy.sh
```

Add the matching private key to the GitHub environment secret using
`gh secret set BOUGHT_DEPLOY_KEY --env production --repo Sudeepnt/Bought`
with the private file on standard input. Add the host and pinned known-hosts
line as the other two secrets. Remove the temporary key files after testing.
Set `BOUGHT_AUTO_DEPLOY=on` only after a restricted SSH `check` succeeds.
An installation without a supplied public key saves its generated private key
to a root-only file; it never prints that key to chat or logs.

## What deployment preserves

The deployment checks that the requested commit is on `main`, the checkout can
fast-forward and no tracked server edits or new-path collisions will be lost.
It pauses new desk work while existing jobs finish, waits for preparation,
email, social delivery and other workers, and avoids 08:40–09:10 Chatham time.
Scheduled workers are paused only for the update and restored afterward.

The site service stops briefly while code and changed dependencies are updated.
A Next.js change also needs a build, which can extend that interval. The script
regenerates compressed static files, restarts the site, and checks the homepage,
health endpoint and admin sign-in. Failed releases restore the previous commit
and saved web build. It never republishes an edition or rolls back databases,
environment files, subscriber records, media or delivery history. Changes under
`deploy/` need a reviewed manual installation; the automatic command refuses
to replace its own installed configuration.

## Verify and recover

Check the `deploy` job in the GitHub Actions `test` run. Then verify the commit
on the VPS with `git -C /srv/bought rev-parse HEAD`, the live change, and
`https://bought.media/healthz`. A green push or branch test alone does not prove
that production changed. Deployment details are in `/var/log/bought-deploy.log`.

Set repository variable `BOUGHT_AUTO_DEPLOY=off` to stop future deploys. A dirty
checkout or busy worker makes a release stop rather than overwrite or interrupt
work. Once resolved, retry the failed deploy job in GitHub. If the connection
was lost, inspect the server log and checkout before retrying. A leftover
`/srv/bought/.deploying` marker intentionally prevents new desk jobs: remove it
only after verifying no deployment is still running. Existing running jobs
continue to drain while the marker exists.
