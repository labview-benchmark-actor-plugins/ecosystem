"""ecosystem-control#491: the concentrator's configuration, collectors, rendering and command line. Every outside call is a fake:
no gh, ssh, docker, network or stub executable is ever started."""
import base64
import json
import os
import re
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from concentrator import cli, collectors, config, render

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "concentrator" / "concentrator.example.json"
NOW = datetime(2026, 12, 1, 15, 4, 5).astimezone()


class FakeRun:
    """Answers by the first rule whose needle is in the joined argv; records every call."""

    def __init__(self, *rules):
        self.rules = list(rules)
        self.calls = []

    def __call__(self, argv, timeout):
        self.calls.append((list(argv), timeout))
        joined = " ".join(argv)
        for needle, answer in self.rules:
            if needle in joined:
                if isinstance(answer, Exception):
                    raise answer
                return answer
        raise AssertionError(f"unexpected command {argv}")


class FakeHttp:
    def __init__(self, answers):
        self.answers = answers
        self.calls = []

    def __call__(self, url, timeout, direct=False):
        self.calls.append((url, direct))
        answer = self.answers.get(url, collectors.ToolError(f"{url}: refused"))
        if isinstance(answer, Exception):
            raise answer
        return answer


def ok(data):
    return 0, json.dumps(data), ""


def gh_fail(message="HTTP 404: Not Found (https://api.github.com/x)"):
    return 1, "", f"gh: {message}\n"


def cfg(**over):
    c = json.loads(json.dumps(config.DEFAULTS))
    c.update(over)
    return c


MEMBER = {"data": {"repository": {"defaultBranchRef": {"name": "main"}, "latestRelease": {"tagName": "v1.2.0"},
                                  "pullRequests": {"totalCount": 2}, "issues": {"totalCount": 5}}}}
RUNS = {"workflow_runs": [{"conclusion": "failure", "name": "ci", "updated_at": "2026-12-01T13:00:00Z"}]}


