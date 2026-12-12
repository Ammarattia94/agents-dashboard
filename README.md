# Agents Control Room

One page showing three Instagram agents: what each posted today, what failed, and what is coming up.

- **On the PC:** `Agents Dashboard.exe` (built by `build.cmd`), or `python dashboard.py`.
- **Online / phone:** the `Dashboard` workflow rebuilds the page every 10 minutes and puts it on GitHub Pages.
- **Telegram:** a status report at 09:00, 14:00 and 21:00 Cairo time (`REPORTS` in `dashboard.py`), read fresh from GitHub at that minute. For one right now: Actions > `Telegram report now` > Run workflow. Needs the `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` secrets in this repo.
- **The clock:** GitHub's own schedule runs late or not at all, so the `Watch` workflow stays running, starts the page rebuild every 10 minutes and sends the reports on time.

It only reads: run history, state files and configs of the agent repos, plus public fixture data.
