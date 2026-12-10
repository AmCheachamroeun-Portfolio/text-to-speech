# CLAUDE.md

The canonical guide for every AI agent working on this repository is **[AGENTS.md](AGENTS.md)**. Read it first, then
[PROGRESS.md](PROGRESS.md).

Claude-specific reminders:

* Follow the hard rules in AGENTS.md: no commit/push/deploy, never edit Tech Video Studio, never edit the copied schema,
  never present fake-engine output as real speech.
* Two speech engines; read [docs/speech-engines.md](docs/speech-engines.md) and the compatibility rules in AGENTS.md before
  touching generation, hashing, start modes or export.
* Run `./scripts/test.sh` before saying work is done, and report what was and was not verified.
* Prefer editing existing files; keep `PROGRESS.md` current.
