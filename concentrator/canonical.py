"""The persona's canonical folder (ecosystem#24): derived files of one canonical capture, built on this laptop.

The operator approved each derived file on ecosystem discussion #25 (D1, D2 (a), D3b): the DETT events as the Benchmark Actor's
`dett-events.mjs` prints them from the run's `.det`, `stage6-verdict.json`, `resources.jsonl` with each disk named by its position,
`gpu.jsonl`, and the calls of the run's NI I/O Trace `.xml` export with only their type, name, thread ID, VISA resource name, status
and start and end time. Each derived file keeps only listed keys, and every kept value must be a number or a plain token, so no path,
machine or application name, window title, process ID or serial buffer reaches the folder; anything else stops the build.

`summary.txt` is the persona's question material: counts and times computed from the derived files alone. `manifest.json` lists
every file with its size and SHA-256 and the size and SHA-256 of the canonical source it came from, so a finding cites the source.
"""
import hashlib
import json
import math
import re
import shutil
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

MANIFEST = "manifest.json"
SUMMARY = "summary.txt"
DETT_EVENTS = "dett-events.json"
NI_CALLS = "ni-io-trace-calls.jsonl"
VERDICT = "stage6-verdict.json"
RESOURCES = "resources.jsonl"
GPU = "gpu.jsonl"
FILES = (DETT_EVENTS, NI_CALLS, VERDICT, RESOURCES, GPU, SUMMARY, MANIFEST)
MANIFEST_SCHEMA = "ecosystem/persona-canonical@1"
DETT_SCHEMA = "labview-benchmark-actor/dett-events@1"
VERDICT_SCHEMA = "labview-benchmark-actor/dett-timing-verdict@1"
EVENT_INTEGERS = ("index", "eventType", "evtSubType", "threadID", "callChainID")
RUN = (25, 27, 28, 26)  # one benchmark run in DETT, as dett-events.mjs counts it; 26 is the VI's close
RESOURCE_KEYS = ("ms", "cpuPct", "diskPct", "ramMb")
DISK_KEYS = ("readMBs", "writeMBs")
GPU_KEYS = ("index", "utilizationPct", "memoryUsedMb", "memoryTotalMb", "powerW", "temperatureC")
RESOURCE_PARAMETERS = ("VISA resource name", "rsrcName")
VISA_RESOURCE = re.compile(r"^(COM\d{1,3}|ASRL\d{1,3}::INSTR)$")
TOKEN = re.compile(r"^[A-Za-z][A-Za-z0-9 _-]{0,63}$")
STATUS = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
THREAD = re.compile(r"^0x[0-9A-Fa-f]{1,16}$")
TIME_OF_DAY = re.compile(r"^([01]\d|2[0-3]):([0-5]\d):([0-5]\d)(?:\.(\d{1,6}))?$")
TIMESTAMP = re.compile(r"^\d{1,29}(\.\d{1,28})?$")
DIGITS = re.compile(r"^\d{1,20}$")
FILE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,99}$")
OFFSET = re.compile(r"^([+-])(0\d|1[0-4]):([0-5]\d)$")
LOCAL_PATH = re.compile(r"\\|[A-Za-z]:/")
SUMMARY_TEXT = re.compile(r"^[ -!#-\[\]-~\n]*$")  # printable ASCII and newlines, without a double quote or a backslash
DAY_US = 86_400_000_000
CHUNK = 1 << 20


class CanonicalError(Exception):
    """A source is missing or is not what the operator approved; the folder is left as it was."""


def file_digest(path):
    h, n = hashlib.sha256(), 0
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(CHUNK), b""):
            h.update(chunk)
            n += len(chunk)
    return n, h.hexdigest()


def one(folder, pattern):
    found = sorted(p for p in Path(folder).glob(pattern) if p.is_file()) if Path(folder).is_dir() else []
    if len(found) != 1:
        raise CanonicalError(f"{folder} must hold exactly one {pattern} file, not {len(found)}")
    if not FILE_NAME.match(found[0].name):
        raise CanonicalError(f"the name of the {pattern} file in {folder} is not a plain file name")
    return found[0]


