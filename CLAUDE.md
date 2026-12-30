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
  social delivery. The editorial review and video render still require a
  separate worker. Check the actual stage before resuming any run.
- The reader site is in `public/`, the desk and pipeline in `pipeline/`, the
  ads backend in `backend/` and service configuration in `deploy/`. Preserve
  the existing UI unless the owner requests a change. Ads remain dormant.
- This repository is public. Keep secrets, subscriber records, database files,
  generated issues and private recovery artifacts out of commits. A Git push
  does not deploy the project. Check for uncommitted VPS changes before any pull.

Use the Python environment in [README.md](README.md) or the existing
`~/.cache/bought/funnel-venv/bin/python` on the production Mac. The test commands
are in `package.json` and `.github/workflows/test.yml`.
