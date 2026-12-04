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
ADMIN = "an administrator of the repository"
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

# Tokens, keys, e-mail addresses and URLs are built by concatenation, so that no secret-shaped string sits in this file.
# The IP addresses are from the documentation ranges (RFC 5737, RFC 3849), ::1 is the IPv6 loopback and [::] and ::%12 the
# unspecified address. xn--p1ai is a punycode top-level domain.
SECRETS = {
    "a URL": ["see https" + "://example.org/run", "www" + ".example.org", "file" + ":///C:/data"],
    "a GitHub token": ["ghp_" + "A1b2C3d4E5" * 4, "github_pat_" + "11ABCDEFG0_" * 4],
    "a GitLab token": ["glpat-" + "x1Y2z3W4v5U6t7S8r9Q0"],
    "an AWS access key": ["AKIA" + "IOSFODNN7EXAMPLE"],
    "a Slack token": ["xoxb-" + "1234567890-abcdefghij"],
    "a private key": ["-----BEGIN " + "OPENSSH PRIVATE KEY-----", "-----BEGIN " + "PGP PRIVATE KEY BLOCK-----"],
    "an e-mail address": ["jane.doe" + "@example.com", "<ops+ci" + "@mail.example.co.uk>", "contact" + "@example.xn--p1ai"],
    "an IPv4 address": ["host 192.0.2.20", "198.51.100.1:8080", "203.0.113.7"],
    "an IPv6 address": ["2001:db8::1c2d:3e4f:5a6b:7c8d%12", "[2001:db8::ff00:42:8329]:443", "::1", "[::]:8765", "::%12"],
}
NOT_FOUND = [
    "labview-benchmark-actor/dett-timing-verdict@1", "experiments/dett-timing/crosscheck.mjs", "partners/<login>/",
    "12:30:45.250", "10:15", "std::string", "a:b:c", "24.3.0.49152", "192.0.2.4.5", "10.0.26100.2605", "32.0.15.6094",
    "DETT, Version=4.0.0.0, Culture=neutral", "version 192.0.2.4", "ghp_short", "AKIA1234", "2560x1440 at 165 Hz",
    "::: note", "a ::::: b", ":: Run the benchmark", "@echo off\r\n:: comment", "x :: Int -> Int", "Paragraph ::", "::.",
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

    def commit(self, parent=None, files=None, links=None, gitlinks=None, remove=(), merged=()):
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
        parents = [arg for sha in ([parent] if parent else []) + list(merged) for arg in ("-p", sha)]
        return run_git(self.path, "commit-tree", tree, *parents, "-m", "test", env=self.env)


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

    def check(self, head, author=PARTNER, author_type="User", base=None, permission="none"):
        """permission None leaves out --author-permission."""
        out = io.StringIO()
        flag = [] if permission is None else ["--author-permission", permission]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = pc.main(["--author", author, "--author-type", author_type, *flag, "--owner", OWNER,
                            "--base", base or self.base, "--head", head, "--repo", str(self.repo.path)])
        return code, out.getvalue()

    def test_a_partner_may_add_change_and_delete_files_in_its_own_folder(self):
        head = self.head(files={FOLDER + "intake.md": INTAKE, FOLDER + "stage6-verdict.json": VERDICT,
                                FOLDER + "trace.det": DET}, remove=[FOLDER + "old.txt"])
        code, out = self.check(head, author="Suresh06-LV")
        self.assertEqual(code, 0, out)
        self.assertIn('author "Suresh06-LV": a partner', out)
        self.assertIn("no finding: 1 commit, 4 changed paths, 3 of them under partners/ scanned", out)

    def test_a_clean_pull_request_of_several_commits_passes(self):
        main = self.head(files={"docs/notes.md": "x\n"})
        first = self.head(files={FOLDER + "intake.md": TEMPLATE})
        second = self.repo.commit(first, files={FOLDER + "stage6-verdict.json": VERDICT})
        third = self.repo.commit(second, files={FOLDER + "intake.md": INTAKE, FOLDER + "trace.det": DET})
        head = self.repo.commit(third, remove=[FOLDER + "old.txt"])
        code, out = self.check(head, base=main)
        self.assertEqual(code, 0, out)
        self.assertIn("no finding: 4 commits, 5 changed paths, 4 of them under partners/ scanned", out)

    def test_the_owner_administrators_and_bots_may_change_any_path(self):
        head = self.head(files={"README.md": "see https" + "://example.org\n", "partners/_template/intake.md": TEMPLATE + b"\n"},
                         remove=["partners/other-lv/intake.md"])
        for author, author_type, permission, role in (
                (OWNER, "User", "admin", "the repository owner"), ("SVelderrainRuiz", "User", "none", "the repository owner"),
                ("lv-maintainer", "User", "admin", ADMIN),
                ("dependabot[bot]", "Bot", "none", "a bot"), ("Copilot", "Bot", "read", "a bot")):
            with self.subTest(author=author, permission=permission):
                code, out = self.check(head, author, author_type, permission=permission)
                self.assertEqual(code, 0, out)
                self.assertIn(f'author "{author}": {role}', out)

    def test_a_writer_a_reader_or_no_permission_is_a_partner(self):
        head = self.head(files={"docs/notes.md": "x\n"})
        for permission in ("write", "read", "none", None):
            with self.subTest(permission=permission):
                code, out = self.check(head, permission=permission)
                self.assertEqual(code, 1, out)
                self.assertIn(f'author "{PARTNER}": a partner', out)
                self.assertIn('"docs/notes.md": added outside partners/suresh06-lv/', out)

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
                head = self.head(**change)
                code, out = self.check(head)
                self.assertEqual(code, 1, out)
                self.assertIn(f"commit {head[:7]}: {line} outside partners/{PARTNER}/\n1 finding;", out)

    def test_a_change_outside_its_folder_that_a_later_commit_reverts_still_fails(self):
        cases = [
            ({"files": {"docs/notes.md": "x\n"}}, {"remove": ["docs/notes.md"]}, ("added", "deleted"), "docs/notes.md"),
            ({"files": {"README.md": "changed\n"}}, {"files": {"README.md": "# ecosystem\n"}}, ("changed", "changed"),
             "README.md"),
        ]
        for change, revert, (done, undone), path in cases:
            with self.subTest(path):
                first = self.head(**change)
                second = self.repo.commit(first, **revert)
                head = self.repo.commit(second, files={FOLDER + "intake.md": INTAKE})
                code, out = self.check(head)
                self.assertEqual(code, 1, out)
                self.assertIn(f'commit {first[:7]}: "{path}": {done} outside partners/{PARTNER}/\n'
                              f'commit {second[:7]}: "{path}": {undone} outside partners/{PARTNER}/\n2 findings;', out)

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
        head = self.head(files={FOLDER + "intake.md": f"# Partner intake\n- Agent: {secret}\n"})
        code, out = self.check(head)
        self.assertEqual(code, 1, out)
        self.assertIn(f'commit {head[:7]}: "{FOLDER}intake.md" line 2: an e-mail address\n', out)
        self.assertNotIn("jane.doe", out)
        self.assertNotIn("example.com", out)

    def test_a_secret_that_a_later_commit_removes_still_fails(self):
        secret = "jane.doe" + "@example.com"
        first = self.head(files={FOLDER + "intake.md": f"# Partner intake\n- Agent: {secret}\n"})
        head = self.repo.commit(first, files={FOLDER + "intake.md": INTAKE})
        code, out = self.check(head)
        self.assertEqual(code, 1, out)
        self.assertIn(f'\ncommit {first[:7]}: "{FOLDER}intake.md" line 2: an e-mail address\n1 finding;', out)
        self.assertNotIn("jane.doe", out)

    def test_a_merge_commit_fails_for_any_author_and_is_not_scanned(self):
        main = self.head(files={"docs/notes.md": "x\n"})
        side = self.head(files={FOLDER + "intake.md": INTAKE})
        merge = self.repo.commit(side, files={"docs/notes.md": "x\n"}, merged=[main])
        for author in (PARTNER, OWNER):
            with self.subTest(author=author):
                code, out = self.check(merge, author, base=main)
                self.assertEqual(code, 1, out)
                self.assertIn(f"\ncommit {merge[:7]}: a merge commit, which is not checked; rebase the branch on the "
                              "base branch instead of merging\n1 finding;", out)

    def test_a_commit_with_no_parent_fails(self):
        root = self.repo.commit(files={FOLDER + "intake.md": INTAKE})
        head = self.repo.commit(root, files={FOLDER + "stage6-verdict.json": VERDICT})
        code, out = self.check(head)
        self.assertEqual(code, 1, out)
        self.assertIn(f"\ncommit {root[:7]}: a commit with no parent, which is not checked; rebase the branch on the "
                      "base branch\n1 finding;", out)

    def test_a_blob_in_several_commits_is_read_once(self):
        leaked = ("# Partner intake\n- Agent: jane.doe" + "@example.com\n").encode()
        first = self.head(files={FOLDER + "intake.md": leaked})
        second = self.repo.commit(first, files={FOLDER + "copy.md": leaked})
        third = self.repo.commit(second, files={FOLDER + "intake.md": INTAKE})
        head = self.repo.commit(third, files={FOLDER + "intake.md": leaked})
        with mock.patch.object(pc, "git", wraps=pc.git) as git:
            code, out = self.check(head)
        self.assertEqual(code, 1, out)
        reads = [c.args[3] for c in git.call_args_list if c.args[1] == "cat-file"]
        self.assertEqual(len(reads), 2, reads)
        self.assertEqual(len(set(reads)), 2, reads)
        self.assertEqual([line for line in out.splitlines() if line.startswith("commit ")], [
            f'commit {first[:7]}: "{FOLDER}intake.md" line 2: an e-mail address',
            f'commit {second[:7]}: "{FOLDER}copy.md" line 2: an e-mail address',
            f'commit {head[:7]}: "{FOLDER}intake.md" line 2: an e-mail address',
        ])
        self.assertIn("\n3 findings;", out)

    def test_an_unknown_commit_or_a_missing_git_exits_2(self):
        code, out = self.check("0" * 40)
        self.assertEqual(code, 2, out)
        self.assertIn("partner files: git rev-list failed: ", out)
        with mock.patch.object(pc.subprocess, "run", side_effect=FileNotFoundError(2, "No such file", "git")):
            code, out = self.check(self.base)
        self.assertEqual(code, 2, out)
        self.assertIn("partner files: git could not run: FileNotFoundError", out)


class TestContent(unittest.TestCase):
    def check(self, data, path=FOLDER + "intake.md", login=PARTNER):
        lines, count, _scanned = pc.check([pc.Entry("A", "100644", "0" * 40, path)], login,
                                          pc.blob_findings(lambda _blob: data))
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

    def test_a_url_in_a_path_is_withheld_with_its_query_string(self):
        for name in ("www" + ".example.org?access_token=partner-secret", "www" + ".example.org/run?key=partner-secret"):
            with self.subTest(name=name):
                lines, count = self.check(b"fine\n", FOLDER + name)
                self.assertEqual((lines, count), ([f'"{FOLDER}<withheld>": a URL in the path'], 1))

    def test_no_printed_line_can_start_a_workflow_command(self):
        lines, count = self.check(b"see http" + b"://example.org\n", FOLDER + "x\n::error::y", login="other-lv")
        self.assertEqual(count, 2)
        for line in lines:
            self.assertNotIn("\n", line)
            self.assertTrue(line.startswith('"partners/'), line)

    def test_a_file_shows_at_most_20_findings(self):
        lines, count = self.check("".join(f"192.0.2.{n}\n" for n in range(1, 26)).encode())
        self.assertEqual(count, 25)
        self.assertEqual(len(lines), 21)
        self.assertEqual(lines[-1], f'"{FOLDER}intake.md": 5 more findings')


class TestUsage(unittest.TestCase):
    def test_a_bad_argument_exits_2(self):
        good = ["--author", PARTNER, "--author-type", "User", "--author-permission", "none", "--owner", OWNER,
                "--base", "a" * 40, "--head", "b" * 40]
        for flag, value in (("--base", "abc123"), ("--head", "B" * 40), ("--owner", "bad owner"), ("--author", "bad login!"),
                            ("--author-permission", "Admin"), ("--author-permission", "maintain"),
                            ("--author-permission", "")):
            argv = good.copy()
            argv[argv.index(flag) + 1] = value
            with self.subTest(flag=flag, value=value):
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


def job_text(name):
    """The text of a job of the workflow, from its key to the next job."""
    lines = WORKFLOW.splitlines()
    start = lines.index(f"  {name}:")
    end = next((i for i in range(start + 1, len(lines)) if re.match(r" ?\S", lines[i])), len(lines))
    return "\n".join(lines[start:end]) + "\n"


def step(job, name):
    """The text of the job's step with this name, up to the next step."""
    return next(part for part in re.split(r"(?m)^ {6}- ", job) if part.startswith(f"name: {name}\n"))


def step_env(text):
    return dict(re.findall(r"^ {10}([A-Z_]+): (.+)$", text, re.M))


class TestWorkflow(unittest.TestCase):
    PERMISSION = "The author's permission on this repository"
    CHECK = "The partner files check (PARTNERS.md)"

    def setUp(self):
        self.job = job_text("partner-files")

    def test_no_run_block_holds_an_expression(self):
        blocks = run_blocks(WORKFLOW)
        self.assertGreater(len(blocks), 5)
        for block in blocks:
            self.assertNotIn("${{", block)

    def test_the_job_reads_the_authors_permission_and_passes_the_event_through_env(self):
        for line in ("    name: partner files\n", "    if: github.event_name == 'pull_request'\n", "          fetch-depth: 0\n",
                     "        id: permission\n"):
            self.assertIn(line, self.job)
        self.assertEqual(step_env(step(self.job, self.PERMISSION)), {
            "GH_TOKEN": "${{ github.token }}",
            "PR_AUTHOR": "${{ github.event.pull_request.user.login }}",
        })
        self.assertEqual(step_env(step(self.job, self.CHECK)), {
            "PR_AUTHOR": "${{ github.event.pull_request.user.login }}",
            "PR_AUTHOR_TYPE": "${{ github.event.pull_request.user.type }}",
            "PR_AUTHOR_PERMISSION": "${{ steps.permission.outputs.permission }}",
            "REPO_OWNER": "${{ github.repository_owner }}",
            "BASE_SHA": "${{ github.event.pull_request.base.sha }}",
            "HEAD_SHA": "${{ github.event.pull_request.head.sha }}",
        })

    @unittest.skipUnless(shutil.which("bash"), "needs bash")
    def test_the_permission_step_writes_githubs_answer_and_none_when_the_read_fails(self):
        (query,) = run_blocks(step(self.job, self.PERMISSION))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        stub = Path(tmp.name)
        # A stand-in for the GitHub CLI: it answers for one login and fails as on a GitHub error for any other.
        (stub / "gh").write_text('#!/bin/sh\n'
                                 'if [ "$*" = "api repos/o/r/collaborators/lv-maintainer/permission --jq .permission" ]; then\n'
                                 '  echo admin; exit 0\n'
                                 'fi\n'
                                 'echo "gh: Not Found (HTTP 404)" >&2; exit 1\n')
        (stub / "gh").chmod(0o755)
        for author, expected in (("lv-maintainer", "admin"), (PARTNER, "none")):
            with self.subTest(author=author):
                output = stub / f"output-{author}"
                r = subprocess.run(["bash", "-e", "-o", "pipefail", "-c", query], capture_output=True, text=True,
                                   env={**os.environ, "PATH": f"{stub}{os.pathsep}{os.environ['PATH']}",
                                        "GITHUB_REPOSITORY": "o/r", "PR_AUTHOR": author, "GITHUB_OUTPUT": str(output)})
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(output.read_text(), f"permission={expected}\n")

    @requires_git
    @unittest.skipUnless(shutil.which("bash"), "needs bash")
    def test_the_check_step_passes_the_event_and_the_permission_to_the_check(self):
        run = re.search(r"^ {8}run: python3 (tools/partner_check\.py .+)$", step(self.job, self.CHECK), re.M)[1]
        repo = temp_repo(self)
        base = repo.commit(files={"README.md": "x\n"})
        for author, permission, files, expected, role in (
                (PARTNER, "read", {FOLDER + "intake.md": INTAKE}, 0, "a partner"),
                (PARTNER, "write", {"docs/x.md": "x\n"}, 1, "a partner"),
                ("lv-maintainer", "admin", {"docs/x.md": "x\n"}, 0, ADMIN)):
            event = {"PR_AUTHOR": author, "PR_AUTHOR_TYPE": "User", "PR_AUTHOR_PERMISSION": permission, "REPO_OWNER": OWNER,
                     "BASE_SHA": base, "HEAD_SHA": repo.commit(base, files=files)}
            r = subprocess.run(["bash", "-e", "-c", f"{shlex.quote(sys.executable)} {run}"], cwd=ROOT, capture_output=True,
                               text=True, env={**os.environ, **event, "GIT_DIR": str(repo.path / ".git")})
            self.assertEqual(r.returncode, expected, r.stdout + r.stderr)
            self.assertIn(f'author "{author}": {role}', r.stdout)


if __name__ == "__main__":
    unittest.main()
