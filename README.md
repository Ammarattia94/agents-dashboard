# Agents Control Room

One page showing three Instagram agents: what each posted today, what failed, and what is coming up.

- **On the PC:** `Agents Dashboard.exe` (built by `build.cmd`), or `python dashboard.py`.
- **Online / phone:** the `Dashboard` workflow rebuilds the page every 10 minutes and puts it on GitHub Pages.
- **Telegram:** a status report at 09:00, 14:00 and 21:00 Cairo time (`REPORTS` in `dashboard.py`), read fresh from GitHub at that minute. It is sent by the `Dashboard report` workflow in the `fantasyguru` repo, which runs this repo's `dashboard.py` there because that repo has the Telegram bot's details. For a report right now: `fantasyguru` > Actions > `Dashboard report` > Run workflow.
- **The clock:** GitHub's own schedule runs late or not at all, so the `Watch` workflow here stays running and starts the page rebuild every 10 minutes; `Dashboard report` keeps time for the reports the same way.

It only reads: run history, state files and configs of the agent repos, plus public fixture data.
