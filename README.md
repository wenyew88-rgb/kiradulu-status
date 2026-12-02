# kiradulu-status

Small status file read by kiradulu.net, plus a free daily "rules watch".

## What's here
- `rules.json`: when the legal fee and stamp duty rules were last checked. The legal fees, refinancing and home pages show its `checked` date.
- `.github/workflows/rules-watch.yml` and `watch/watch.py`: a daily check that runs free on GitHub at 9:17am Malaysia time. It needs no Claude subscription.

## How the daily watch works
- It searches Malaysian news for changes to the lawyers' fee rules (Solicitors' Remuneration Order) and to home stamp duty (exemption orders, the Finance Bill / Act).
- **Nothing new found:** the date moves to today.
- **Something found:** the date stays put and GitHub opens an **issue** with the links. GitHub emails you about it.
  - If the links don't change the rules (most news is just explainers): **close the issue**. The date starts moving again the next day.
  - If they do: the calculator needs updating first.
- **News sites unreachable:** the date stays put and it tries again tomorrow.
- If the date was already set today (for example by Claude's own daily check), it does nothing.

## Handy
- Run it now: **Actions** tab > **Daily rules watch** > **Run workflow**.
- Pause it: **Actions** tab > **Daily rules watch** > **...** > **Disable workflow**.
- Set the date by hand: edit `rules.json`, change `checked` (YYYY-MM-DD), commit.

Please don't rename this repository or `rules.json`: the website reads
https://raw.githubusercontent.com/wenyew88-rgb/kiradulu-status/main/rules.json
