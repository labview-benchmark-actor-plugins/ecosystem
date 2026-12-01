# Ecosystem concentrator

The concentrator gathers the ecosystem's status on the operator's laptop and shows it in one place (ecosystem-control#491). It is
laptop-only and metadata-only: it reads CI conclusions, release tags, counts, handoff rows, billing totals and health checks, keeps them
on the laptop, and serves them on `127.0.0.1` only. It needs CPython 3.14 on `PATH` (`python`) and the standard library; nothing else is
installed.

| Command | What it does |
|---|---|
| `ecosystem-status.cmd status [--json] [--html PATH]` | Collects the status, prints a short summary (or the JSON), writes `status.json` and `status.html` |
| `ecosystem-status.cmd serve [--port N]` | Serves `/` (the page, reloads every 60 s), `/status.json` and `/openapi.json` on `127.0.0.1`; recollects at most once per 60 s |
| `ecosystem-status.cmd stop` | Stops the server this configuration started (recorded with a random stop token in `status\server.json`); no other process is touched |
| `ecosystem-status.cmd shortcuts [--remove]` | Writes (or removes) the Start Menu and Startup entries from the configuration |

From a checkout, `python -m concentrator <command>` does the same.

## Install, update and uninstall

The installer is per user: it never asks for administrator rights and writes only into your profile and `HKCU`.

1. Write the configuration first (next section), so the installer can create the entries from it.
2. Run `concentrator-installer.exe`. It installs into `%LOCALAPPDATA%\Programs\EcosystemConcentrator`, registers the uninstaller under
   *Installed apps*, runs `shortcuts` and starts the server. A silent install is `concentrator-installer.exe /S`; `/D=<folder>` (last
   argument, no quotes) picks another folder. The installer leaves `serve` running, so `Start-Process -Wait` on the installer waits on
   the server and never returns: start it with `/S` and no `-Wait`, then poll
   `HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\EcosystemConcentrator` until its `DisplayVersion` is the new version (the
   installer writes that entry last).
3. To update, run a newer installer over the old one: it stops the running server, replaces every file, rewrites the entries (which is
   how the laptop Open WebUI entry point follows the configuration) and starts the server again.
4. To uninstall, use *Installed apps* or `uninstall.exe /S` in the install folder. It stops the server, then removes the program, the
   entries, the generated `.wsb` and the status files. Your `concentrator.json` stays.

The Start Menu folder *Ecosystem* gets:

| Entry | Opens |
|---|---|
| Ecosystem Status | `http://127.0.0.1:<serve_port>/` |
| Workstation Open WebUI (Sandbox) | Windows Sandbox with the generated `workstation-owui.wsb`: networking on, no mapped folder, vGPU, clipboard, printer, audio and video input off, protected client, 4096 MB; Edge opens `workstation_owui_url` |
| Laptop Open WebUI | `thirdparty_owui_url` |

The Startup folder gets *Ecosystem Concentrator*, which runs `serve` hidden (`pythonw`) at logon. There is no scheduled task. An entry
whose URL is missing from the configuration is skipped and an older copy of it is removed.

## Configuration

The configuration is `%LOCALAPPDATA%\Ecosystem\concentrator.json`. It holds your private host names, so it is never committed and the
uninstaller keeps it. Start from [`concentrator.example.json`](concentrator.example.json). The environment variable
`ECOSYSTEM_CONCENTRATOR_CONFIG` points to another file; the status files and the `.wsb` are then written beside that file. For a test
install, `ECOSYSTEM_START_MENU_DIR` and `ECOSYSTEM_STARTUP_DIR` move the entries to other folders; with `ECOSYSTEM_STARTUP_DIR` set
the installer starts no server, not even from a real install's Startup entry.

| Key | Meaning |
|---|---|
| `workstation_ssh_alias` | The `ssh` host alias of the workstation (from your `~/.ssh/config`); key login only (`BatchMode=yes`) |
| `workstation_owui_url` | The workstation's Open WebUI, opened in Windows Sandbox and checked at `/api/version` |
| `workstation_owui_unit` | Optional; the Open WebUI systemd unit (default `open-webui.service`) |
| `workstation_ollama_port` | Optional; Ollama's port on the workstation's loopback (default 11434) |
| `thirdparty_owui_url` | The laptop's Open WebUI entry point |
| `owui_origins` | The Open WebUI origins (scheme, host, port) whose pages may call this server; no other origin gets CORS headers |
| `members` | `owner/repo` list: last default-branch workflow run, newest release (a pre-release is shown as `<tag> (pre-release)`), open PR and issue counts |
| `handoff` | `{repo, issue, comment_id, first_column}`: the handoff table (first column and a trimmed status) |
| `billing` | `{user, included_credits}`: this month's Copilot usage (credits, gross, net) and the credits left |
| `requirement_sources` | `[{repo, path, status_column}]`: requirement files whose rows are counted by state; `status_column` is optional (default `Status`, any case) |
| `serve_port` | The local port, 1024–65535 (default 8765) |
| `display` | `full` (default) or `public`: `public` shows the [public view](#public-view) on every surface: the page, `status.json`, the files and the command line |

`gh` must be logged in as you (`gh auth status`); the concentrator ignores `GH_TOKEN` and `GITHUB_TOKEN`.

## Open WebUI tool

Open WebUI calls a *user* tool server from your browser, so it reaches this laptop's `127.0.0.1`:

1. Make sure `serve` runs (open *Ecosystem Status*) and that the Open WebUI origin, such as `https://chat.example`, is in `owui_origins`.
2. In Open WebUI open **Settings → Tools**, add a tool server with the URL `http://127.0.0.1:<serve_port>/openapi.json` (for example
   `http://127.0.0.1:8765/openapi.json`) and no authentication, and save.
3. In a chat, enable the tool; the model can call `getEcosystemStatus`.

The workstation's Open WebUI runs inside Windows Sandbox, which cannot reach the laptop's loopback, so add the tool in the laptop Open
WebUI.

## What is collected

Each collector has a timeout. A failure shows `unknown` with a one-line reason and never stops the others. Times are the laptop's local
time.

- **members**: `gh api` with your login. The release is the newest published one, pre-releases included (GraphQL's `latestRelease`
  skips pre-releases); drafts are skipped. While every release listed so far is a draft, older pages (100 each, at most 10) are read;
  past them the release is `unknown` with that reason.
- **handoff**: the issue body or comment of `handoff`.
- **billing**: `gh api /users/<user>/settings/billing/usage?year=Y&month=M`, products matching `copilot`.
- **workstation**: one `ssh -o BatchMode=yes -o ConnectTimeout=8 <alias>` with read-only commands (`systemctl is-active` of Open WebUI,
  `systemctl list-units 'postgresql*'`, Ollama's version over the workstation's loopback, `df -h /`), and an HTTP GET of
  `<workstation_owui_url>/api/version` from the laptop. It never writes, restarts or connects to PostgreSQL. If Ollama does not answer,
  the reason names the port and curl's exit code (7: nothing answers on that port; check `workstation_ollama_port`).
- **laptop**: Windows Sandbox present, `docker desktop status` (never starts Docker Desktop), Ollama at `127.0.0.1:11434`, Python's
  version, and whether `thirdparty_owui_url` answers.
- **requirements**: each file through `gh api repos/<repo>/contents/<path>`; rows whose state starts with Verified, Partial, Planned,
  Implemented or specified. In each table the state is read from the column named `status_column` (default `Status`, matched in any
  case); a table without that column uses its first column whose filled cells mostly start with one of those states, such as a
  `Verification` column with cells like `Verified: ...` or `Planned: ...`. A file where no table has such a column is `unknown` with
  that reason, not 0 rows. The page shows which column was counted.

In the full view, every `unknown`, whether a whole section or a single value inside one, carries a one-line reason.

## Public view

For an audience, set `"display": "public"`, or open `http://127.0.0.1:<serve_port>/?view=public` (also `/status.json?view=public`).
The query only narrows: with `display` set to `public`, `?view=full` still shows the public view. The collectors and
`/openapi.json` do not change; the view is made when the page and the JSON are written.

| Section | Public view |
|---|---|
| members, requirements | As in the full view (names and counts) |
| billing | Only the level, no figures: `ok`, `warn` (80% of `included_credits` used) or `over` (more than `included_credits` used, or a net amount above 0) |
| handoff | Only the Stream and State columns, without the issue or comment it comes from; links become `[link]`, addresses `[address]` and long ids `[id]` |
| workstation | Open WebUI, PostgreSQL and Ollama as `up`, `down` or `unknown`, with the version when up, for example `Open WebUI 0.13.4: up` |
| laptop | Windows Sandbox, Docker Desktop, Ollama, Python and Laptop Open WebUI, in the same way |

No host, address, port, unit name, ssh alias, URL or reason text from the workstation or the laptop appears; a section that could not
be collected shows `unknown` with "details are hidden in the public view".

## Build the installer kit

From a clean checkout of the commit to release (the folder name is the first 12 hex digits of that commit):

```
python -m concentrator.kit build --out kit-concentrator\<12-hex commit> --release-tag concentrator-v0.1.1
python -m concentrator.kit verify kit-concentrator\<12-hex commit>
```

It downloads the NSIS 3.10 zip pinned in `installer/pins.json`, checks its sha256, compiles `nsis/concentrator.nsi` with the pinned
defines, script commands and flags, and writes `concentrator-installer.exe` and `SHA256SUMS`. It installs nothing. A release attaches
both files to the tag `concentrator-vX.Y.Z`.
