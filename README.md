**English** · [Türkçe](README.tr.md)

# Nöbet

[![tests](https://github.com/faraday208/nobet/actions/workflows/tests.yml/badge.svg)](https://github.com/faraday208/nobet/actions/workflows/tests.yml)

**See every open Claude Code session on one screen.** With five or six terminals open it gets hard to tell which
session is working, which one finished and which one has been waiting for your permission for ten minutes. Nöbet
answers that at a glance. (*Nöbet* is Turkish for "keeping watch".)

<img src="docs/screenshots/demo-en.gif" width="560" alt="Demo: a session needs permission, the small window at the top opens, hovering lists all sessions, a click opens the board, and the strip shrinks again once permission is given">

*The sessions in the animation and the screenshots are made up; the video player and the terminal are drawings.*

It reads the files Claude Code already writes on your computer. It does not wrap your sessions, does not run an agent
and **uses no tokens**. It is plain Python with **no dependencies**.

## What you get

- **A board in the browser.** Each session is a row on the same time axis: status, title, your last prompt, project,
  machine, branch, context size and how long it has been quiet. Waiting sessions stay on top.
- **A small always-on-top window** (Windows). A thin strip with the counts that opens when a session needs you.
- **Desktop notifications** when a session starts waiting for you.
- **Other machines over SSH.** Sessions on a remote box show up on the same board.
- **Long-running task hints** for background shells, subagents and workflows.
- English and Turkish, light and dark theme.

![The Nöbet board: two sessions waiting at the top, then the running, finished and idle ones on a shared time axis](docs/screenshots/board-en.png)

![The desktop window, opened: status, title, project and time of each session](docs/screenshots/window-en.png)

## Quick start

You need Python 3.9 or newer. On Linux and macOS the command is usually `python3`: write `python3` wherever this page
says `python`.

```bash
git clone https://github.com/faraday208/nobet.git
cd nobet
python -m src install         # add the Claude Code hook (optional, recommended)
python -m src serve --open    # open the board at http://127.0.0.1:8787
```

Without the hook Nöbet can only tell "running" from "idle". With it you also see *needs permission*, *waiting for you*,
*done* and *closed*. The installer backs up your `~/.claude/settings.json`, adds only its own entries, and
`python -m src uninstall` removes only those. The hook runs from this folder on Windows, so run `install` again if you
move it.

### Install on Windows

Double-click `bin\kur.cmd` (or run `python -m src setup`). It needs no administrator rights, but it does need Python
from [python.org](https://www.python.org/downloads/), not the Microsoft Store version.

- Nöbet is copied to `%LOCALAPPDATA%\Programs\Nobet` and added to the Start menu.
- The window and the board start with Windows. Turn that off in **Settings → Start when Windows starts**.
- To update, pull and run `bin\kur.cmd` again. To remove it, use Windows Settings → Installed apps.

## Other machines

Click **+ Add machine** on the board and type a host from your `~/.ssh/config`. **Test** checks the connection, **Add**
saves it.

- The remote machine needs only Python 3. The scanning code is sent over `ssh` each time and a small JSON comes back;
  nothing is installed for scanning and raw transcripts are not copied.
- Nöbet stores the host alias and the Python command, never keys or passwords.
- For the live statuses, install the hook there too: the button on the board, or
  `python -m src install --host <alias>`.

## Privacy and safety

- No telemetry and no outside service. Session data moves only between your own machines, over your own SSH.
- The server listens on `127.0.0.1` only, checks the `Host` and `Origin` headers, and requires a token created at
  startup for every action.
- The board shows session titles and your last prompts. Look before you share a screenshot of yours.

## Commands

| Command | What it does |
|---|---|
| `python -m src serve --open` | Start the local server and open the board (`--port`, `--verbose`) |
| `python -m src overlay` | Open the always-on-top window |
| `python -m src` | Write the board once to `~/.claude/session-dash.html` |
| `python -m src --watch` | Write it again every 10 seconds |
| `python -m src --snapshot` | Write a version that does not refresh |
| `python -m src install` / `uninstall` / `status` | Manage the hook (`--host <alias>` for a remote machine) |
| `python -m src setup` / `remove` | Install or remove the Windows program |

`--hours=24` changes how far back it looks (12 hours by default). `--lang en` or `--lang tr` sets the language.

## Good to know

- The desktop window and the installer are for Windows. The board itself is plain Python and a browser page; it is used
  on Windows and Linux. On macOS only the automated tests run, nobody has used it there yet.
- Claude Code sends its permission notification about 6 seconds late, so Nöbet hears about it then.
- A session can show as "running" on the board for up to 45 seconds after it finishes.
- If a terminal is killed, Claude Code sends no closing event and the session shows as "idle".
- Nöbet relies on Claude Code's local file format, which is not a public API and can change.

The [Turkish README](README.tr.md) goes deeper: settings, status rules and architecture. Code comments and the
[changelog](CHANGELOG.md) are in Turkish too.

## Tests

```bash
python -m unittest discover -s tests -t .
```

## License

[MIT](LICENSE). Nöbet is an independent project and is not affiliated with Anthropic.
