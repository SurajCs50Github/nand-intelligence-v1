# Changelog

## 1.0.0 (2026-12-09)

First public release.

- Floating command box with a global hotkey (Ctrl+Alt+Space), and a terminal mode.
- Local model by default: Qwen3.5 4B on llama.cpp, started and stopped by NAND, with the fixed prompt cached and saved to disk between runs.
- OpenAI (Responses API) and any OpenAI-compatible server as alternatives.
- About 60 tools:
  - UI Automation for any desktop app, with window ranking that prefers desktop apps over browser tabs and a check that the target window is in front.
  - Chrome control through Playwright.
  - WhatsApp and WhatsApp Beta.
  - Outlook, classic and web.
  - Windows settings: wallpaper, theme, accent colour, sound, brightness, power mode.
  - Routines, scenes, timers and notes.
  - Music synthesis and speech.
- Screenshot, mouse and keyboard control, and step plans for long tasks, with vision-capable cloud models.
- Undo for every setting NAND changes, kept across restarts.
- Safety enforced in code: send guard, click-target checks, protection for the user's text, repeated-failure guard, and `--ask` mode.
- Evaluation harness with 23 tasks, outside-in checks, and GPU, energy and data-sent metering.
- Local activity log, `privacy report`, `rate good` / `rate bad`, and `nand --usage-report`.
- `nand` console command, unit tests and CI.
