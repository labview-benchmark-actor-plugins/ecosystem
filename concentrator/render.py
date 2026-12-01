"""Renders a status document as a short text summary and as the HTML page (it reloads itself every 60 s)."""
import html

TITLES = {"members": "Members", "handoff": "Handoff (#372)", "billing": "Copilot billing", "workstation": "Workstation",
          "laptop": "Laptop", "requirements": "Requirements"}


def _state(value):
    if isinstance(value, dict):
        if value.get("state") == "unknown":
            return f"unknown ({value.get('reason', '')})"
        for key in ("version", "status", "http"):
            if key in value:
                return f"HTTP {value[key]}" if key == "http" else str(value[key])
        return value.get("state", "")
    return str(value)


def release_label(row):
    release = row.get("release", "")
    if release == "unknown" and row.get("release_reason"):
        return f"unknown: {row['release_reason']}"
    return f"{release} (pre-release)" if row.get("prerelease") else release


def summary(section, name):
    if section.get("state") == "unknown":
        return f"unknown: {section.get('reason', '')}"
    if name == "members":
        rows = section["rows"]
        counts = {}
        for r in rows:
            key = r.get("ci", "unknown") if r.get("state") == "ok" else "unknown"
            counts[key] = counts.get(key, 0) + 1
        return f"{len(rows)} repos: " + ", ".join(f"{v} {k}" for k, v in sorted(counts.items()))
    if name == "handoff":
        return f"{len(section['rows'])} rows from {section['source']}"
    if name == "billing":
        return (f"{section['period']}: {section['credits']} credits used, {section['credits_left']} left of "
                f"{section['included_credits']}; gross {section['gross']:.2f}, net {section['net']:.2f}")
    if name == "workstation":
        pg = section.get("postgres", [])
        active = sum(1 for p in pg if p["active"] == "active")
        disk = section.get("disk_root", {})
        root = f"/ {disk['use']} used" if "use" in disk else f"/ {_state(disk)}"
        return (f"open-webui {section.get('owui_unit')}, postgres {active}/{len(pg)} active, ollama {_state(section.get('ollama'))}, "
                f"{root}, web {_state(section.get('owui_http', {}))}")
    if name == "laptop":
        return (f"sandbox {_state(section['sandbox'])}, docker {_state(section['docker'])}, ollama {_state(section['ollama'])}, "
                f"python {section['python']}, third-party Open WebUI {_state(section['thirdparty_owui'])}")
    if name == "requirements":
        parts = []
        for r in section["rows"]:
            if r.get("state") != "ok":
                parts.append(f"{r['repo']} {r['path']}: unknown ({r.get('reason', '')})")
            else:
                found = ", ".join(f"{v} {k}" for k, v in r["counts"].items() if v) or "0 rows"
                parts.append(f"{r['repo']} {r['path']}: {found}")
        return "; ".join(parts)
    return section.get("state", "")


def text(doc):
    lines = [f"Ecosystem status {doc['time']} ({doc['date']}), concentrator {doc['version']}"]
    if doc.get("note"):
        lines.append(f"  note: {doc['note']}")
    for name, section in doc["sections"].items():
        lines.append(f"  {name:<13}{section.get('state', ''):<9}{summary(section, name)}")
    return "\n".join(lines) + "\n"


def _e(value):
    return html.escape(str(value), quote=True)


def _table(header, rows):
    out = ["<table><thead><tr>", *(f"<th>{_e(h)}</th>" for h in header), "</tr></thead><tbody>"]
    for row in rows:
        out.append("<tr>" + "".join(f'<td class="{_e(c[1])}">{_e(c[0])}</td>' if isinstance(c, tuple) else f"<td>{_e(c)}</td>"
                                    for c in row) + "</tr>")
    out.append("</tbody></table>")
    return "".join(out)


def _ci(row):
    if row.get("state") != "ok":
        return (f"unknown: {row.get('reason', '')}", "unknown")
    ci = row.get("ci", "unknown")
    if ci == "unknown" and row.get("ci_reason"):
        return (f"unknown: {row['ci_reason']}", "unknown")
    return (ci, {"success": "ok", "failure": "bad", "cancelled": "bad", "timed_out": "bad"}.get(ci, "unknown"))


def _body(name, s):
    if s.get("state") == "unknown" and not s.get("owui_http"):
        return f'<p class="unknown">unknown: {_e(s.get("reason", ""))}</p>'
    if name == "members":
        rows = [(r["repo"], _ci(r), r.get("ci_workflow", ""), r.get("ci_at", ""), release_label(r),
                 r.get("open_prs", ""), r.get("open_issues", "")) for r in s["rows"]]
        return _table(("Repository", "Last CI run (default branch)", "Workflow", "At (local)", "Latest release", "Open PRs",
                       "Open issues"), rows)
    if name == "handoff":
        return f"<p>From {_e(s['source'])}.</p>" + _table(s["columns"], [(r["item"], r["status"]) for r in s["rows"]])
    if name == "requirements":
        rows = []
        for r in s["rows"]:
            if r.get("state") != "ok":
                rows.append((r["repo"], r["path"], "", (f"unknown: {r.get('reason', '')}", "unknown")))
            else:
                rows.append((r["repo"], r["path"], ", ".join(r.get("columns", [])),
                             ", ".join(f"{v} {k}" for k, v in r["counts"].items() if v) or "0 rows"))
        return _table(("Repository", "File", "Column", "Rows by status"), rows)
    pairs = []
    if s.get("state") == "unknown":
        pairs.append(("ssh", (f"unknown: {s.get('reason', '')}", "unknown")))
    for key, value in s.items():
        if key in ("state", "reason", "took_ms"):
            continue
        if isinstance(value, list):
            value = ", ".join(f"{v.get('unit')} {v.get('active')}" for v in value) or "none found"
        elif isinstance(value, dict) and "state" not in value:
            value = ", ".join(f"{k} {v}" for k, v in value.items()) or "unknown"
        elif isinstance(value, dict):
            value = (_state(value), "unknown" if value.get("state") == "unknown" else "ok")
        pairs.append((key.replace("_", " "), value))
    return _table(("Item", "Value"), pairs)


def page(doc):
    parts = [
        "<!DOCTYPE html>", '<html lang="en"><head><meta charset="utf-8">', '<meta http-equiv="refresh" content="60">',
        f"<title>Ecosystem status {_e(doc['time'])}</title>",
        "<style>body{font-family:Segoe UI,sans-serif;margin:1.5em;color:#222}table{border-collapse:collapse;margin:.4em 0 1.2em}"
        "th,td{border:1px solid #ccc;padding:.25em .6em;text-align:left;vertical-align:top}th{background:#f2f2f2}"
        ".unknown{color:#8a5a00}.bad{color:#b00020}.ok{color:#1b5e20}h2{margin-bottom:.2em}</style>",
        "</head><body>",
        f"<h1>Ecosystem status</h1><p>Collected at {_e(doc['time'])} on {_e(doc['date'])} (laptop time). "
        f"Concentrator {_e(doc['version'])}. This page reloads every 60 s; the data stays on this laptop.</p>",
    ]
    if doc.get("note"):
        parts.append(f'<p class="unknown">{_e(doc["note"])}</p>')
    for name, section in doc["sections"].items():
        parts.append(f"<h2>{_e(TITLES.get(name, name))}</h2>")
        parts.append(_body(name, section))
    parts.append("</body></html>\n")
    return "\n".join(parts)
