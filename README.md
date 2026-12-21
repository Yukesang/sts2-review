# sts2-review · Slay the Spire 2 Replay Review

> **Version v0.4.9** · [Releases](https://github.com/Yukesang/sts2-review/releases) · [中文](./README.zh-CN.md)

Use [SpireNet](https://github.com/YuuLuo/spirenet) AI to judge every **card pick / event / relic / potion / rest / shop** decision in *Slay the Spire 2*: automatically reads your local game history, runs inference locally, and generates an interactive review dashboard (**Run Review / Stats / Card Preference**).

## Screenshots

**Run Review**: each run is graded S / A / B / C / D; click into one to see, decision by decision, "what you picked vs the AI's #1 choice".

![Run Review](docs/screenshots/review.png)

**Stats**: score curve and distribution across all of your historical runs.

![Stats](docs/screenshots/stats.png)

**Card Preference**: AI pick probability vs your actual pick rate — spot "the cards the AI wants but you never take".

![Card Preference](docs/screenshots/cards.png)

## Features

- **Turnkey**: double-click `review.command` (macOS) / `review.bat` (Windows) to scan history → incremental inference → generate the report → open the dashboard.
- **Self-contained dashboard**: the generated `data/report.html` embeds all data, opens with a double click, and can be shared as a single file (no data folder, no drag-and-drop).
- **Out-of-game review, no impact on gameplay**: only reads the `.run` saves written by the game, analyzes offline afterwards, never injects into or changes the game.
- **Full version coverage**: runs from v0.98.x through v0.115.x can all be reviewed together (card IDs are stable across versions), so old saves aren't lost after a game update.
- **Six decision types**: card picks, events, relic choices, potion choices, rest sites, and shops (including the opening blessing and shop card/relic/potion purchases & removal).
- **Richer event information**: event details now show the narrative, event type, trigger conditions and mechanics notes, and each option card shows its effect directly. All 63 regular events in the current vocabulary are curated; the 10 ancient/deprecated events without an INITIAL page are outside this flow.
- **Per-decision win-rate curve**: every hand shows the full-run win-rate curve, marking where your win rate lands after this move and the final win/loss outcome.
- **Bilingual CLI**: console messages show Chinese and English together; the dashboard still has its own language switch.

## Install (once)

1. Install *Slay the Spire 2* and [SpireAdvisor](https://github.com/YuuLuo/spire-advisor) (it sets up Python + torch for you).
2. Double-click `install.command` (macOS) / `install.bat` (Windows; the same files are also under `scripts\`) — **auto-downloads missing model weights** (from [YuuLuo/spirenet/releases](https://github.com/YuuLuo/spirenet/releases), 6 files ~496 MB, only downloads what's missing). If no `.pt` file is found it offers a menu: drag a folder in, or auto-download.

> You can also just double-click `review.command`; missing weights are downloaded on the first run.
> If accessing GitHub requires a proxy, it reuses git's `http.proxy` (or the `https_proxy` env var).
> On Windows, both SpireAdvisor's `venv` and its portable Python (`%USERPROFILE%\.spireadvisor\py311`) are detected.
> **No impact on the vanilla game**: after installing SpireAdvisor and enabling it once (so its Python/torch env is ready), you can disable it under in-game **Settings → Mods** and play normally. The review tool does not need the mod to be enabled — it only reads game saves and uses the already-installed env and weights.

## Usage (every time)

- macOS: double-click `review.command`
- Windows: double-click `review.bat` (or `scripts\review.bat`)

Or from the command line:

```bash
bash scripts/review.sh             # incremental: only new runs
bash scripts/review.sh --force     # ignore incremental, full re-run
bash scripts/review.sh --limit 2   # only the 2 latest runs (test)
bash scripts/review.sh --skip-infer  # skip inference, redo postprocess + report
```

## Layout

```
reviewer/     Python pipeline (.run → decisions → inference → labels → meta → report)
viewer/       single-file dashboard (3 tabs)
scripts/      one-click scripts + dependency checks (macOS / Windows)
vocab/        vocabulary / localization (pinned v0.115.0)
third_party/  vendored SpireAdvisor server code (MIT)
data/         generated output (gitignored): runs.jsonl + reviews/ + meta.json + report.html
```

## Environment variables (optional overrides)

`STS2_SAVES_DIR` (save root) / `STS2_VOCAB_DIR` / `STS2_MODELS_DIR` / `STS2_PYTHON` / `STS2_DATA_DIR` / `STS2_PORT`

Weights lookup: `STS2_MODELS_DIR` wins; otherwise it auto-detects `models_dir` from SpireAdvisor's `SpireAdvisor.config.json`, then SpireAdvisor's default models folder and `<mods>/SpireAdvisor/models`. If none is found in an interactive terminal, it offers a choice: 1) drag a folder containing `.pt` files (or a `.pt` file) into the window, or 2) auto-download weights. The chosen folder is remembered in `~/.spireadvisor/sts2-review.json`.

## Acknowledgments

- Bilibili user **剁椒也太辣了吧** for reporting the "?"-node floor truncation, the wrong card-removal AI pick, and the Windows launcher issues.

## License

Project code: MIT.

- Inference server code (`third_party/spire-advisor/`): MIT © 2026 YuuLuo, from [YuuLuo/spire-advisor](https://github.com/YuuLuo/spire-advisor).
- SpireNet model weights: see [YuuLuo/spirenet](https://github.com/YuuLuo/spirenet); downloaded from Releases at runtime, **not in this repo**.
- Chinese card/event names (`vocab/fair-localization-zhs.json`): © Mega Crit Games, for study/research only.

Developer docs: [ARCHITECTURE.md](docs/ARCHITECTURE.md); event data maintenance is described in [EVENT_WORKFLOW.md](docs/EVENT_WORKFLOW.md).
