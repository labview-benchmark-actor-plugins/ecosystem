"""The persona's canonical folder (ecosystem#24): only the listed keys of each approved source reach it, the manifest names every
source by SHA-256, and a source that is not what was approved stops the build and leaves the previous folder."""
import hashlib
import io
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from concentrator import canonical, cli, config

UTC = timezone.utc
START = datetime(2026, 12, 4, 6, 15, 13, 638000, tzinfo=UTC)  # 07:15:13.638 at UTC+01:00
SECRET = "C:\\Users\\someone\\customer project\\Main.vi"


def epoch_us(moment):
    return (moment - datetime(1970, 1, 1, tzinfo=UTC)) // timedelta(microseconds=1)


def local(moment):
    return (moment + timedelta(hours=1)).strftime("%H:%M:%S.%f")[:13]


def call_xml(name, at, resource=None, parameter="VISA resource name", process="customer.exe"):
    given = f'<parameter name="{parameter}">{resource}</parameter>' if resource else ""
    return (f'<call type="NI-VISA" description="{name}" process="{process}" thread="0x00001A2B">'
            '<status type="ViStatus" code="0x00000000" name="VI_SUCCESS"/>'
            f'<input time="{local(at)}">{given}<parameter name="buffer"><buffer>SECRETBUFFER</buffer></parameter></input>'
            f'<output time="{local(at + timedelta(microseconds=100))}"><parameter name="return count">5</parameter></output></call>')


class Capture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(os.path.realpath(tmp.name))
        self.run_dir = self.dir / "run-0123abcd"
        traces = self.run_dir / "NITraces"
        traces.mkdir(parents=True)
        self.det = traces / "Main Application Instance.det"
        self.det.write_bytes(b"DETT" * 100)
        self.events = []
        for run in range(3):
            begin = START + timedelta(milliseconds=50 * run + (900 if run == 2 else 0))
            for event_type, after in ((25, 0), (27, 10), (28, 20), (26, 40)):
                at = begin + timedelta(milliseconds=after)
                self.events.append({"index": len(self.events), "eventType": event_type, "evtSubType": 0, "threadID": 23,
                                    "callChainID": 7, "timeStamp": "3847200913.638381", "epochUs": str(epoch_us(at)),
                                    "epochMs": epoch_us(at) / 1000, "message": SECRET, "vi": "Main.vi"})
        self.dett_doc = {"schema": canonical.DETT_SCHEMA, "totalBytes": 400, "consumedBytes": 400, "isOverflowed": False,
                         "rootClass": "DETT.DataServer.TraceData", "messageCount": len(self.events), "events": self.events}
        self.dett_path = self.dir / "dett-events.raw.json"
        self.write_dett()
        calls = [call_xml("viOpenDefaultRM", START - timedelta(seconds=3))]
        for event in self.events[::4]:
            at = datetime.fromtimestamp(int(event["epochUs"]) / 1e6, UTC)
            calls += [call_xml("VISA Write", at + timedelta(milliseconds=3), "COM5"),
                      call_xml("VISA Read", at + timedelta(milliseconds=30), "COM5", parameter="rsrcName")]
        calls.append(call_xml("VISA Close", START + timedelta(milliseconds=1001), "\\\\secret-host\\share"))
        (traces / "NI IO Trace Capture.xml").write_text(f'<?xml version="1.0"?>\n<iotracelog>{"".join(calls)}</iotracelog>\n',
                                                         encoding="utf-8")
        (traces / "DETT Trace.txt").write_text(SECRET, encoding="utf-8")
        rows = [{"ms": epoch_us(START) // 1000 + 250 * i, "cpuPct": 10.5 + i, "diskPct": 1.25 * i, "ramMb": 28000,
                 "host": "CUSTOMER-PC", "disks": [{"name": "0 C:", "readMBs": 0.5, "writeMBs": 2.0 * i},
                                                  {"name": "1 D:", "readMBs": 0, "writeMBs": 0}]} for i in range(5)]
        (self.run_dir / "resources.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        gpus = [{"ms": epoch_us(START) // 1000 + 250 * i, "gpus": [{"index": 0, "name": "GPU of CUSTOMER-PC", "memoryTotalMb": 8151,
                 "memoryUsedMb": 0, "powerW": 5.0 + i, "temperatureC": 50, "utilizationPct": 0}]} for i in range(5)]
        (self.run_dir / "gpu.jsonl").write_text("".join(json.dumps(g) + "\n" for g in gpus), encoding="utf-8")
        self.verdict = self.dir / "stage6-verdict.json"
        self.verdict.write_text(json.dumps({
            "schema": canonical.VERDICT_SCHEMA, "verdict": "PASS", "fps": 12, "capture": {"frames": 12, "spanMs": 1000},
            "events": {"total": 12, "runClose": 3, "runCloseInFrames": 3},
            "thresholds": {"clockP50Ms": 100, "clockP95Ms": 143.333, "indicatorP95Ms": 233.333},
            "clock": {"tiles": [{"tile": [18, 89], "changes": 1, "p50Ms": 63.318, "p95Ms": 63.318, "maxMs": 63.318}]},
            "indicator": {"tile": [4, 3], "changes": 3, "matched": 3, "expected": 3, "p50Ms": 105.973, "p95Ms": 226.16,
                          "maxMs": 226.16}}), encoding="utf-8")
        self.out = self.dir / "data" / "canonical"

    def write_dett(self):
        self.dett_path.write_text(json.dumps(self.dett_doc), encoding="utf-8")

    def build(self, offset="+01:00"):
        return canonical.build(self.run_dir, self.verdict, self.dett_path, self.out, offset)

    def read(self, name):
        return (self.out / name).read_bytes()