def number(value, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise CanonicalError(f"{what} is not a number")
    return value


def integer(value, what):
    if isinstance(value, bool) or not isinstance(value, int):
        raise CanonicalError(f"{what} is not a whole number")
    return value


def token(value, pattern, what):
    if not isinstance(value, str) or not pattern.match(value):
        raise CanonicalError(f"{what} is not a plain value")
    return value


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from strings(v)


def load_json(raw, what):
    try:
        return json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as e:
        raise CanonicalError(f"{what} is not JSON: {e}") from None


def compact(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=True)


def jsonl_bytes(rows):
    return "".join(compact(row) + "\n" for row in rows).encode("ascii")


# ---- the derived files ---------------------------------------------------------------------------------------------------------

def dett_events(raw, det_size):
    """Each event's index, type and subtype, thread and call chain IDs and time, as dett-events.mjs printed them from this .det."""
    doc = load_json(raw, "the DETT events")
    if not isinstance(doc, dict) or doc.get("schema") != DETT_SCHEMA:
        raise CanonicalError(f"the DETT events must be what dett-events.mjs prints ({DETT_SCHEMA})")
    if doc.get("totalBytes") != det_size or doc.get("consumedBytes") != det_size:
        raise CanonicalError("the DETT events were not read in full from this .det (its size differs)")
    if doc.get("isOverflowed") is not False:
        raise CanonicalError("the DETT trace overflowed")
    events = doc.get("events")
    if not isinstance(events, list) or not events or doc.get("messageCount") != len(events):
        raise CanonicalError("the DETT events do not match their messageCount")
    kept = []
    for i, e in enumerate(events):
        if not isinstance(e, dict):
            raise CanonicalError(f"DETT event {i} is not an object")
        ev = {k: integer(e.get(k), f"DETT event {i} {k}") for k in EVENT_INTEGERS}
        if ev["index"] != i:
            raise CanonicalError(f"DETT event {i} is out of order")
        ev["timeStamp"] = token(e.get("timeStamp"), TIMESTAMP, f"DETT event {i} timeStamp")
        ev["epochUs"] = token(e.get("epochUs"), DIGITS, f"DETT event {i} epochUs")
        ev["epochMs"] = number(e.get("epochMs"), f"DETT event {i} epochMs")
        kept.append(ev)
    return {"schema": DETT_SCHEMA, "messageCount": len(kept), "events": kept}


def verdict(raw):
    """stage6-verdict.json is copied as it is, once it is checked to be a stage 6 verdict that holds no path."""
    doc = load_json(raw, VERDICT)
    if not isinstance(doc, dict) or doc.get("schema") != VERDICT_SCHEMA:
        raise CanonicalError(f"{VERDICT} must be a stage 6 verdict ({VERDICT_SCHEMA})")
    if any(LOCAL_PATH.search(text) for text in strings(doc)):
        raise CanonicalError(f"{VERDICT} holds a path")
    return doc


def samples(raw, name):
    rows = []
    for n, line in enumerate(raw.decode("utf-8-sig", errors="strict").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            raise CanonicalError(f"{name} line {n} is not JSON") from None
        if not isinstance(row, dict):
            raise CanonicalError(f"{name} line {n} is not an object")
        rows.append((n, row))
    if not rows:
        raise CanonicalError(f"{name} holds no sample")
    return rows


def resources(raw):
    """CPU and disk busy, RAM in use and each disk's read and write MB/s; each disk is named by its position."""
    kept = []
    for n, row in samples(raw, RESOURCES):
        out = {k: number(row.get(k), f"{RESOURCES} line {n} {k}") for k in RESOURCE_KEYS}
        disks = row.get("disks")
        if not isinstance(disks, list):
            raise CanonicalError(f"{RESOURCES} line {n} has no disk list")
        out["disks"] = [{"name": i, **{k: number(d.get(k) if isinstance(d, dict) else None, f"{RESOURCES} line {n} disk {i} {k}")
                                       for k in DISK_KEYS}} for i, d in enumerate(disks)]
        kept.append(out)
    return kept


def gpus(raw):
    """Each GPU's utilization, memory, power and temperature."""
    kept = []
    for n, row in samples(raw, GPU):
        listed = row.get("gpus")
        if not isinstance(listed, list):
            raise CanonicalError(f"{GPU} line {n} has no GPU list")
        kept.append({"ms": number(row.get("ms"), f"{GPU} line {n} ms"),
                     "gpus": [{k: number(g.get(k) if isinstance(g, dict) else None, f"{GPU} line {n} GPU {i} {k}") for k in GPU_KEYS}
                              for i, g in enumerate(listed)]})
    return kept


def ni_calls(path):
    """Each call of the NI I/O Trace .xml export: its type, name, thread ID, VISA resource name, status, and start and end time."""
    calls, root = [], None
    try:
        for event, el in ET.iterparse(str(path), events=("start", "end")):
            if root is None:
                root = el
            if event != "end" or el.tag != "call":
                continue
            n = len(calls) + 1
            status, given, done = el.find("status"), el.find("input"), el.find("output")
            if status is None or given is None or done is None:
                raise CanonicalError(f"NI I/O Trace call {n} lacks its status, input or output")
            resource = None
            for parameter in given.iter("parameter"):
                value = (parameter.text or "").strip()
                if parameter.get("name") in RESOURCE_PARAMETERS and VISA_RESOURCE.match(value):
                    resource = value
                    break
            calls.append({"type": token(el.get("type"), TOKEN, f"NI I/O Trace call {n} type"),
                          "name": token(el.get("description"), TOKEN, f"NI I/O Trace call {n} name"),
                          "thread": token(el.get("thread"), THREAD, f"NI I/O Trace call {n} thread"),
                          "resource": resource,
                          "status": token(status.get("name"), STATUS, f"NI I/O Trace call {n} status"),
                          "start": token(given.get("time"), TIME_OF_DAY, f"NI I/O Trace call {n} start"),
                          "end": token(done.get("time"), TIME_OF_DAY, f"NI I/O Trace call {n} end")})
            root.clear()
    except ET.ParseError as e:
        raise CanonicalError(f"the NI I/O Trace export is not XML: {e}") from None
    if not calls:
        raise CanonicalError("the NI I/O Trace export holds no call")
    return calls


# ---- the summary ---------------------------------------------------------------------------------------------------------------

def pick(values, q):
    """Nearest-rank percentile."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(q * len(ordered)) - 1)]


def fmt(value):
    if isinstance(value, bool) or value is None:
        return "none" if value is None else str(value).lower()
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return f"{value:.3f}".rstrip("0").rstrip(".")
    return value if isinstance(value, str) and TOKEN.match(value) else "?"


def spread(values):
    if not values:
        return "none"
    if min(values) == max(values):
        return f"always {fmt(values[0])}"
    return f"min {fmt(min(values))}, p50 {fmt(pick(values, 0.5))}, p95 {fmt(pick(values, 0.95))}, max {fmt(max(values))}"


def clock(us):
    """Microseconds since local midnight as HH:MM:SS.mmm."""
    h, rest = divmod(us, 3_600_000_000)
    m, rest = divmod(rest, 60_000_000)
    s, rest = divmod(rest, 1_000_000)
    return f"{h:02}:{m:02}:{s:02}.{rest // 1000:03}"


def time_of_day_us(text):
    h, m, s, fraction = TIME_OF_DAY.match(text).groups()
    return ((int(h) * 60 + int(m)) * 60 + int(s)) * 1_000_000 + int((fraction or "").ljust(6, "0"))


def ms(us):
    return us / 1000


def source_text(name, entry):
    return f"{name}, from {entry['source']['name']} (SHA-256 {entry['source']['sha256']})"


def dett_line(entry, events, local):
    types = [e["eventType"] for e in events]
    epoch = [int(e["epochUs"]) for e in events]
    runs = [i for i in range(len(types) - 3) if tuple(types[i:i + 4]) == RUN]
    starts, closes = [local(epoch[i]) for i in runs], [local(epoch[i + 3]) for i in runs]
    gaps = [ms(closes[k + 1] - closes[k]) for k in range(len(closes) - 1)]
    threads = Counter(e["threadID"] for e in events)
    line = (f"{source_text(DETT_EVENTS, entry)}: {len(events)} events; by thread ID "
            f"{', '.join(f'{t}: {c}' for t, c in sorted(threads.items()))}; by event type "
            f"{', '.join(f'{t}: {c}' for t, c in sorted(Counter(types).items()))}; {len(runs)} complete runs "
            f"(types 25, 27, 28, 26 in order); first event {clock(local(epoch[0]))}, last {clock(local(epoch[-1]))}. "
            f"Run length, 25 to 26: {spread([ms(c - s) for s, c in zip(starts, closes)])}. Time between run closes: {spread(gaps)}")
    if gaps:
        widest = max(range(len(gaps)), key=gaps.__getitem__)
        line += f"; the max follows run {widest + 1}, closed at {clock(closes[widest])}"
    return line + ".", starts, (local(epoch[0]), local(epoch[-1]))


def ni_line(entry, calls, starts, window):
    first, last = window
    begin = [time_of_day_us(c["start"]) for c in calls]
    names, statuses = Counter(c["name"] for c in calls), Counter(c["status"] for c in calls)
    per_resource = Counter(c["resource"] for c in calls if c["resource"])
    line = (f"{source_text(NI_CALLS, entry)}: {len(calls)} calls from {clock(min(begin))} to {clock(max(begin))}; status "
            f"{', '.join(f'{s}: {n}' for s, n in statuses.most_common())}; most frequent "
            f"{', '.join(f'{n}: {c}' for n, c in names.most_common(6))}; per resource "
            f"{', '.join(f'{r}: {c}' for r, c in sorted(per_resource.items())) or 'none'}.")
    for name in ("VISA Write", "VISA Read"):
        at = [(b, time_of_day_us(c["end"])) for b, c in zip(begin, calls) if c["name"] == name]
        if not at:
            continue
        inside = [b for b, _ in at if first <= b <= last]
        line += (f" {name}: {len(at)}, of which {len(inside)} between the first and last DETT event, "
                 f"{sum(b < first for b, _ in at)} before and {sum(b > last for b, _ in at)} after; duration {spread([ms(e - b) for b, e in at])}.")
        if name == "VISA Write":
            if len(inside) == len(starts):
                line += (f" Start of the k-th VISA Write in that span minus the start (25) of the k-th DETT run: "
                         f"{spread([ms(w - s) for w, s in zip(sorted(inside), starts)])}.")
            else:
                line += f" Those {len(inside)} VISA Writes do not pair with the {len(starts)} DETT runs."
    marks = sorted([first, last] + [b for b in begin if first <= b <= last])
    quiet = max(range(len(marks) - 1), key=lambda k: marks[k + 1] - marks[k])
    return line + (f" Longest time with no call between the first and last DETT event: {fmt(ms(marks[quiet + 1] - marks[quiet]))} ms, "
                   f"from {clock(marks[quiet])}.")


def verdict_line(entry, doc):
    capture, events, indicator = (doc.get(k) if isinstance(doc.get(k), dict) else {} for k in ("capture", "events", "indicator"))
    thresholds = doc.get("thresholds") if isinstance(doc.get("thresholds"), dict) else {}
    line = (f"{VERDICT} (SHA-256 {entry['source']['sha256']}): verdict {fmt(doc.get('verdict'))}; {fmt(doc.get('fps'))} fps, "
            f"{fmt(capture.get('frames'))} frames over {fmt(capture.get('spanMs'))} ms; DETT events {fmt(events.get('total'))}, "
            f"run closes {fmt(events.get('runClose'))}, of which {fmt(events.get('runCloseInFrames'))} inside the frames; thresholds "
            f"clock p50 {fmt(thresholds.get('clockP50Ms'))}, clock p95 {fmt(thresholds.get('clockP95Ms'))}, indicator p95 "
            f"{fmt(thresholds.get('indicatorP95Ms'))}")
    clock_doc = doc.get("clock") if isinstance(doc.get("clock"), dict) else {}
    for tile in clock_doc.get("tiles") or []:
        if isinstance(tile, dict):
            line += (f"; clock tile {','.join(fmt(x) for x in tile.get('tile') or [])}: {fmt(tile.get('changes'))} changes, p50 "
                     f"{fmt(tile.get('p50Ms'))}, p95 {fmt(tile.get('p95Ms'))}, max {fmt(tile.get('maxMs'))}")
    if indicator:
        line += (f"; indicator tile {','.join(fmt(x) for x in indicator.get('tile') or [])}: {fmt(indicator.get('changes'))} changes, "
                 f"{fmt(indicator.get('matched'))} of {fmt(indicator.get('expected'))} runs matched, p50 {fmt(indicator.get('p50Ms'))}, "
                 f"p95 {fmt(indicator.get('p95Ms'))}, max {fmt(indicator.get('maxMs'))}")
    return line + "."


def resources_line(entry, rows, local):
    times = [local(int(r["ms"] * 1000)) for r in rows]
    line = (f"{RESOURCES} (SHA-256 {entry['source']['sha256']}): {len(rows)} samples from {clock(min(times))} to {clock(max(times))}; "
            f"cpuPct {spread([r['cpuPct'] for r in rows])}; diskPct {spread([r['diskPct'] for r in rows])}; ramMb "
            f"{spread([r['ramMb'] for r in rows])}")
    for i in range(max(len(r["disks"]) for r in rows)):
        disk = [r["disks"][i] for r in rows if len(r["disks"]) > i]
        line += (f"; disk {i} readMBs {spread([d['readMBs'] for d in disk])}, writeMBs {spread([d['writeMBs'] for d in disk])}")
    return line + "."


def gpu_line(entry, rows, local):
    times = [local(int(r["ms"] * 1000)) for r in rows]
    line = f"{GPU} (SHA-256 {entry['source']['sha256']}): {len(rows)} samples from {clock(min(times))} to {clock(max(times))}"
    for index in sorted({g["index"] for r in rows for g in r["gpus"]}):
        seen = [g for r in rows for g in r["gpus"] if g["index"] == index]
        line += (f"; GPU {fmt(index)} utilizationPct {spread([g['utilizationPct'] for g in seen])}, memoryUsedMb "
                 f"{spread([g['memoryUsedMb'] for g in seen])} of {fmt(max(g['memoryTotalMb'] for g in seen))}, powerW "
                 f"{spread([g['powerW'] for g in seen])}, temperatureC {spread([g['temperatureC'] for g in seen])}")
    return line + "."


def summary(capture, offset_text, offset_us, entries, dett, calls, verdict_doc, resource_rows, gpu_rows):
    epoch0 = int(dett["events"][0]["epochUs"])
    day_start = (epoch0 + offset_us) // DAY_US * DAY_US

    def local(epoch_us):
        return epoch_us + offset_us - day_start
    date = (datetime(1970, 1, 1) + timedelta(microseconds=day_start)).date().isoformat()
    dett_text, starts, window = dett_line(entries[DETT_EVENTS], dett["events"], local)
    lines = [f"Capture {capture}, recorded on {date}; times are the laptop clock (UTC{offset_text}) and durations are in ms.",
             dett_text, ni_line(entries[NI_CALLS], calls, starts, window), verdict_line(entries[VERDICT], verdict_doc),
             resources_line(entries[RESOURCES], resource_rows, local), gpu_line(entries[GPU], gpu_rows, local)]
    text = "\n".join(lines) + "\n"
    if not SUMMARY_TEXT.match(text):
        raise CanonicalError(f"{SUMMARY} would hold a character that cannot be passed to the persona")
    return text


# ---- the build -----------------------------------------------------------------------------------------------------------------

def utc_offset(text, first_epoch_us):
    """`text` is +HH:MM or -HH:MM; without it, this PC's offset at the first DETT event."""
    if text is None:
        delta = datetime.fromtimestamp(first_epoch_us / 1_000_000, timezone.utc).astimezone().utcoffset()
    else:
        found = OFFSET.match(text)
        if not found:
            raise CanonicalError("the UTC offset must look like +01:00")
        delta = timedelta(hours=int(found[2]), minutes=int(found[3])) * (-1 if found[1] == "-" else 1)
    minutes = int(delta.total_seconds()) // 60
    return f"{'-' if minutes < 0 else '+'}{abs(minutes) // 60:02}:{abs(minutes) % 60:02}", minutes * 60_000_000


def build(run_dir, verdict_path, dett_events_path, out_dir, offset=None):
    """Builds the folder beside `out_dir` and then swaps it in, so a failed build leaves the previous folder. Returns the manifest."""
    run_dir, out_dir = Path(run_dir), Path(out_dir)
    capture = run_dir.name
    if not FILE_NAME.match(capture):
        raise CanonicalError("the run folder's name is not a plain name")
    traces = run_dir / "NITraces"
    det, xml = one(traces, "*.det"), one(traces, "*.xml")
    sources = {DETT_EVENTS: det, NI_CALLS: xml, VERDICT: Path(verdict_path), RESOURCES: run_dir / RESOURCES, GPU: run_dir / GPU}
    try:
        digests = {name: file_digest(path) for name, path in sources.items()}
        raw_events = Path(dett_events_path).read_bytes()
        raw_verdict = sources[VERDICT].read_bytes()
        raw_resources, raw_gpu = sources[RESOURCES].read_bytes(), sources[GPU].read_bytes()
    except OSError as e:
        raise CanonicalError(f"cannot read a source: {e}") from None
    dett = dett_events(raw_events, digests[DETT_EVENTS][0])
    verdict_doc = verdict(raw_verdict)
    resource_rows, gpu_rows = resources(raw_resources), gpus(raw_gpu)
    calls = ni_calls(xml)
    offset_text, offset_us = utc_offset(offset, int(dett["events"][0]["epochUs"]))
    data = {DETT_EVENTS: (compact(dett) + "\n").encode("ascii"), NI_CALLS: jsonl_bytes(calls), VERDICT: raw_verdict,
            RESOURCES: jsonl_bytes(resource_rows), GPU: jsonl_bytes(gpu_rows)}
    entries = {}
    for name, blob in data.items():
        size, sha = digests[name]
        entries[name] = {"name": name, "bytes": len(blob), "sha256": hashlib.sha256(blob).hexdigest(),
                         "source": {"name": sources[name].name, "bytes": size, "sha256": sha}}
    entries[DETT_EVENTS]["reader"] = {"schema": DETT_SCHEMA, "bytes": len(raw_events), "sha256": hashlib.sha256(raw_events).hexdigest()}
    text = summary(capture, offset_text, offset_us, entries, dett, calls, verdict_doc, resource_rows, gpu_rows).encode("ascii")
    data[SUMMARY] = text
    entries[SUMMARY] = {"name": SUMMARY, "bytes": len(text), "sha256": hashlib.sha256(text).hexdigest(),
                        "derivedFrom": [DETT_EVENTS, NI_CALLS, VERDICT, RESOURCES, GPU]}
    manifest = {"schema": MANIFEST_SCHEMA, "capture": capture, "utcOffset": offset_text, "files": list(entries.values())}
    data[MANIFEST] = (json.dumps(manifest, indent=1, ensure_ascii=True) + "\n").encode("ascii")
    publish(out_dir, data)
    return manifest


def publish(out_dir, data):
    staging, old = out_dir.with_name(out_dir.name + ".new"), out_dir.with_name(out_dir.name + ".old")
    for folder in (staging, old):
        if folder.exists():
            shutil.rmtree(folder)
    staging.mkdir(parents=True)
    try:
        for name, blob in data.items():
            (staging / name).write_bytes(blob)
        if out_dir.exists():
            out_dir.rename(old)
        try:
            staging.rename(out_dir)
        except OSError:
            if old.exists() and not out_dir.exists():
                old.rename(out_dir)
            raise
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    shutil.rmtree(old, ignore_errors=True)


def read_manifest(folder):
    """The manifest of a built folder, or None; used by the persona to find the summary's SHA-256."""
    try:
        doc = json.loads((Path(folder) / MANIFEST).read_text(encoding="ascii"))
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict) or doc.get("schema") != MANIFEST_SCHEMA or not isinstance(doc.get("files"), list):
        return None
    return doc


def summary_sha256(manifest):
    for entry in manifest.get("files", []):
        if isinstance(entry, dict) and entry.get("name") == SUMMARY and isinstance(entry.get("sha256"), str):
            if re.match(r"^[0-9a-f]{64}$", entry["sha256"]):
                return entry["sha256"]
    return None