class TestConfig(unittest.TestCase):
    def test_missing_file_gives_defaults_and_a_note(self):
        with tempfile.TemporaryDirectory() as d:
            c, note = config.load(Path(d) / "concentrator.json")
        self.assertEqual(c["serve_port"], 8765)
        self.assertIn("using defaults", note)

    def test_values_merge_over_defaults(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.json"
            p.write_text(json.dumps({"serve_port": 9000, "billing": {"user": "someone"}}), encoding="utf-8")
            c, note = config.load(p)
        self.assertEqual((c["serve_port"], c["billing"]["user"], c["billing"]["included_credits"], note), (9000, "someone", 0, ""))

    def test_bad_port_and_bad_json_are_refused(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.json"
            for text in ('{"serve_port": 80}', '{"serve_port": "8765"}', "[1]", "{not json", '{"owui_origins": "https://a"}'):
                p.write_text(text, encoding="utf-8")
                with self.assertRaises(config.ConfigError):
                    config.load(p)

    def test_paths_are_absolute_and_follow_localappdata_and_the_override(self):
        self.assertEqual(config.config_path({"LOCALAPPDATA": "/la"}), Path(os.path.abspath("/la/Ecosystem/concentrator.json")))
        self.assertEqual(config.config_path({"LOCALAPPDATA": "/la", config.CONFIG_ENV: "/t/c.json"}), Path(os.path.abspath("/t/c.json")))
        self.assertEqual(config.config_path({config.CONFIG_ENV: os.path.join("custom", "c.json")}), Path.cwd() / "custom" / "c.json")
        self.assertEqual(config.status_dir(Path("/la/Ecosystem/concentrator.json")), Path("/la/Ecosystem/status"))
        self.assertEqual(config.server_state(Path("/la/Ecosystem/concentrator.json")), Path("/la/Ecosystem/status/server.json"))

    def test_concurrent_writers_never_share_a_staging_file(self):
        real, inner = os.replace, []

        def replace(src, dst):
            if not inner:
                inner.append(dst)
                collectors.write_files({"n": "inner"}, "inner", folder)
            real(src, dst)

        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            with patch.object(config.os, "replace", replace):
                collectors.write_files({"n": "outer"}, "outer", folder)
            self.assertEqual(sorted(p.name for p in folder.iterdir()), ["status.html", "status.json"])
            self.assertEqual(json.loads((folder / "status.json").read_text(encoding="utf-8")), {"n": "outer"})
            self.assertEqual((folder / "status.html").read_text(encoding="utf-8"), "outer")

    def test_example_config_has_every_key_and_no_real_host(self):
        text = EXAMPLE.read_text(encoding="utf-8")
        data = json.loads(text)
        self.assertLessEqual(set(config.DEFAULTS), set(data))
        hosts = re.findall(r"https?://([^/:\"]+)", text)
        self.assertTrue(hosts)
        for host in hosts:
            self.assertTrue(host.endswith(".example") or host == "127.0.0.1", host)
        self.assertIsNone(re.search(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", text))
        self.assertNotIn("@", text)
        self.assertNotIn("\\", text)
        self.assertTrue(all(m.startswith("example-owner/") for m in data["members"]))
        config.load(EXAMPLE)


class TestMembers(unittest.TestCase):
    def test_success_reads_ci_release_and_counts(self):
        run = FakeRun(("graphql", ok(MEMBER)), ("actions/runs", ok(RUNS)))
        s = collectors.collect_members(cfg(members=["o/r"]), run)
        row = s["rows"][0]
        self.assertEqual((s["state"], row["state"], row["ci"], row["release"], row["open_prs"], row["open_issues"]),
                         ("ok", "ok", "failure", "v1.2.0", 2, 5))
        self.assertNotIn("Z", row["ci_at"])
        self.assertRegex(row["ci_at"], r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$")
        argv = run.calls[1][0]
        self.assertIn("repos/o/r/actions/runs?branch=main&status=completed&per_page=1", argv)
        self.assertEqual(argv[:2], ["gh", "api"])

    def test_gh_failure_is_unknown_with_a_reason(self):
        s = collectors.collect_members(cfg(members=["o/r", "not a repo"]), FakeRun(("graphql", gh_fail("Could not resolve"))))
        self.assertEqual([r["state"] for r in s["rows"]], ["unknown", "unknown"])
        self.assertIn("Could not resolve", s["rows"][0]["reason"])
        self.assertIn("owner/repo", s["rows"][1]["reason"])

    def test_graphql_error_and_failed_runs_call(self):
        s = collectors.collect_members(cfg(members=["o/r"]), FakeRun(("graphql", ok({"errors": [{"message": "no access"}]}))))
        self.assertEqual(s["rows"][0]["reason"], "no access")
        s = collectors.collect_members(cfg(members=["o/r"]), FakeRun(("graphql", ok(MEMBER)), ("actions", gh_fail())))
        self.assertEqual((s["rows"][0]["state"], s["rows"][0]["ci"]), ("ok", "unknown"))

    def test_no_members_is_unknown(self):
        self.assertEqual(collectors.collect_members(cfg(), FakeRun())["state"], "unknown")

    def test_gh_runs_with_the_operators_login_not_a_token(self):
        with patch.dict("os.environ", {"GH_TOKEN": "t", "GITHUB_TOKEN": "t"}):
            env = collectors.tool_env()
        self.assertNotIn("GH_TOKEN", env)
        self.assertNotIn("GITHUB_TOKEN", env)
        self.assertEqual(env["GH_PROMPT_DISABLED"], "1")


HANDOFF = """intro
| Time | Item | Status |
|---|---|---|
| 16:30 | x | On track |

| Stream | Owner | State | Next step |
|---|---|---|---|
| wei04 | Laptop | **Done** | Merged |
| [ecosystem](https://e) | Laptop | """ + "long " * 80 + """| next |
| a \\| b | o | ok | n |
"""


class TestHandoff(unittest.TestCase):
    def test_success_picks_the_stream_table_and_trims_the_state(self):
        run = FakeRun(("issues/comments/7", ok({"body": HANDOFF})))
        s = collectors.collect_handoff(cfg(handoff={"repo": "o/c", "issue": 372, "comment_id": 7, "first_column": "Stream"}), run)
        self.assertEqual(s["state"], "ok")
        self.assertEqual(s["columns"], ["Stream", "State"])
        self.assertEqual([r["item"] for r in s["rows"]], ["wei04", "ecosystem", "a | b"])
        self.assertEqual(s["rows"][0]["status"], "Done")
        self.assertLessEqual(len(s["rows"][1]["status"]), 200)
        self.assertTrue(s["rows"][1]["status"].endswith("\u2026"))
        self.assertEqual(s["source"], "o/c#372")

    def test_issue_body_when_no_comment(self):
        run = FakeRun(("repos/o/c/issues/372", ok({"body": HANDOFF})))
        s = collectors.collect_handoff(cfg(handoff={"repo": "o/c", "issue": 372, "comment_id": 0, "first_column": "Nope"}), run)
        self.assertEqual(s["rows"][0]["item"], "16:30")

    def test_failures_are_unknown(self):
        h = {"repo": "o/c", "issue": 372, "comment_id": 7}
        self.assertIn("404", collectors.collect_handoff(cfg(handoff=h), FakeRun(("comments", gh_fail())))["reason"])
        self.assertIn("no table", collectors.collect_handoff(cfg(handoff=h), FakeRun(("comments", ok({"body": "none"}))))["reason"])
        self.assertEqual(collectors.collect_handoff(cfg(), FakeRun())["state"], "unknown")
        bad = collectors.collect_handoff(cfg(handoff=h), FakeRun(("comments", (0, "not json", ""))))
        self.assertIn("not JSON", bad["reason"])


USAGE = {"usageItems": [
    {"product": "Copilot", "sku": "premium", "quantity": 120.5, "grossAmount": 4.82, "netAmount": 0.0},
    {"product": "copilot_agent", "sku": "x", "quantity": 10, "grossAmount": 0.4, "netAmount": 0.4},
    {"product": "Actions", "sku": "linux", "quantity": 999, "grossAmount": 9.0, "netAmount": 9.0},
]}


class TestBilling(unittest.TestCase):
    def test_success_sums_copilot_products_only(self):
        run = FakeRun(("billing/usage", ok(USAGE)))
        s = collectors.collect_billing(cfg(billing={"user": "someone", "included_credits": 300}), run, NOW)
        self.assertEqual((s["state"], s["items"], s["credits"], s["gross"], s["net"], s["credits_left"], s["period"]),
                         ("ok", 2, 130.5, 5.22, 0.4, 169.5, "2026-12"))
        self.assertEqual(run.calls[0][0], ["gh", "api", "/users/someone/settings/billing/usage?year=2026&month=12"])

    def test_failures_are_unknown(self):
        self.assertIn("not set", collectors.collect_billing(cfg(), FakeRun(), NOW)["reason"])
        b = {"user": "someone", "included_credits": 1}
        self.assertIn("403", collectors.collect_billing(cfg(billing=b), FakeRun(("billing", gh_fail("HTTP 403"))), NOW)["reason"])
        self.assertIn("usageItems", collectors.collect_billing(cfg(billing=b), FakeRun(("billing", ok({}))), NOW)["reason"])


REMOTE = """@@owui
active
@@pg
postgresql.service loaded active exited PostgreSQL RDBMS
postgresql@16-main.service loaded active running PostgreSQL Cluster 16-main
@@ollama
{"version":"0.12.3"}
@@df
Filesystem      Size  Used Avail Use% Mounted on
/dev/nvme0n1p2  1.8T  700G  1.1T  40% /
"""
WS = {"workstation_ssh_alias": "ws", "workstation_owui_url": "http://workstation.example:8080"}


class TestWorkstation(unittest.TestCase):
    def test_success_parses_every_read_only_fact(self):
        run = FakeRun(("ssh", (0, REMOTE, "")))
        http = FakeHttp({"http://workstation.example:8080/api/version": (200, b'{"version":"0.13.4"}')})
        s = collectors.collect_workstation(cfg(**WS), run, http)
        self.assertEqual((s["state"], s["owui_unit"], s["ollama"], s["disk_root"]["use"], s["owui_http"]["version"]),
                         ("ok", "active", "0.12.3", "40%", "0.13.4"))
        self.assertEqual([p["active"] for p in s["postgres"]], ["active", "active"])
        argv = run.calls[0][0]
        self.assertEqual(argv[:6], ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "ws"])
        self.assertEqual(http.calls, [("http://workstation.example:8080/api/version", True)])

    def test_the_remote_command_only_reads(self):
        script = collectors.remote_script("open-webui.service", 11434)
        self.assertNotIn("55432", script)
        for word in ("restart", "start ", "stop", "enable", "disable", "rm ", ">", "psql", "tee", "kill", "sudo", "-X POST"):
            self.assertNotIn(word, script.replace("is-active", ""))
        self.assertIn("systemctl is-active open-webui.service", script)
        self.assertIn("curl -s --max-time 5 http://127.0.0.1:11434/api/version", script)
        self.assertIn("df -h /", script)

    def test_ssh_failure_is_unknown_but_keeps_the_web_check(self):
        run = FakeRun(("ssh", (255, "", "ssh: connect to host ws port 22: Connection timed out\n")))
        s = collectors.collect_workstation(cfg(**WS), run, FakeHttp({}))
        self.assertEqual((s["state"], s["owui_http"]["state"]), ("unknown", "unknown"))
        self.assertIn("Connection timed out", s["reason"])
        s = collectors.collect_workstation(cfg(**WS), FakeRun(("ssh", collectors.ToolError("ssh timed out after 25 s"))), FakeHttp({}))
        self.assertIn("timed out", s["reason"])
        self.assertIn("no sections", collectors.collect_workstation(cfg(**WS), FakeRun(("ssh", (0, "", ""))), FakeHttp({}))["reason"])

    def test_an_alias_that_could_be_an_option_is_refused(self):
        for alias in ("", "-oProxyCommand=x", "a b"):
            run = FakeRun()
            s = collectors.collect_workstation(cfg(workstation_ssh_alias=alias), run, FakeHttp({}))
            self.assertEqual((s["state"], run.calls), ("unknown", []))


class TestLaptop(unittest.TestCase):
    ENV = {"windir": "C:\\Windows"}

    def test_success(self):
        run = FakeRun(("docker desktop status", (0, "Name   Value\nStatus running\n", "")))
        http = FakeHttp({"http://127.0.0.1:11434/api/version": (200, b'{"version":"0.40.16"}'), "https://chat.example": (200, b"")})
        s = collectors.collect_laptop(cfg(thirdparty_owui_url="https://chat.example"), run, http, self.ENV, lambda p: True)
        self.assertEqual((s["sandbox"], s["docker"]["status"], s["ollama"]["version"], s["thirdparty_owui"]["http"]),
                         ("present", "running", "0.40.16", 200))
        self.assertRegex(s["python"], r"^\d+\.\d+\.\d+")
        self.assertIn(("https://chat.example", False), http.calls)

    def test_docker_not_running_is_a_state_and_never_a_start(self):
        run = FakeRun(("docker desktop status", (1, "", "Could not retrieve status. Is Docker Desktop running?\n")))
        s = collectors.collect_laptop(cfg(), run, FakeHttp({}), self.ENV, lambda p: False)
        self.assertEqual((s["sandbox"], s["docker"]["status"]), ("absent", "not running"))
        self.assertEqual([c[0] for c in run.calls], [["docker", "desktop", "status"]])

    def test_failures_are_unknown(self):
        run = FakeRun(("docker", collectors.ToolError("docker is not installed or not on PATH")))
        s = collectors.collect_laptop(cfg(thirdparty_owui_url="https://chat.example"), run, FakeHttp({}), {}, lambda p: True)
        self.assertEqual((s["sandbox"], s["docker"]["state"], s["ollama"]["state"], s["thirdparty_owui"]["state"]),
                         ("unknown", "unknown", "unknown", "unknown"))
        self.assertIn("refused", s["thirdparty_owui"]["reason"])
        s = collectors.collect_laptop(cfg(), FakeRun(("docker", (3, "", "boom"))), FakeHttp({}), self.ENV, lambda p: True)
        self.assertIn("exit 3", s["docker"]["reason"])
        self.assertIn("not set", s["thirdparty_owui"]["reason"])


SRS = """| ID | Requirement | Status |
|---|---|---|
| R-1 | a | specified |
| R-2 | b | `Verified` 2026 |
| R-3 | c | Partial (x) |
| R-4 | d | rejected |
| R-5 | e | **Implemented** |
| R-6 | f | Planned |

| Other | Columns |
|---|---|
| specified | x |
"""


class TestRequirements(unittest.TestCase):
    def test_success_counts_rows_by_status(self):
        content = base64.b64encode(SRS.encode()).decode()
        run = FakeRun(("contents/docs/srs.md", ok({"encoding": "base64", "content": content})))
        s = collectors.collect_requirements(cfg(requirement_sources=[{"repo": "o/r", "path": "docs/srs.md"}]), run)
        row = s["rows"][0]
        self.assertEqual(row["counts"], {"Verified": 1, "Partial": 1, "Planned": 1, "Implemented": 1, "specified": 1})
        self.assertEqual(row["total"], 5)

    def test_failures_are_unknown(self):
        src = [{"repo": "o/r", "path": "a.md"}, {"repo": "o/r", "path": "../x"}, "junk"]
        s = collectors.collect_requirements(cfg(requirement_sources=src), FakeRun(("contents", gh_fail())))
        self.assertEqual([r["state"] for r in s["rows"]], ["unknown"] * 3)
        big = collectors.collect_requirements(cfg(requirement_sources=src[:1]), FakeRun(("contents", ok({"encoding": "none"}))))
        self.assertIn("base64", big["rows"][0]["reason"])
        self.assertEqual(collectors.collect_requirements(cfg(), FakeRun())["state"], "unknown")


class TestCollectAll(unittest.TestCase):
    def test_a_crash_and_a_hang_become_unknown_and_never_stop_the_run(self):
        def run(argv, timeout):
            if argv[0] == "docker":
                time.sleep(0.6)
            raise RuntimeError("collector bug")
        doc = collectors.collect_all(cfg(members=["o/r"], handoff={"repo": "o/c", "issue": 1}), run=run, http=FakeHttp({}),
                                     now=NOW, env={}, exists=lambda p: False,
                                     timeouts=dict.fromkeys(collectors.COLLECTORS, 0.3))
        s = doc["sections"]
        self.assertEqual(list(s), list(collectors.COLLECTORS))
        self.assertIn("RuntimeError: collector bug", s["handoff"]["reason"])
        self.assertIn("timed out after 0.3 s", s["laptop"]["reason"])
        self.assertTrue(all(v["state"] in ("ok", "unknown") for v in s.values()))
        # The hung worker is a daemon thread, so `status` can exit without waiting for it.
        hung = [t for t in threading.enumerate() if t.name == "collector-laptop"]
        self.assertTrue(hung and all(t.daemon for t in hung))
        time.sleep(0.4)

    def test_a_result_after_its_own_deadline_is_a_timeout(self):
        def slow(seconds):
            def collect(*args):
                time.sleep(seconds)
                return {"state": "ok"}
            return collect

        limits = {**dict.fromkeys(collectors.COLLECTORS, 2.0), "handoff": 0.05}
        with patch.object(collectors, "collect_members", slow(0.3)), patch.object(collectors, "collect_handoff", slow(0.15)):
            doc = collectors.collect_all(cfg(), run=FakeRun(("docker", (1, "", "Is Docker Desktop running?"))), http=FakeHttp({}),
                                         now=NOW, env={}, exists=lambda p: False, timeouts=limits)
        self.assertEqual(doc["sections"]["members"]["state"], "ok")
        self.assertEqual(doc["sections"]["handoff"], {"state": "unknown", "reason": "timed out after 0.05 s"})

    def test_an_overdue_collector_stops_calling_out(self):
        timeouts = []

        def run(argv, timeout):
            timeouts.append(timeout)
            time.sleep(0.1)
            raise collectors.ToolError("down")

        doc = collectors.collect_all(cfg(members=[f"o/r{i}" for i in range(30)]), run=run, http=FakeHttp({}), now=NOW, env={},
                                     exists=lambda p: False, timeouts=dict.fromkeys(collectors.COLLECTORS, 0.25))
        self.assertIn("timed out after 0.25 s", doc["sections"]["members"]["reason"])
        for t in threading.enumerate():
            if t.name.startswith("collector-"):
                t.join(1)
        self.assertFalse([t.name for t in threading.enumerate() if t.name.startswith("collector-")])
        self.assertTrue(all(0 < t <= 0.25 for t in timeouts), timeouts)
        self.assertLess(len(timeouts), 10)

    def test_times_are_local_hh_mm_ss_without_z_or_utc(self):
        doc = collectors.collect_all(cfg(), run=FakeRun(("docker", (1, "", "Is Docker Desktop running?"))), http=FakeHttp({}),
                                     env={}, exists=lambda p: False)
        self.assertRegex(doc["time"], r"^\d\d:\d\d:\d\d$")
        text = json.dumps(doc)
        self.assertNotIn("UTC", text)
        self.assertIsNone(re.search(r"\d\dZ", text))
        self.assertEqual(collectors.local_time("2026-12-01T13:00:00Z"),
                         datetime.fromisoformat("2026-12-01T13:00:00+00:00").astimezone().strftime("%Y-%m-%d %H:%M:%S"))


def sample_doc():
    return {"schema": 1, "version": "0.1.0", "date": "2026-12-01", "time": "15:04:05", "sections": {
        "members": {"state": "ok", "rows": [{"repo": "o/r", "state": "ok", "ci": "success", "release": "v1", "open_prs": 1,
                                             "open_issues": 2, "ci_workflow": "ci", "ci_at": "2026-12-01 14:00:00"},
                                            {"repo": "o/x", "state": "unknown", "reason": "gone"}]},
        "handoff": {"state": "ok", "source": "o/c#372", "columns": ["Stream", "State"],
                    "rows": [{"item": "<script>alert(1)</script>", "status": "Done & dusted"}]},
        "billing": {"state": "ok", "period": "2026-12", "items": 2, "credits": 130.5, "gross": 5.22, "net": 0.4,
                    "included_credits": 300, "credits_left": 169.5},
        "workstation": {"state": "unknown", "reason": "ssh: timed out", "owui_http": {"state": "ok", "version": "0.13.4"}},
        "laptop": {"state": "ok", "sandbox": "present", "docker": {"state": "ok", "status": "not running"},
                   "ollama": {"state": "unknown", "reason": "refused"}, "python": "3.14.4",
                   "thirdparty_owui": {"state": "ok", "http": 200}},
        "requirements": {"state": "unknown", "reason": "no requirement_sources in the configuration"}}}


class TestRender(unittest.TestCase):
    def test_text_has_one_line_per_section(self):
        out = render.text(sample_doc())
        self.assertTrue(out.startswith("Ecosystem status 15:04:05 (2026-12-01)"))
        for name in collectors.COLLECTORS:
            self.assertRegex(out, rf"\n  {name}\s+(ok|unknown)\s")
        self.assertIn("1 success, 1 unknown", out)
        self.assertIn("130.5 credits used, 169.5 left of 300", out)
        self.assertIn("unknown: ssh: timed out", out)

    def test_html_escapes_reloads_and_shows_local_time(self):
        page = render.page(sample_doc())
        self.assertIn('<meta http-equiv="refresh" content="60">', page)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", page)
        self.assertNotIn("<script>", page)
        self.assertIn("Done &amp; dusted", page)
        self.assertIn("Collected at 15:04:05", page)
        self.assertIn("0.13.4", page)
        self.assertNotIn("UTC", page)


class TestCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.cfg = self.dir / "concentrator.json"
        self.cfg.write_text(json.dumps({"serve_port": 8799}), encoding="utf-8")
        env = patch.dict("os.environ", {config.CONFIG_ENV: str(self.cfg)})
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_status_json_writes_both_files(self):
        out = Out()
        rc = cli.main(["status", "--json", "--html", str(self.dir / "copy.html")], out=out, collect_all=lambda c: sample_doc())
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out.text)["time"], "15:04:05")
        self.assertEqual(json.loads((self.dir / "status" / "status.json").read_text(encoding="utf-8"))["date"], "2026-12-01")
        self.assertIn("refresh", (self.dir / "status" / "status.html").read_text(encoding="utf-8"))
        self.assertTrue((self.dir / "copy.html").is_file())
        self.assertEqual(sorted(p.name for p in (self.dir / "status").iterdir()), ["status.html", "status.json"])

    def test_status_text_and_a_bad_config(self):
        out = Out()
        self.assertEqual(cli.main(["status"], out=out, collect_all=lambda c: sample_doc()), 0)
        self.assertIn("wrote", out.text)
        self.cfg.write_text("{bad", encoding="utf-8")
        with patch("sys.stderr", Out()) as err:
            self.assertEqual(cli.main(["status"], out=Out(), collect_all=lambda c: sample_doc()), 2)
        self.assertIn("ConfigError", err.text)


class Out:
    def __init__(self):
        self.text = ""

    def write(self, s):
        self.text += s

    def flush(self):
        pass


if __name__ == "__main__":
    unittest.main()
