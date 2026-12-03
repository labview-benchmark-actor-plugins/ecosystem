"""labview-benchmark-actor discussion #151, K4 and K9: the `partner files` check of a pull request (SyRS SYS-REQ-064 and
SYS-REQ-065). Commits are built with git plumbing in a temporary repository, so a path may be any string and a file any
bytes or a symlink without touching a checkout. The tests that need git or bash are skipped without them."""
import contextlib
import importlib.util
import io
import itertools
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = (ROOT / "partners" / "_template" / "intake.md").read_bytes()
WORKFLOW = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
OWNER, PARTNER = "svelderrainruiz", "suresh06-lv"
FOLDER = f"partners/{PARTNER}/"
requires_git = unittest.skipUnless(shutil.which("git"), "needs git")


def load_script():
    spec = importlib.util.spec_from_file_location("partner_check", ROOT / "tools" / "partner_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


pc = load_script()

INTAKE = """# Partner intake

## Copilot

- Agent: Copilot agent mode in VS Code
- Model: the picker's default model

## Steps

| Step | Estimated | Actual |
|---|---|---|
| Install with the partner choice | 10 | 12 |
| Capture run | 30 | 41 |

## Hardware

- CPU: 16 cores at 3.2 GHz
- GPU and driver: RTX 4070, driver 32.0.15.6094
- RAM: 32 GB
- Windows build: 10.0.26100.2605
- Monitors, each with resolution and refresh rate: 2560x1440 at 165 Hz; 1920x1080 at 60 Hz
- LabVIEW version: 2024 Q3, 64-bit (24.3.0.49152)
- DETT version: 24.3.0

## Files

- `stage6-verdict.json`
- The DETT trace `.det`: yes
"""
VERDICT = json.dumps({"schema": "labview-benchmark-actor/dett-timing-verdict@1", "verdict": "PASS", "events": 120,
                      "offsetMs": {"median": 16.7, "p95": 33.4}}, indent=2) + "\n"
# A DETT trace is a .NET BinaryFormatter stream: binary records around UTF-8 strings such as assembly names.
DET = b"\x00\x01\x00\x00\x00\xff\xff\xff\xff\x01" + b"DETT, Version=4.0.0.0, Culture=neutral, PublicKeyToken=null" + bytes(range(256)) * 4

# Built by concatenation, so that no secret-shaped string sits in this file.
SECRETS = {
    "a URL": ["see https" + "://example.org/run", "www" + ".example.org", "file" + ":///C:/data"],
    "a GitHub token": ["ghp_" + "A1b2C3d4E5" * 4, "github_pat_" + "11ABCDEFG0_" * 4],
    "a GitLab token": ["glpat-" + "x1Y2z3W4v5U6t7S8r9Q0"],
    "an AWS access key": ["AKIA" + "IOSFODNN7EXAMPLE"],
    "a Slack token": ["xoxb-" + "1234567890-abcdefghij"],
    "a private key": ["-----BEGIN " + "OPENSSH PRIVATE KEY-----", "-----BEGIN " + "PGP PRIVATE KEY BLOCK-----"],
    "an e-mail address": ["jane.doe" + "@example.com", "<ops+ci" + "@mail.example.co.uk>"],
    "an IPv4 address": ["host 192.168" + ".1.20", "10.0.0" + ".1:8080"],
    "an IPv6 address": ["fe80::1c2d:" + "3e4f:5a6b:7c8d%12", "[2001:db8::" + "ff00:42:8329]:443", "::" + "1"],
}
NOT_FOUND = [
    "labview-benchmark-actor/dett-timing-verdict@1", "experiments/dett-timing/crosscheck.mjs", "partners/<login>/",
    "12:30:45.250", "10:15", "std::string", "a:b:c", "24.3.0.49152", "1.2.3.4.5", "10.0.26100.2605", "32.0.15.6094",
    "DETT, Version=4.0.0.0, Culture=neutral", "version 1.2.3.4", "ghp_short", "AKIA1234", "2560x1440 at 165 Hz",
]


def run_git(repo, *args, data=None, env=None):
    return subprocess.run(["git", "-c", "user.name=Partner Test", "-c", "user.email=partner@example.invalid",
                           "-c", "commit.gpgsign=false", "-C", str(repo), *args],
                          input=data, capture_output=True, check=True, env=env).stdout.decode().strip()


class Repo:
    """Commits are written from blobs through a private index, with no work tree."""

    def __init__(self, path):
        self.path = path
        run_git(path, "init", "-q")
        self.env = {**os.environ, "GIT_INDEX_FILE": str(path / ".git" / "test-index")}

    def commit(self, parent=None, files=None, links=None, gitlinks=None, remove=()):
        run_git(self.path, "read-tree", *([parent] if parent else ["--empty"]), env=self.env)
        for path in remove:
            run_git(self.path, "update-index", "--force-remove", "--", path, env=self.env)
        for mode, entries in (("100644", files or {}), ("120000", links or {})):
            for path, data in entries.items():
                blob = run_git(self.path, "hash-object", "-w", "--stdin",
                               data=data if isinstance(data, bytes) else data.encode())
                run_git(self.path, "update-index", "--add", "--cacheinfo", f"{mode},{blob},{path}", env=self.env)
        for path, sha in (gitlinks or {}).items():
            run_git(self.path, "update-index", "--add", "--cacheinfo", f"160000,{sha},{path}", env=self.env)
        tree = run_git(self.path, "write-tree", env=self.env)
        return run_git(self.path, "commit-tree", tree, *(["-p", parent] if parent else []), "-m", "test", env=self.env)


def temp_repo(case):
    tmp = tempfile.TemporaryDirectory()
    case.addCleanup(tmp.cleanup)
    return Repo(Path(tmp.name))


@requires_git
class TestPullRequest(unittest.TestCase):
    def setUp(self):
        self.repo = temp_repo(self)
        self.base = self.repo.commit(files={"README.md": "# ecosystem\n", "partners/_template/intake.md": TEMPLATE,
                                            "partners/other-lv/intake.md": "# Partner intake\n",
                                            FOLDER + "intake.md": "# Partner intake\n", FOLDER + "old.txt": "x\n"})

    def head(self, **change):
        return self.repo.commit(self.base, **change)

    def check(self, head, author=PARTNER, author_type="User"):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = pc.main(["--author", author, "--author-type", author_type, "--owner", OWNER,
                            "--base", self.base, "--head", head, "--repo", str(self.repo.path)])
        return code, out.getvalue()

    def test_a_partner_may_add_change_and_delete_files_in_its_own_folder(self):
        head = self.head(files={FOLDER + "intake.md": INTAKE, FOLDER + "stage6-verdict.json": VERDICT,
                                FOLDER + "trace.det": DET}, remove=[FOLDER + "old.txt"])
        code, out = self.check(head, author="Suresh06-LV")
        self.assertEqual(code, 0, out)
        self.assertIn('author "Suresh06-LV": a partner', out)
        self.assertIn("no finding: 4 changed paths, 3 of them under partners/ scanned", out)

    def test_the_owner_and_bots_may_change_any_path(self):
        head = self.head(files={"README.md": "see https" + "://example.org\n", "partners/_template/intake.md": TEMPLATE + b"\n"},
                         remove=["partners/other-lv/intake.md"])
        for author, author_type, role in ((OWNER, "User", "the repository owner"), ("SVelderrainRuiz", "User", "the repository owner"),
                                          ("dependabot[bot]", "Bot", "a bot"), ("Copilot", "Bot", "a bot")):
            with self.subTest(author=author):
                code, out = self.check(head, author, author_type)
                self.assertEqual(code, 0, out)
                self.assertIn(f'author "{author}": {role}', out)

    def test_a_partner_change_outside_its_folder_fails(self):
        cases = [
            ({"files": {"docs/notes.md": "x\n"}}, '"docs/notes.md": added'),
            ({"files": {"README.md": "changed\n"}}, '"README.md": changed'),
            ({"remove": ["README.md"]}, '"README.md": deleted'),
            ({"remove": ["README.md"], "files": {FOLDER + "README.md": "# ecosystem\n"}}, '"README.md": deleted'),
            ({"remove": [FOLDER + "old.txt"], "files": {"docs/old.txt": "x\n"}}, '"docs/old.txt": added'),
            ({"files": {".github/workflows/ci.yml": "name: ci\n"}}, '".github/workflows/ci.yml": added'),
            ({"files": {"partners/other-lv/intake.md": "mine\n"}}, '"partners/other-lv/intake.md": changed'),
            ({"files": {"partners/_template/intake.md": "mine\n"}}, '"partners/_template/intake.md": changed'),
            ({"files": {"partners/suresh06-lv-2/intake.md": "x\n"}}, '"partners/suresh06-lv-2/intake.md": added'),
            ({"files": {"Partners/suresh06-lv/intake.md": "x\n"}}, '"Partners/suresh06-lv/intake.md": added'),
            ({"remove": [FOLDER + "intake.md", FOLDER + "old.txt"], "files": {"partners/suresh06-lv": "x\n"}},
             '"partners/suresh06-lv": added'),
        ]
        for change, line in cases:
            with self.subTest(line):
                code, out = self.check(self.head(**change))
                self.assertEqual(code, 1, out)
                self.assertIn(f"{line} outside partners/{PARTNER}/\n1 finding;", out)

    def test_a_symlink_or_submodule_in_its_folder_fails(self):
        cases = [
            ({"links": {FOLDER + "link": "../../README.md"}}, f'"{FOLDER}link": a symlink'),
            ({"remove": [FOLDER + "old.txt"], "links": {FOLDER + "old.txt": "../../README.md"}}, f'"{FOLDER}old.txt": a symlink'),
            ({"gitlinks": {FOLDER + "sub": self.base}}, f'"{FOLDER}sub": not a regular file'),
        ]
        for change, line in cases:
            with self.subTest(line):
                code, out = self.check(self.head(**change))
                self.assertEqual(code, 1, out)
                self.assertIn(line + "\n", out)

    def test_a_secret_fails_the_check_and_is_not_printed(self):
        secret = "jane.doe" + "@example.com"
        code, out = self.check(self.head(files={FOLDER + "intake.md": f"# Partner intake\n- Agent: {secret}\n"}))
        self.assertEqual(code, 1, out)
        self.assertIn(f'"{FOLDER}intake.md" line 2: an e-mail address\n', out)
        self.assertNotIn("jane.doe", out)
        self.assertNotIn("example.com", out)

    def test_an_unknown_commit_or_a_missing_git_exits_2(self):
        code, out = self.check("0" * 40)
        self.assertEqual(code, 2, out)
        self.assertIn("partner files: git diff failed: ", out)
        with mock.patch.object(pc.subprocess, "run", side_effect=FileNotFoundError(2, "No such file", "git")):
            code, out = self.check(self.base)
        self.assertEqual(code, 2, out)
        self.assertIn("partner files: git could not run: FileNotFoundError", out)


class TestContent(unittest.TestCase):
    def check(self, data, path=FOLDER + "intake.md", login=PARTNER):
        lines, count, _scanned = pc.check([pc.Entry("A", "100644", "0" * 40, path)], login, lambda _blob: data)
        return lines, count

    def test_each_kind_is_found_in_text_and_binary_files_and_never_printed(self):
        binary = bytes(range(256))  # holds one b"\n", so a secret after it is on line 2
        for kind, samples in SECRETS.items():
            for n, secret in enumerate(samples):
                for path, data, line in ((FOLDER + "intake.md", f"# Partner intake\n\n- CPU: {secret}\n".encode(), 3),
                                         (FOLDER + "trace.det", binary + secret.encode() + binary, 2)):
                    with self.subTest(kind=kind, sample=n, path=path):
                        self.assertEqual(self.check(data, path), ([f'"{path}" line {line}: {kind}'], 1))

    def test_versions_times_the_template_and_a_trace_are_not_findings(self):
        for text in NOT_FOUND:
            self.assertEqual(pc.scan(text), [], text)
        for data in (TEMPLATE, INTAKE.encode(), VERDICT.encode(), DET):
            self.assertEqual(self.check(data), ([], 0))

    def test_utf16_files_are_scanned(self):
        cases = [
            (("\ufeffcontact: jane.doe" + "@example.com\n").encode("utf-16-le"), "an e-mail address"),
            (("\ufeffcontact: jane.doe" + "@example.com\n").encode("utf-16-be"), "an e-mail address"),
            (b"\xff\xfe" + b"see http" + b"://example.org\n", "a URL"),
        ]
        for data, kind in cases:
            with self.subTest(kind=kind, data=data[:2]):
                lines, count = self.check(data)
                self.assertEqual(count, 1, lines)
                self.assertIn(kind, lines[0])

    def test_a_finding_in_a_path_is_withheld(self):
        lines, count = self.check(b"fine\n", FOLDER + "jane.doe" + "@example.com.md")
        self.assertEqual((lines, count), ([f'"{FOLDER}<withheld>": an e-mail address in the path'], 1))

    def test_no_printed_line_can_start_a_workflow_command(self):
        lines, count = self.check(b"see http" + b"://example.org\n", FOLDER + "x\n::error::y", login="other-lv")
        self.assertEqual(count, 2)
        for line in lines:
            self.assertNotIn("\n", line)
            self.assertTrue(line.startswith('"partners/'), line)

    def test_a_file_shows_at_most_20_findings(self):
        lines, count = self.check("".join(f"10.0.0.{n}\n" for n in range(1, 26)).encode())
        self.assertEqual(count, 25)
        self.assertEqual(len(lines), 21)
        self.assertEqual(lines[-1], f'"{FOLDER}intake.md": 5 more findings')


class TestUsage(unittest.TestCase):
    def test_a_bad_argument_exits_2(self):
        good = ["--author", PARTNER, "--author-type", "User", "--owner", OWNER, "--base", "a" * 40, "--head", "b" * 40]
        for flag, value in (("--base", "abc123"), ("--head", "B" * 40), ("--owner", "bad owner"), ("--author", "bad login!")):
            argv = good.copy()
            argv[argv.index(flag) + 1] = value
            with self.subTest(flag=flag):
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
                    pc.main(argv)
                self.assertEqual(cm.exception.code, 2)


def run_blocks(text):
    """Every run: value of a workflow, block scalars included."""
    lines, blocks = text.splitlines(), []
    for i, line in enumerate(lines):
        m = re.match(r"( *)(- )?run: ?(.*)$", line)
        if m is None:
            continue
        key = len(m[1]) + len(m[2] or "")
        if m[3] in ("|", "|-", ">", ">-"):
            body = itertools.takewhile(lambda l: not l.strip() or len(l) - len(l.lstrip()) > key, lines[i + 1:])
            blocks.append("\n".join(body))
        else:
            blocks.append(m[3])
    return blocks


class TestWorkflow(unittest.TestCase):
    def test_no_run_block_holds_an_expression(self):
        blocks = run_blocks(WORKFLOW)
        self.assertGreater(len(blocks), 5)
        for block in blocks:
            self.assertNotIn("${{", block)

    @requires_git
    @unittest.skipUnless(shutil.which("bash"), "needs bash")
    def test_the_job_passes_the_event_through_env_to_the_check(self):
        lines = WORKFLOW.splitlines()
        start = lines.index("  partner-files:")
        end = next((i for i in range(start + 1, len(lines)) if re.match(r" ?\S", lines[i])), len(lines))
        job = "\n".join(lines[start:end]) + "\n"
        for line in ("    name: partner files\n", "    if: github.event_name == 'pull_request'\n", "          fetch-depth: 0\n"):
            self.assertIn(line, job)
        self.assertEqual(dict(re.findall(r"^ {10}([A-Z_]+): (.+)$", job, re.M)), {
            "PR_AUTHOR": "${{ github.event.pull_request.user.login }}",
            "PR_AUTHOR_TYPE": "${{ github.event.pull_request.user.type }}",
            "REPO_OWNER": "${{ github.repository_owner }}",
            "BASE_SHA": "${{ github.event.pull_request.base.sha }}",
            "HEAD_SHA": "${{ github.event.pull_request.head.sha }}",
        })
        run = re.search(r"^ {8}run: python3 (tools/partner_check\.py .+)$", job, re.M)[1]
        repo = temp_repo(self)
        base = repo.commit(files={"README.md": "x\n"})
        for files, expected in (({FOLDER + "intake.md": INTAKE}, 0), ({"docs/x.md": "x\n"}, 1)):
            event = {"PR_AUTHOR": PARTNER, "PR_AUTHOR_TYPE": "User", "REPO_OWNER": OWNER, "BASE_SHA": base,
                     "HEAD_SHA": repo.commit(base, files=files)}
            r = subprocess.run(["bash", "-e", "-c", f"{shlex.quote(sys.executable)} {run}"], cwd=ROOT, capture_output=True,
                               text=True, env={**os.environ, **event, "GIT_DIR": str(repo.path / ".git")})
            self.assertEqual(r.returncode, expected, r.stdout + r.stderr)
            self.assertIn(f'author "{PARTNER}": a partner', r.stdout)


if __name__ == "__main__":
    unittest.main()
