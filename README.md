# SoundCloud CLI

A terminal-based SoundCloud player I built because I wanted to listen to music without leaving my terminal. No Electron, no browser tabs — just search, pick a track, and hit play.

![Python](https://img.shields.io/badge/Python-3.12+-blue?logo=python&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green)
[![tests](https://github.com/ShadyVoxx/soundcloud_cli/actions/workflows/tests.yml/badge.svg)](https://github.com/ShadyVoxx/soundcloud_cli/actions/workflows/tests.yml)

---

![screenshot](assets/screenshot.png)

## Why?

I spend most of my day in the terminal and I got tired of alt-tabbing to a browser every time I wanted to hear something on SoundCloud. I looked around for a CLI player that just works — couldn't really find one that fit what I needed. So I sat down and built my own. It talks to SoundCloud's API, pipes audio through mpv, and the whole interface runs inside [Textual](https://github.com/Textualize/textual).

## What it looks like

Two panels side by side:

- **Left** — search bar at the top, results below (title, artist, plays, length). Scroll to the bottom and the next page loads on its own
- **Right** — album art rendered right in the terminal, plus title, artist, genre, year, plays and likes

Bottom of the screen has a now-playing bar: play state, a progress bar you can click to seek, time, shuffle/repeat and volume. The accent color is SoundCloud's orange (`#ff5500`) throughout, which I think looks pretty clean. On a narrow terminal the info panel tucks away so the results get the full width.

## Features

- **Search** with suggestions from your past searches, and infinite scroll through results
- **Queue** — whatever list you picked a track from keeps playing after it, with shuffle and repeat (all / one)
- **Full keyboard control** — the usual player keys, see below
- **Media keys** — works with `playerctl`, your bar's media widget and headphone buttons (needs `mpv-mpris`, see below)
- **No setup** — the `client_id` gets picked up from soundcloud.com on first run, and refreshed automatically when SoundCloud rotates it
- **Go+ previews are marked** — tracks SoundCloud only gives a 30 second clip for are labelled, and autoplay skips them
- **Album art** — high-res cover in your terminal via `textual-image`, cached so it's instant on replay
- **Remembers stuff** — volume, shuffle, repeat and search history survive restarts
- **Doesn't freeze** — network calls run in the background, a single mpv runs for the whole session and pushes its state to the UI

## Keys

| Key | Does |
|---|---|
| `/` | search |
| `enter` | play the highlighted track |
| `space` | play / pause |
| `n` / `p` | next / previous (previous restarts the track if you're past 3s) |
| `←` / `→` | seek 5s (`shift` for 30s) |
| `+` / `-` | volume |
| `m` | mute |
| `s` | shuffle |
| `r` | repeat: off → all → one |
| `esc` | back from the search box to the results |
| `?` | show all keys |
| `q` | quit |

You can also click a row to play it, click the progress bar to seek and click the ▶ icon to pause.

## Install

You'll need **Python 3.12+** and **mpv** (it does the actual playback):

```bash
# Arch
sudo pacman -S mpv
# Debian / Ubuntu / Kali
sudo apt install mpv
# macOS
brew install mpv
```

Then install the app itself with [uv](https://docs.astral.sh/uv/) (or `pipx`, same idea):

```bash
uv tool install git+https://github.com/ShadyVoxx/soundcloud_cli
soundcloud-cli
```

That's it, no account or API key needed.

### Media keys (optional)

Install the mpv MPRIS plugin and the player shows up for `playerctl`, desktop media widgets and media keys, with the real track title:

```bash
sudo pacman -S mpv-mpris      # Arch
sudo apt install mpv-mpris    # Debian / Ubuntu
```

### From source

```bash
git clone https://github.com/ShadyVoxx/soundcloud_cli.git
cd soundcloud_cli
uv sync
uv run soundcloud-cli
```

Run the tests with `uv run pytest`.

## Files it uses

| Path | What's in it |
|---|---|
| `~/.config/soundcloud_cli/config.json` | `client_id` (`0600`). Set your own here if you want, it's only replaced if SoundCloud rejects it |
| `~/.local/state/soundcloud_cli/state.json` | volume, shuffle, repeat, search history |
| `~/.cache/soundcloud_cli/artwork/` | cover art, last 200 tracks |
| `$XDG_RUNTIME_DIR/soundcloud-cli-<pid>.sock` | mpv's control socket while the app runs |

All of these follow the `XDG_*` variables if you've set them.

## Project structure

```
soundcloud_cli/
├── pyproject.toml           # package info, the soundcloud-cli command
├── tests/                   # pytest (player tests need mpv, no network)
└── soundcloud_cli/
    ├── __main__.py          # python -m soundcloud_cli
    ├── app.tcss             # Textual stylesheet (theming & layout)
    ├── api.py               # SoundCloud API client + client_id discovery
    ├── config.py            # config / state files
    ├── helper.py            # formatting helpers
    ├── player.py            # mpv over its JSON IPC socket
    ├── ui.py                # main Textual app, keys, queue
    └── widgets/
        ├── now_playing_bar.py   # bottom bar with progress + seek
        ├── track_info.py        # right panel (artwork + metadata)
        └── track_list.py        # left panel (search + results)
```

## How it works (briefly)

- `api.py` hits `api-v2.soundcloud.com` for search and stream URLs. If there's no `client_id` (or SoundCloud stops accepting it) it reads the current one out of soundcloud.com's own JavaScript, the same way the website gets it
- `player.py` starts **one** mpv in idle mode and keeps it for the whole session. Each track is a `loadfile`. Every request carries a `request_id` so replies never get mixed up with mpv's events, and mpv pushes position, pause, volume etc. by itself via `observe_property` — nothing is polled
- mpv is started with `PR_SET_PDEATHSIG`, so even if the app gets killed it doesn't leave music playing in the background
- `ui.py` glues it together: network work happens in Textual thread workers, mpv's events come in as messages, and the queue logic decides what plays next

## A note on AI usage

I wrote all the logic, architecture, and functionality myself — the API client, mpv IPC communication, widget system, app flow, all of it. I used AI to help with the **styling** side of things (the `.tcss` stylesheet, picking colors, tweaking layout spacing) to make the UI look more polished. Everything under the hood is mine.

## Known limitations

- Go+ tracks only play as 30 second previews, that's all SoundCloud gives out without a subscription
- No logging in yet, so no likes / playlists / your own library
- Search is tracks only for now (no playlists, albums or users)
- Linux first. It should work on macOS, but that's untested

## Contributing

This is still pretty early and there's a lot of room to grow. If you want to help out or have ideas, I'd genuinely appreciate it. Here are some things I'd love to see:

- **Playlists and users** in search, so you can play a whole album or someone's uploads
- **Likes & reposts** — integrate with SoundCloud user accounts so you can browse your own library
- **A visible queue** — see and reorder what's coming up next
- **Scrobbling** to Last.fm or ListenBrainz

If any of that sounds interesting to you, fork it, open a PR, or just open an issue to discuss. I'm not picky about process — if the code works and makes sense, it's getting merged. Even small stuff like fixing typos in this README or cleaning up code style is welcome.

```bash
# Fork it, clone your fork, make a branch, do your thing
git checkout -b my-feature
# ... make changes ...
uv run pytest
git commit -m "add: description of what you did"
git push origin my-feature
# Then open a PR on GitHub
```

No contribution is too small. Seriously.

## License

MIT — use it however you want.

---

*Built because alt-tabbing to a browser for music is a mass productivity killer.*
