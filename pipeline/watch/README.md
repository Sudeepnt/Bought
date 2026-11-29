# Watch lists

Owner-editable lists that some sources read one feed per entry from (`watch:` in `sources.live.yaml`). The desk's
Sources page edits them too; its copy (in `data/desk.db`) wins over these files once saved there, and "Reset to the file"
brings these back.

| File | Read by | Entry |
| --- | --- | --- |
| `repos.yaml` | GitHub releases (`releases.atom`, public, no token) | `owner/repo` |
| `channels.yaml` | YouTube channel feeds (discovery only: title, link, description) | `{name, id}` with the `UC…` channel id |
| `podcasts.yaml` | Podcast RSS feeds (a publisher's `<podcast:transcript>` is kept as private context) | `{name, url}` |
| `accounts.yaml` | Bluesky listener, Mastodon feeds, X (off) | public accounts of organisations and public figures only |

Never add a private person. These are allow-lists: nothing outside them, apart from posts that match a `brief.yaml`
keyword and carry an outside link, is ever kept.