class TestBuild(Capture):
    def test_only_the_listed_keys_reach_the_folder(self):
        self.build()
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), sorted(canonical.FILES))
        everything = b"".join(self.read(name) for name in canonical.FILES)
        for secret in (b"customer", b"Main.vi", b"SECRETBUFFER", b"CUSTOMER-PC", b"secret-host", b"C:", b"D:", b"\\"):
            self.assertNotIn(secret, everything)
        events = json.loads(self.read(canonical.DETT_EVENTS))["events"]
        self.assertEqual(set(events[0]), set(canonical.EVENT_INTEGERS) | {"timeStamp", "epochUs", "epochMs"})
        calls = [json.loads(line) for line in self.read(canonical.NI_CALLS).splitlines()]
        self.assertEqual(calls[1], {"type": "NI-VISA", "name": "VISA Write", "thread": "0x00001A2B", "resource": "COM5",
                                    "status": "VI_SUCCESS", "start": local(START + timedelta(milliseconds=3)),
                                    "end": local(START + timedelta(milliseconds=3, microseconds=100))})
        self.assertEqual(calls[2]["resource"], "COM5", "rsrcName names the resource too")
        self.assertIsNone(calls[-1]["resource"], "a resource that is not a VISA serial name becomes null")
        resources = json.loads(self.read(canonical.RESOURCES).splitlines()[1])
        self.assertEqual([d["name"] for d in resources["disks"]], [0, 1])
        self.assertEqual(self.read(canonical.VERDICT), self.verdict.read_bytes())

    def test_the_manifest_names_each_file_and_its_source_by_sha256(self):
        manifest = self.build()
        self.assertEqual(json.loads(self.read(canonical.MANIFEST)), manifest)
        self.assertEqual((manifest["schema"], manifest["capture"], manifest["utcOffset"]),
                         (canonical.MANIFEST_SCHEMA, "run-0123abcd", "+01:00"))
        sources = {canonical.DETT_EVENTS: self.det, canonical.NI_CALLS: self.run_dir / "NITraces" / "NI IO Trace Capture.xml",
                   canonical.VERDICT: self.verdict, canonical.RESOURCES: self.run_dir / "resources.jsonl",
                   canonical.GPU: self.run_dir / "gpu.jsonl"}
        for entry in manifest["files"]:
            data = self.read(entry["name"])
            self.assertEqual((entry["bytes"], entry["sha256"]), (len(data), hashlib.sha256(data).hexdigest()))
            if entry["name"] == canonical.SUMMARY:
                self.assertEqual(entry["derivedFrom"], list(sources))
                continue
            source = sources[entry["name"]].read_bytes()
            self.assertEqual(entry["source"], {"name": sources[entry["name"]].name, "bytes": len(source),
                                               "sha256": hashlib.sha256(source).hexdigest()})
        self.assertEqual(canonical.summary_sha256(canonical.read_manifest(self.out)),
                         hashlib.sha256(self.read(canonical.SUMMARY)).hexdigest())

    def test_the_summary_states_counts_and_times_and_cites_each_source(self):
        manifest = self.build()
        text = self.read(canonical.SUMMARY).decode("ascii")
        self.assertNotIn('"', text)
        lines = text.splitlines()
        self.assertEqual(len(lines), 6)
        self.assertIn("recorded on 2026-12-04; times are the laptop clock (UTC+01:00)", lines[0])
        for line, entry in zip(lines[1:], manifest["files"]):
            self.assertIn(f"SHA-256 {entry['source']['sha256']}", line)
        self.assertIn("3 complete runs (types 25, 27, 28, 26 in order); first event 07:15:13.638, last 07:15:14.678", lines[1])
        self.assertIn("Run length, 25 to 26: always 40. Time between run closes: min 50, p50 50, p95 950, max 950; "
                      "the max follows run 2, closed at 07:15:13.728.", lines[1])
        self.assertIn("VISA Write: 3, of which 3 between the first and last DETT event, 0 before and 0 after", lines[2])
        self.assertIn("minus the start (25) of the k-th DETT run: always 3.", lines[2])
        self.assertIn("per resource COM5: 6.", lines[2])
        self.assertIn("4,3: 3 changes, 3 of 3 runs matched", lines[3])
        self.assertIn("disk 1 readMBs always 0, writeMBs always 0", lines[4])
        self.assertIn("GPU 0 utilizationPct always 0", lines[5])

    def test_another_utc_offset_moves_the_local_times(self):
        self.assertEqual(self.build("-07:00")["utcOffset"], "-07:00")
        self.assertIn("first event 23:15:13.638", self.read(canonical.SUMMARY).decode("ascii"))
        with self.assertRaisesRegex(canonical.CanonicalError, "UTC offset"):
            self.build("1:00")


