# Bought project context

Read [AGENTS.md](AGENTS.md) first. It contains the current owner rules.
[PROJECT_NOTES.md](PROJECT_NOTES.md) describes the codebase and its history.
Older examples there include retired schedules and per-story video workflows.

- Use [DAILY_EDITION.md](DAILY_EDITION.md) for the release process. Review
  [PRE_PUBLICATION_CHECKLIST.md](PRE_PUBLICATION_CHECKLIST.md) before staging
  or publishing and [VIDEO_RULES.md](VIDEO_RULES.md) before any video work.
- The daily selection has 50 distinct reports. Three films cover ten different
  reports each. The other 20 populate the text sections. Keep incomplete drafts
  private and retain the original publication dates and source evidence.
- The VPS handles intake, validation, release, local-time email and connected
  social delivery. Codex writes the text in its own app; there is no AI on the
  server. A server worker makes the narration, films, Listen and assembly from
  that text, [PRODUCTION.md](PRODUCTION.md). It makes real editions only once a
  private run has passed and it is switched on; until then the desktop does.
  Check the actual stage before resuming any run.
- The reader site is in `public/`, the desk and pipeline in `pipeline/`, the
  ads backend in `backend/` and service configuration in `deploy/`. Preserve
  the existing UI unless the owner requests a change. Ads remain dormant.
- This repository is public. Keep secrets, subscriber records, database files,
  generated issues and private recovery artifacts out of commits.
- Cloud delivery: push a branch and merge its reviewed changes into `main`.
  Once `BOUGHT_AUTO_DEPLOY=on` is configured in GitHub, the `test` workflow
  deploys a push to `main` only after Python, backend and deploy-config checks
  pass. A branch push alone does not deploy. Read `deploy/CLOUD_DEPLOY.md`
  for verification and recovery. Never give cloud coding sessions production
  passwords, subscriber data or the deployment private key. The restricted
  deployment key belongs only in GitHub's production environment secrets.
  Check for uncommitted VPS changes before any manual pull.

Use the Python environment in [README.md](README.md) or the existing
`~/.cache/bought/funnel-venv/bin/python` on the production Mac. The test commands
are in `package.json` and `.github/workflows/test.yml`.
