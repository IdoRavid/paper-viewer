# One-time setup, for Codex (outdated)

**Do not follow these steps.** The daily digest now runs as a Claude Code cloud task, described in `CLAUDE.md`. Creating the schedule below as well would send duplicates.

Read AGENTS.md first. Do these steps in order, and stop to ask me where it says so.

1. **Interests.** Ask me which arXiv categories and topics I follow, and for 5-10 papers I liked and why. Update `interests.md` and `config.json`. Show me the result before continuing.
2. **Check access.** Run `python3 papers.py --db /tmp/paper-viewer-test.db fetch`. It needs network access to `rss.arxiv.org` (and `export.arxiv.org` for backfills). If the sandbox blocks it, tell me the narrowest setting that allows network access and writes in this project. Do not switch to full access without asking me. An empty feed is normal on weekends.
3. **Test delivery.** Find out whether Dot can message me the result of a scheduled task in this project. Test it with a one-off task that only says "hello", and ask me whether it arrived. If it did not, stop and discuss alternatives with me, such as a Telegram bot. Do not assume it works.
4. **Trial run.** Follow `PROMPT.md` once for real, but skip the `mark-sent` step. Show me the digest and ask which picks were good or bad. Update `interests.md` with my answers. If I ask for changes, set the scores again with `papers.py save`.
5. **Schedule.** Create a daily task at 08:00 Israel time, using the full text of `PROMPT.md` as its prompt. Run it in the **local project, not a worktree**: `papers.db` is ignored by git, so a worktree would start with an empty queue. Remind me that the Mac must be awake and the app running.
6. **Save.** Show me the diff, then commit and push to `main` once I agree.

Done means: the scheduled task exists, one test message reached me, and `python3 papers.py stats` shows scored papers.

## Later: moving to the cloud
Do not do this now. Cloud runs may start from a fresh clone, so `papers.db` would need permanent storage first (a persistent disk or a hosted database). Otherwise papers get sent again.