class TestRefusals(Capture):
    def assert_refused(self, pattern):
        with self.assertRaisesRegex(canonical.CanonicalError, pattern):
            self.build()

    def test_dett_events_not_read_in_full_from_this_det_are_refused_and_the_old_folder_stays(self):
        self.build()
        before = {name: self.read(name) for name in canonical.FILES}
        self.dett_doc["consumedBytes"] = 399
        self.write_dett()
        self.assert_refused("not read in full from this .det")
        self.assertEqual({name: self.read(name) for name in canonical.FILES}, before)
        self.assertEqual(sorted(p.name for p in self.out.parent.iterdir()), ["canonical"])

    def test_an_overflowed_or_miscounted_trace_is_refused(self):
        self.dett_doc["isOverflowed"] = True
        self.write_dett()
        self.assert_refused("overflowed")
        self.dett_doc["isOverflowed"] = False
        self.dett_doc["messageCount"] = 11
        self.write_dett()
        self.assert_refused("messageCount")

    def test_a_value_that_is_not_plain_stops_the_build(self):
        xml = self.run_dir / "NITraces" / "NI IO Trace Capture.xml"
        xml.write_text(xml.read_text(encoding="utf-8").replace('description="VISA Close"', 'description="C:\\x\\y.vi"'),
                       encoding="utf-8")
        self.assert_refused("call 8 name is not a plain value")
        self.assertFalse(self.out.exists())

    def test_a_verdict_holding_a_path_is_refused(self):
        doc = json.loads(self.verdict.read_text(encoding="utf-8"))
        doc["source"] = SECRET
        self.verdict.write_text(json.dumps(doc), encoding="utf-8")
        self.assert_refused("holds a path")

    def test_a_second_det_is_refused(self):
        (self.run_dir / "NITraces" / "older.det").write_bytes(b"x")
        self.assert_refused(r"exactly one \*\.det file, not 2")


class TestCli(Capture):
    def test_builds_into_the_data_folder_and_reports_a_refusal(self):
        cfg_path = self.out.parent / config.CONFIG_NAME
        argv = ["canonical", "--run", str(self.run_dir), "--verdict", str(self.verdict), "--dett-events", str(self.dett_path),
                "--utc-offset", "+01:00"]
        out, err = io.StringIO(), io.StringIO()
        with patch.dict("os.environ", {config.CONFIG_ENV: str(cfg_path)}), patch("sys.stderr", err):
            self.assertEqual(cli.main(argv, out=out), 0)
            self.assertIn(f"wrote {config.canonical_dir(cfg_path)} (capture run-0123abcd, UTC+01:00)", out.getvalue())
            sha = hashlib.sha256(self.read(canonical.SUMMARY)).hexdigest()
            self.assertIn(f"  summary.txt  {len(self.read(canonical.SUMMARY))} bytes  SHA-256 {sha}", out.getvalue())
            self.dett_doc["totalBytes"] = 1
            self.write_dett()
            self.assertEqual(cli.main(argv, out=io.StringIO()), 2)
        self.assertIn("CanonicalError: the DETT events were not read in full", err.getvalue())


if __name__ == "__main__":
    unittest.main()
