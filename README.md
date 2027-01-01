# Job feed

Collects job adverts from a few UK and Polish sites, has Claude judge them against private criteria, and publishes the matches as a page with a UK tab, a Poland tab and an RSS feed for each.

On the 1st and 15th of each month, GitHub Actions:

1. collects new adverts (`run.py collect`),
2. has Claude judge them (`run.py judge`),
3. rebuilds the page (`run.py build`).

If GitHub misses a start, it tries again on the next two days.

The page shows a warning when a site can't be read or judging fails.

It reads sites politely: honest client name, robots.txt, a pause between requests, and no way around a refusal. Advert texts are not stored here.

## Settings

- Sites, searches and limits: [config.toml](config.toml). Adverts in PDF need the `pdftotext` program, which the workflow installs.
- Two repository secrets, under Settings → Secrets and variables → Actions:
  - `CLAUDE_CODE_OAUTH_TOKEN`: from running `claude setup-token`; lasts a year.
  - `JOB_CRITERIA`: the private criteria, as plain text.
- The page goes public once Settings → Pages → Source is set to "GitHub Actions".

To run it now: Actions → Job feed → Run workflow.

## Tests

`python3 -m unittest`
