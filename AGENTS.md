# hexu — agent context

Self-hostable clone of Huxe (the AI audio app shutting down 2026-05-28). Daily personalized podcast briefing pipeline.

This file covers this project's decisions and stands alone: Codex and Antigravity load no primer from the folders above this repository. `CLAUDE.md` holds `@AGENTS.md`, so edit this file only.

## Architecture in one sentence

`sources → context → dialogue script → audio → RSS feed`, each stage swappable, each downgrades gracefully so the pipeline produces an episode even when optional deps are missing.

## Architectural decisions

### Why Podcastfy as the default TTS path?
Podcastfy ships its own model-agnostic TTS layer (OpenAI / ElevenLabs / Edge TTS routing), so it works without GPU setup or local model weights. The trade-off is that voices are less natural than Sesame CSM, but the user can ship their first episode in minutes. The `tts/podcastfy_adapter.py` layer converts our `DialogueScript` into Podcastfy's `<Person1>` / `<Person2>` transcript format and hands off — we don't depend on Podcastfy's own LLM dialogue generation, just its TTS orchestration.

### Why Sesame CSM as the production target?
From the 2026-05-22 Huxe sunset investigation (`research/notes/2026-05-22-huxe-sunset-investigation-raw.md`): Sesame CSM is the closest open-weight model to NotebookLM voice quality, and NotebookLM-style audio is the recognizable Huxe aesthetic. Heavy dep (requires CUDA, ~6GB weights), so it's optional. When torch isn't installed the renderer degrades to silent WAV — pipeline still completes.

### Why LiteLLM for the LLM layer?
Provider-agnostic. `gemini/gemini-2.5-pro` is the default per the brief (Gemini handles long context well, useful for stuffing emails + calendar + RSS into one prompt), but a one-line change to `LLM_MODEL` swaps to Claude, GPT, local Ollama, anything LiteLLM supports. The `dialogue/generator.py` module is `completion`-injectable so tests don't hit the network.

### Why pydantic-settings?
Twelve-factor config + type safety + automatic `.env` loading. The `Settings` model also validates the RSS feed list at parse time (accepts JSON array, comma-separated, or list — the `_parse_rss_feeds` field validator).

### Why feedgen with a minimal fallback?
feedgen produces iTunes-compatible RSS with the `<itunes:*>` namespace, which podcast clients expect. If it's not installed (or import fails for any reason), the publisher falls back to a hand-written RSS 2.0 shell. Tests must work without optional deps.

### Why local + S3 storage abstraction?
The `serve` subcommand uses Python's stdlib `http.server` so a user can run the whole stack on a laptop with no infra. When they're ready to publish publicly, they flip `STORAGE_BACKEND=s3` and point any CDN at the bucket — same pipeline, no code change. S3 backend works with R2 and MinIO because it's just `boto3.client("s3")`.

## Fallback paths (what happens when things break)

