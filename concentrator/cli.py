"""python -m concentrator status [--json] [--html PATH] | serve [--port N] | stop | shortcuts [--remove]"""
import argparse
import json
import os
import sys
from pathlib import Path

from concentrator import __version__, collectors, config, render, server, shortcuts


def _print(text, out):
    try:
        out.write(text)
        out.flush()
    except (AttributeError, OSError, ValueError):
        pass


def collect(cfg, note, collect_all=collectors.collect_all):
    doc = collect_all(cfg)
    if note:
        doc["note"] = note
    return doc


def cmd_status(args, cfg, note, path, out, collect_all):
    doc = render.for_display(collect(cfg, note, collect_all), cfg["display"])
    page = render.page(doc)
    folder = collectors.write_files(doc, page, config.status_dir(path))
    if args.html:
        Path(args.html).write_text(page, encoding="utf-8", newline="\n")
    if args.json:
        _print(json.dumps(doc, indent=2) + "\n", out)
    else:
        _print(render.text(doc) + f"  wrote {folder / 'status.json'} and {folder / 'status.html'}\n", out)
    return 0


def cmd_serve(args, cfg, note, path, out, collect_all):
    port = args.port or cfg["serve_port"]
    folder = config.status_dir(path)
    display = cfg["display"]

    def write(doc):
        shown = render.for_display(doc, display)
        collectors.write_files(shown, render.page(shown), folder)

    cache = server.StatusCache(lambda: collect(cfg, note, collect_all), on_collect=write)
    # The working folder of a process cannot be removed, so the server leaves the install folder an uninstall removes.
    folder.parent.mkdir(parents=True, exist_ok=True)
    os.chdir(folder.parent)
    return server.serve(port, cache, cfg["owui_origins"], out, config.server_state(path), display)


def cmd_stop(path, out):
    rc, line = server.stop(config.server_state(path))
    _print(line + "\n", out if rc == 0 else sys.stderr)
    return rc


def cmd_shortcuts(args, cfg, note, path, out, ps):
    if args.remove:
        for line in shortcuts.remove(path):
            _print(line + "\n", out)
        return 0
    if note:
        _print(f"note: {note}\n", out)
    try:
        lines, errors = shortcuts.refresh(cfg, path, ps=ps)
    except (shortcuts.ShortcutError, OSError) as e:
        _print(f"ShortcutError: {e}\n", sys.stderr)
        return 2
    for line in lines:
        _print(line + "\n", out)
    for error in errors:
        _print(f"ShortcutError: {error}\n", sys.stderr)
    return 1 if errors else 0


def port_number(text):
    try:
        port = int(text)
    except ValueError:
        port = 0
    if not 1024 <= port <= 65535:
        raise argparse.ArgumentTypeError("the port must be a whole number from 1024 to 65535")
    return port


def parser():
    ap = argparse.ArgumentParser(prog="python -m concentrator", description="The ecosystem concentrator (laptop-only status).")
    ap.add_argument("--version", action="version", version=f"concentrator {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("status", help="collect the status, print a summary, write status.json and status.html")
    s.add_argument("--json", action="store_true", help="print the status document as JSON")
    s.add_argument("--html", metavar="PATH", help="also write the HTML page to PATH")
    v = sub.add_parser("serve", help="serve the page, /status.json and /openapi.json on 127.0.0.1")
    v.add_argument("--port", type=port_number, metavar="N", help="the port (default: serve_port)")
    sub.add_parser("stop", help="stop the server this configuration started (the installer and uninstaller run it)")
    h = sub.add_parser("shortcuts", help="write or refresh the Start Menu and Startup entries")
    h.add_argument("--remove", action="store_true", help="remove the entries and the generated files; keep the configuration")
    return ap


def main(argv=None, out=None, collect_all=collectors.collect_all, ps=shortcuts.default_ps):
    out = out if out is not None else sys.stdout
    if hasattr(out, "reconfigure"):
        try:
            out.reconfigure(errors="replace")
        except (OSError, ValueError):
            pass
    args = parser().parse_args(argv)
    path = config.config_path()
    if args.cmd == "stop":
        return cmd_stop(path, out)
    try:
        cfg, note = config.load(path)
    except config.ConfigError as e:
        if args.cmd == "shortcuts" and args.remove:
            cfg, note = dict(config.DEFAULTS), ""
        else:
            _print(f"ConfigError: {e}\n", sys.stderr)
            return 2
    if args.cmd == "status":
        return cmd_status(args, cfg, note, path, out, collect_all)
    if args.cmd == "serve":
        return cmd_serve(args, cfg, note, path, out, collect_all)
    return cmd_shortcuts(args, cfg, note, path, out, ps)
