# Privacy

mobile-app-monitor collects no data. There is no server, no analytics and no
account.

- The plugin is one skill: instructions that Claude Code follows on your
  machine.
- The workflow runs in your own GitHub repository, on GitHub Actions, and calls
  the Claude API with your own credentials, under GitHub's and Anthropic's
  terms.
- Test results (reports, screenshots, logs, app builds) are encrypted with your
  public key before upload. Only you hold the private key.
- Analytics hosts listed in `block_hosts` are blocked inside the test phones.
- On your machine, `collect.sh` calls no model by default. Only with
  `SUMMARY_GROUPING=1` does it send the report titles, screens and severities
  to Claude through your own Claude Code login, to group duplicate reports.
- Only when you set `SUMMARY_WEBHOOK_URL` on your machine does `collect.sh`
  post a short summary (counts, the top bug titles and the personas that hit
  them, no screenshot) to that Slack or Discord webhook. Nothing is posted from
  the workflow.
- `scripts/merge_screens.py` runs only when you start it. It sends the titles
  and element names of the map's cards, with the testers' languages and devices,
  to Claude through your own Claude Code login. No screenshot is sent.
- `scripts/draft_issues.py` runs only on your machine after decryption. It
  previews draft issues without network calls by default, and runs
  `gh issue create` only when you pass `--create --repo OWNER/REPO` and confirm.

## Client data in a public repository

The reports are encrypted, but the **inputs of a run are not**: on a public
repository, anyone can read in the Actions logs the address of the site, the
app id, the source repository and the text of a bug to reproduce. Before
testing a client's app or site, use a private repository (GitHub counts each
macOS minute ten times there) or your own server, and never put a password or
a client's personal data in an input: use the secrets and test accounts.

Questions: open an issue at
https://github.com/Abdelhamid2007/mobile-app-monitor/issues