| Component | If unavailable | Result |
|---|---|---|
| `podcastfy` | Not installed | Renderer returns silent WAV; pipeline continues |
| `torch` / Sesame CSM | Not installed | Renderer returns silent WAV; pipeline continues |
| `kokoro_onnx` | Not installed | Renderer returns silent WAV; pipeline continues |
| `feedgen` | Not installed | Publisher writes minimal RSS 2.0 shell |
| `litellm` | Not installed | Test fakes inject a completion; production path errors at LLM call (intentional — there's no useful fallback for "no LLM") |
| `boto3` | Not installed | Local storage still works; S3 backend raises a clear error |
| Google OAuth token | Missing | Fetchers raise `GmailAuthError` with a clear "run `hexu setup-oauth`" message |
| RSS feeds | Empty | Pipeline runs with zero articles; LLM is told there are no news items |

## Gotchas

### Google OAuth requires a Cloud Console project
You can't just provide an API key. You need to:
1. Create a project in `console.cloud.google.com`
2. Enable the Gmail API and Google Calendar API
3. Configure the OAuth consent screen (External, Testing — add yourself as a test user)
4. Create an OAuth client ID (Desktop app)
5. Download the JSON and save it as `client_secret.json`

The wizard in `scripts/setup-oauth.py` walks the user through this; the error message in `fetchers/gmail.py` points there.

### Sesame CSM GPU requirement
The model targets CUDA. Apple Silicon may work with MPS but it's not officially supported. CPU-only users should pick `kokoro` or stay on `podcastfy`.

### Kokoro needs ONNX runtime
The `kokoro-onnx` package brings `onnxruntime`. On Apple Silicon, install the platform-specific wheel: `uv pip install onnxruntime`.

### Podcastfy + OpenAI TTS quotas
Podcastfy's default OpenAI path uses your `OPENAI_API_KEY`. Tier-1 free tier rate limits will throttle a 1000-word script. If you hit limits, switch to Sesame or Kokoro.

### Tests must not hit the network
All three fetchers accept an injected `service` or `parser`. All LLM calls accept an injected `completion`. Run `uv run pytest -v` offline to verify.

## File map

```
src/hexu/
├── config.py              # Pydantic Settings — single source of truth
├── fetchers/
│   ├── gmail.py           # Gmail API → EmailSummary list
│   ├── calendar.py        # Calendar API → CalendarEvent list
│   └── rss.py             # feedparser → RssArticle list (deduped)
├── dialogue/
│   ├── prompts.py         # Load templates from prompts/, render user message
│   └── generator.py       # LiteLLM call + DialogueScript parser
├── tts/
│   ├── base.py            # TTSRenderer protocol + silence fallback
│   ├── podcastfy_adapter.py  # Default path
│   ├── sesame.py          # GPU primary target (lazy torch import)
│   └── kokoro.py          # CPU ONNX fallback (lazy onnx import)
├── feed/
│   ├── publisher.py       # FeedPublisher → episodes.json + feed.xml
│   └── storage.py         # LocalStorage / S3Storage
├── pipelines/
│   ├── daily_briefing.py  # End-to-end: fetch → script → audio → publish
│   └── topic_explore.py   # Ad-hoc topic episode
└── cli.py                 # Click entry point (brief, explore, serve, status, setup-oauth)
prompts/
├── daily-briefing-system.md
├── topic-explore-system.md
└── two-host-personas.md
scripts/
├── setup-oauth.py
└── cron-daily.sh
tests/
├── conftest.py            # sys.path fixup so `hexu` imports without install
├── test_fetchers.py       # All three fetchers, all network mocked
├── test_dialogue.py       # Prompt rendering snapshot + LLM parser
└── test_feed.py           # Feedgen RSS XML validation
```

## How to extend

### Adding a new source (e.g. Twitter/Mastodon)
1. Add a new file under `fetchers/` exporting a pydantic model + `fetch(config) -> list[Model]`.
2. Add the fetched data to `BriefingContext` (in `dialogue/generator.py`).
3. Update `dialogue/prompts.py::render_briefing_user_message` to include the new section.
4. Update `prompts/daily-briefing-system.md` to tell the LLM about the new source.
5. Add a test in `tests/test_fetchers.py` mocking the new API.

### Adding a new TTS provider
1. Create `tts/<provider>.py` implementing the `TTSRenderer` protocol.
2. Register it in `tts/__init__.py::build_renderer`.
3. Add the literal to `Settings.tts_provider`.
4. Document in `README.md` under TTS provider selection.

> `tts/omnivoice.py` is the reference **fully-functional** renderer (real REST
> calls + base64-WAV concatenation via stdlib `wave`, mocked-httpx tests in
> `tests/test_tts_omnivoice.py`). `sesame.py` / `kokoro.py` are silence-stubs
> awaiting model wiring — model them on `omnivoice.py` when you implement them.

### Adding a new pipeline (e.g. weekly summary)
1. Create `pipelines/<name>.py` returning `EpisodeResult`.
2. Add a Click subcommand to `cli.py`.
3. Use the existing prompt-loading + LLM + TTS + publisher chain.

## Conventions

- Python 3.11+, full type hints, pydantic v2.
- `pathlib.Path` everywhere; no `os.path`.
- `httpx` for HTTP (none yet — feedparser/google API client do their own).
- `click` for CLI, `rich` for console output.
- Mock all network I/O in tests.
- Lazy-import optional deps inside the renderer / storage that needs them, never at module top level.
