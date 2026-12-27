# hearthside

A self-hosted voice front end that adds Japanese speech input and output to an OpenAI-compatible LLM and hands longer tasks to an external AI agent. You bring the LLM server and the speech recognition and speech synthesis models.

It consists of a server (Python, for Linux and macOS) and a Windows app that handles the microphone and the speaker. Say the wake word to the app; the server turns your speech into text, sends it to the LLM and returns the reply as audio.

- **Fast replies**: the reply is synthesized sentence by sentence and played as soon as each one is ready. Speaking over it stops the playback.
- **Built-in answers**: the time, timers and the weather in Japan are answered without the LLM.
- **Task hand-off**: research or other work is recorded as an "errand" and passed to an external AI agent or script; the result is reported by voice and on screen. No agent is included.
- **Replaceable parts**: the LLM, speech recognition (STT) and speech synthesis (TTS) can each run on the server or on another machine; speech recognition can also run on the app's PC.

The main README and most documents are in Japanese: [README.md](README.md).

## Status

- Version: 0.4.37 (server), 0.4.19 (Windows app)
- Language: Japanese only. The wake word, back-channel responses, barge-in, built-in answers and task detection all assume Japanese.
- Talking by voice needs the Windows app. In a browser, the server offers only an admin page (tasks, history, settings).
- Tailscale is not required. Nothing extra is needed when the app and the server share a PC; from another machine, use any HTTPS reverse proxy (see "Connecting to the server").
- The Windows app (x64) is a zip on the [GitHub releases page](https://github.com/yuu-biz/hearthside-voice/releases). It has no installer and is not code-signed.
- Automated tests run on Linux only. The install script supports macOS, but the server has not been tested there.

## Requirements

| To | You need |
|---|---|
| Try it with dummy parts | Docker, or Python 3.14+ and ffmpeg. No GPU, no model |
| Use speech recognition | speech.cpp and a speech recognition model (about 340–630 MB); runs on the CPU |
| Have a conversation | An OpenAI-compatible LLM server (llama-server, Ollama, LM Studio, vLLM, ...) |
| Hear the replies | Irodori-TTS with its Python environment and model (4.8 GB) and a GPU, or a TTS program of your own |

No model is bundled ([NOTICE](NOTICE)). See [docs/models.md](docs/models.md) for how to fetch them.

## Getting started

### Let an AI agent install it

Open this repository in a coding agent such as Claude Code or Codex and ask:

> Read AGENTS.md in this repository, install hearthside on this machine, and verify that it works.

[AGENTS.md](AGENTS.md) (in Japanese) covers checking the environment, choosing an install method, what to ask the user first, and how to verify the result.

### Try it with Docker (no GPU, no model)

This starts the server with a dummy LLM, dummy speech recognition and dummy speech synthesis. Ports are published on 127.0.0.1 only.

```sh
docker compose -f docker/compose.yaml --profile fake up -d --build
docker compose -f docker/compose.yaml --profile fake exec fake hearthside token add pc --private-voices --config /opt/hearthside/fake.toml
curl -s -H "Authorization: Bearer <the token>" http://127.0.0.1:8395/api/v1/device
docker compose -f docker/compose.yaml --profile fake down
```

### Install by hand

Everything goes into your home directory (no sudo; Python 3.14+ and ffmpeg required).

```sh
scripts/install.sh                                   # ~/.local/share/hearthside and ~/.config/hearthside
export PATH="$HOME/.local/share/hearthside/bin:$PATH"
hearthside models fetch speechcpp-cpu-linux stt-haas  # speech recognition (shows URL, size and licence, then asks)
${EDITOR:-nano} ~/.config/hearthside/config.toml      # the three settings below
hearthside check                                     # can the configuration be read?
hearthside token add pc --private-voices             # token for the app (shown once)
hearthside serve                                     # 127.0.0.1:8395
```

Set three things in `config.toml`:

1. **LLM**: `[llm] url` (your OpenAI-compatible server, without `/v1`) and `[companion] model`. `companion` is the name of the conversation engine in the code and the configuration. Unless you use llama-server, keep `prime = false` and `first_alone = false`. API keys are not supported.
2. **Speech recognition**: copy the values that `models fetch` prints at the end into `[companion]`.
3. **Speech synthesis**: `[voice] worker`. To try it silently first, uncomment the example line with `fake_companion_tts`. See [docs/models.md](docs/models.md) for Irodori-TTS.

`scripts/uninstall.sh` removes the program and keeps your data, models and configuration (`--purge-all` removes everything).

### Install the Windows app

1. From the [releases page](https://github.com/yuu-biz/hearthside-voice/releases), download `hearthside-<version>-win-x64.zip` and the `.sha256` file of the same name.
2. In PowerShell, run `Get-FileHash .\hearthside-<version>-win-x64.zip -Algorithm SHA256` and compare the result with the value in the `.sha256` file. If they differ, do not use the file.
3. Unzip it and start `hearthside.exe` in the `hearthside` folder. It draws its window with WebView2, which comes with Windows (when it is missing, the app says where to get it). The app is not signed, so Windows shows "Windows protected your PC". Choose "More info" → "Run anyway" only if the hash matched and you trust the app.
4. Enter the token made by `hearthside token add pc --private-voices` and the server's URL (under 「接続先」), then press 「つなぐ」. The URL is in the table below.

### Connecting to the server

Tailscale is not required.

| Where the server is | What you need | URL |
|---|---|---|
| The same PC as the app (WSL2, for example; not tested) | A token | `http://127.0.0.1:8395` |
| Another machine | A token, and an HTTPS reverse proxy in front of the server (Caddy, nginx, `tailscale serve`, ...) | An `https://` URL |

If you use `tailscale serve`, you can also open the admin page with your Tailscale login name instead of a token. This is optional. [docs/serve.md](docs/serve.md) (in Japanese) has a Caddy example and explains how to register a login name.

### Where to run each part

[examples/setups/](examples/setups/README.md) has sample configurations for four layouts: everything on one GPU server, speech parts on another machine, speech recognition on the app's PC, and one machine without a GPU.

## What it does not do

1. It has no built-in agent. Running tools, browsing and executing code are the external agent's job; hearthside only records and hands over tasks.
2. It ships no models. It shows where to get them and how to connect them.
3. It has no GPU scheduler. There is an interface for sharing the GPU with other programs; the implementation is up to you, and it works without one.
4. It does not accept a spoken "yes" for irreversible actions. When the external agent asks to confirm sending, buying, booking, deleting or changing settings, you answer on a screen.
5. Typing is a fallback, not the main way to use it.
6. It is not multi-user: one user and one conversation per server, and no speaker verification.
7. It is not meant to be exposed to the internet. Use it inside a private network.
8. It does not generate images or videos itself; such requests are handed to the external agent.

## Repository layout

| Path | Contents |
|---|---|
| `AGENTS.md` | Instructions for AI agents that install or adapt this project |
| `server/` | The Python package `hearthside` (server and commands) and its tests |
| `clients/desktop-tauri/` | The Windows app (Tauri) |
| `clients/desktop/` | The JavaScript of the Windows app (window, sound, decisions), and the Electron version up to 0.4.18 |
| `contract/` | The API v1 specification shared by the server and its clients |
| `docker/` | The Docker image and Compose file |
| `examples/` | Server configurations (`serve/`, `setups/`), characters and environment-specific settings (`house/`), a minimal external agent (`worker/`) |
| `docs/` | Documents in Japanese: installation, configuration, interfaces, design, tests |
| `scripts/` | Install and uninstall, smoke test, dummy server, pre-publication check |

Names in the code such as `companion` (conversation engine), `house` (your environment), `errand` (task) and `worker` (external agent) are explained in [docs/glossary.md](docs/glossary.md).

For development, run `make setup`, `make fake-server` and `make test` (Python 3.14+, Node 24+, ffmpeg). See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md); both have an English summary.

## Licence

[MIT](LICENSE). The open-source components and the models have their own licences ([NOTICE](NOTICE)).
