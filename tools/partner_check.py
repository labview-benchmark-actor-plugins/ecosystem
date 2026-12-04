#!/usr/bin/env python3
"""The `partner files` check of a pull request (PARTNERS.md; SyRS SYS-REQ-064 and SYS-REQ-065).

  python3 tools/partner_check.py --author LOGIN --author-type TYPE [--author-permission PERMISSION] --owner OWNER
                                 --base SHA --head SHA [--repo DIR]

The check compares each commit of the pull request, `git rev-list --parents --reverse BASE..HEAD`, with its parent
rather than only looking at the pull request's total change: a merge keeps every commit in the history, so a value that
one commit adds and a later commit removes is still a finding. A merge commit or a commit with no parent is a finding
and is not scanned; its author rebases the branch on the base branch instead.

A partner is an author who is not the repository owner, not an administrator of the repository (the author's permission
admin, which the workflow reads from GitHub: a fork may belong to an organization) and not a bot; a collaborator with
write access is a partner. Each commit of a partner's pull request may only add, change or delete regular files under
partners/<login>/, the login compared case-insensitively. Every file that a commit of a pull request of any author adds
or changes under partners/ must hold no URL, token, private key, e-mail address or IPv4 or IPv6 address. Files are read
as Latin-1, so binary files such as a DETT trace are scanned too, and also as UTF-16 when they start with a UTF-16
byte-order mark; each blob is read and scanned once, however many commits hold it. A finding starts with the commit's
short SHA and names the file, the line and the kind, never the matched text.

Exit 0 when there is no finding, 1 on a finding, 2 on a usage or git error.
"""
import argparse
import functools
import ipaddress
import json
import re
import subprocess
import sys
from collections import namedtuple

SHA = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
LOGIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}")
# GitHub's permission of a user on a repository; the repository's administrators are not partners.
PERMISSIONS = ("admin", "write", "read", "none")
RAW = re.compile(rb":[0-7]{6} (?P<mode>[0-7]{6}) [0-9a-f]+ (?P<blob>[0-9a-f]+) (?P<status>[A-Z])[0-9]*")
REGULAR, SYMLINK, SUBMODULE = ("100644", "100755"), "120000", "160000"
STATUS = {"A": "added", "D": "deleted", "T": "type changed"}
OCTET = r"(?:25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])"
URL, IPV4, IPV6 = "a URL", "an IPv4 address", "an IPv6 address"
# Each pattern starts at a fixed prefix or at the start of a run, so a crafted file cannot make a scan quadratic.
DETECTORS = (
    (URL, re.compile(r"(?<=[A-Za-z0-9+.-])://|www\.[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", re.I)),
    ("a GitHub token", re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}")),
    ("a GitLab token", re.compile(r"glpat-[A-Za-z0-9_-]{20,}")),
    ("an AWS access key", re.compile(r"(?:AKIA|ASIA)[A-Z0-9]{16}")),
    ("a Slack token", re.compile(r"xox[a-z]-[A-Za-z0-9-]{10,}")),
    ("a private key", re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----")),
    ("an e-mail address", re.compile(
        r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*"
        r"\.(?:[A-Za-z]{2,}|[Xx][Nn]--[A-Za-z0-9-]+)(?![A-Za-z0-9-])")),
    (IPV4, re.compile(rf"(?<![0-9A-Za-z_.]){OCTET}(?:\.{OCTET}){{3}}(?![0-9A-Za-z_]|\.[0-9])")),
)
IPV6_WORD = re.compile(r"(?<![0-9A-Za-z_.:])[0-9A-Fa-f.:]{2,45}(?![0-9A-Za-z_.:])")
# A dotted quad right after the word "version", as in .NET's "Version=4.0.0.0" inside a DETT trace, is a version.
VERSION_BEFORE = re.compile(r"version\s*[=:]?\s*$", re.I)
SHOWN_PER_FILE = 20
MERGE = "a merge commit, which is not checked; rebase the branch on the base branch instead of merging"
ROOT = "a commit with no parent, which is not checked; rebase the branch on the base branch"

Entry = namedtuple("Entry", "status mode blob path")
Commit = namedtuple("Commit", "sha parents")


class GitError(Exception):
    pass


def git(repo, *args):
    try:
        r = subprocess.run(["git", "-C", repo, *args], capture_output=True)
    except OSError as e:
        raise GitError(f"git could not run: {type(e).__name__}") from None
    if r.returncode:
        detail = r.stderr.decode("utf-8", "replace").strip().splitlines()
        raise GitError(f"git {args[0]} failed: {detail[-1] if detail else f'exit {r.returncode}'}")
    return r.stdout


def commits(repo, base, head):
    """The pull request's commits, base..head, each after its parents, with their parents."""
    found = []
    out = git(repo, "rev-list", "--parents", "--reverse", f"{base}..{head}", "--")
    for line in out.decode("ascii", "replace").splitlines():
        shas = line.split(" ")
        if not all(SHA.fullmatch(sha) for sha in shas):
            raise GitError("git rev-list gave output in an unknown format")
        found.append(Commit(shas[0], tuple(shas[1:])))
    return found


def changes(repo, parent, commit):
    """A commit's changes from its parent, one entry per path (a rename is a delete and an add)."""
    fields = git(repo, "diff-tree", "--raw", "-z", "--no-renames", "--no-abbrev", "-r", parent, commit, "--")
    fields = fields.split(b"\0")
    if fields[-1:] == [b""]:
        fields.pop()
    if len(fields) % 2:
        raise GitError("git diff-tree gave output in an unknown format")
    entries = []
    for meta, path in zip(fields[0::2], fields[1::2]):
        m = RAW.fullmatch(meta)
        if m is None:
            raise GitError("git diff-tree gave output in an unknown format")
        entries.append(Entry(m["status"].decode(), m["mode"].decode(), m["blob"].decode(),
                             path.decode("utf-8", "surrogateescape")))
    return entries


def is_ipv6(word):
    try:
        ipaddress.IPv6Address(word)
    except ValueError:
        return False
    return True


def unspecified(text, start, end):
    """Whether the :: at text[start:end] is the unspecified address, in brackets as in [::]:8765 or with a zone as in ::%12.
    A bare :: is a batch-file comment or a type annotation, and ::: a Markdown fence."""
    return text[start - 1:start] == "[" and text[end:end + 1] == "]" or text[end:end + 1] == "%"


def scan(text):
    """The sorted (start, end, kind) of every finding in text."""
    found = []
    for kind, pattern in DETECTORS:
        for m in pattern.finditer(text):
            if kind != IPV4 or not VERSION_BEFORE.search(text, max(0, m.start() - 16), m.start()):
                found.append((m.start(), m.end(), kind))
    for m in IPV6_WORD.finditer(text):
        word = m.group().strip(".")
        if word.count(":") >= 2 and (is_ipv6(word) or is_ipv6(word.removesuffix(":"))) and (
                word.strip(":") or word == "::" and unspecified(text, m.start(), m.end())):
            found.append((m.start(), m.end(), IPV6))
    return sorted(found)


def texts(data):
    """The bytes as Latin-1, and also as UTF-16 when they start with a UTF-16 byte-order mark."""
    decoded = [data.decode("latin-1")]
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        decoded.append(data.decode("utf-16", "replace"))
    return decoded


def shown(path):
    """The path as a JSON string, so that no character can start a workflow command, with any finding withheld. The URL
    pattern matches only a URL's start, so a URL is withheld to the end of the path, with its query string."""
    parts, at = [], 0
    for start, end, kind in scan(path):
        if start >= at:
            parts += [path[at:start], "<withheld>"]
        at = max(at, len(path) if kind == URL else end)
    return json.dumps("".join(parts) + path[at:])


def content_findings(text):
    """The unique (line, kind) of the findings in text, in order."""
    found, line, at = {}, 1, 0
    for start, _end, kind in scan(text):
        line += text.count("\n", at, start)
        at = start
        found[(line, kind)] = None
    return list(found)


def blob_findings(read):
    """findings(blob): the unique (line, kind) of the blob's content findings, in order; read(blob) gives its bytes.
    Each blob is read and scanned once, however many commits hold it."""
    @functools.cache
    def findings(blob):
        return tuple(dict.fromkeys(item for text in texts(read(blob)) for item in content_findings(text)))
    return findings


def in_folder(path, login):
    parts = path.split("/")
    return len(parts) > 2 and parts[0] == "partners" and parts[1].isascii() and parts[1].lower() == login.lower()


def check(entries, login, findings):
    """(lines to print, number of findings, files scanned) of one commit's entries; login is None unless the author is
    a partner, and findings is a blob_findings()."""
    lines, count, scanned = [], 0, 0
    for e in entries:
        name = shown(e.path)
        if login is not None:
            if not in_folder(e.path, login):
                lines.append(f"{name}: {STATUS.get(e.status, 'changed')} outside partners/{login}/")
                count += 1
            elif e.status != "D" and e.mode not in REGULAR:
                lines.append(f"{name}: {'a symlink' if e.mode == SYMLINK else 'not a regular file'}")
                count += 1
        if e.path.split("/", 1)[0].lower() != "partners" or e.status == "D" or e.mode == SUBMODULE:
            continue
        scanned += 1
        for kind in dict.fromkeys(kind for _start, _end, kind in scan(e.path)):
            lines.append(f"{name}: {kind} in the path")
            count += 1
        found = findings(e.blob)
        lines += [f"{name} line {line}: {kind}" for line, kind in found[:SHOWN_PER_FILE]]
        if len(found) > SHOWN_PER_FILE:
            lines.append(f"{name}: {len(found) - SHOWN_PER_FILE} more findings")
        count += len(found)
    return lines, count, scanned


def check_commits(repo, base, head, login):
    """(lines to print, number of findings, commits, changed paths, files scanned) of the commits base..head, each
    compared with its parent; login is None unless the author is a partner."""
    findings = blob_findings(lambda blob: git(repo, "cat-file", "blob", blob))
    lines, count, paths, scanned = [], 0, 0, 0
    found = commits(repo, base, head)
    for c in found:
        tag = f"commit {c.sha[:7]}: "
        if len(c.parents) != 1:
            lines.append(tag + (MERGE if c.parents else ROOT))
            count += 1
            continue
        entries = changes(repo, c.parents[0], c.sha)
        c_lines, c_count, c_scanned = check(entries, login, findings)
        lines += [tag + line for line in c_lines]
        count, paths, scanned = count + c_count, paths + len(entries), scanned + c_scanned
    return lines, count, len(found), paths, scanned


def plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def main(argv=None):
    parser = argparse.ArgumentParser(description="The partner files check of a pull request (PARTNERS.md).")
    parser.add_argument("--author", required=True, help="the pull request author's login")
    parser.add_argument("--author-type", required=True, help="the author's account type: User, Bot or Organization")
    parser.add_argument("--author-permission", default="none", choices=PERMISSIONS,
                        help="the author's permission on the repository (default none); an admin is not a partner")
    parser.add_argument("--owner", required=True, help="the repository owner's login")
    parser.add_argument("--base", required=True, help="the base commit's full SHA")
    parser.add_argument("--head", required=True, help="the head commit's full SHA")
    parser.add_argument("--repo", default=".", help="the repository folder (default: the current folder)")
    args = parser.parse_args(argv)
    for flag, value in (("--base", args.base), ("--head", args.head)):
        if not SHA.fullmatch(value):
            parser.error(f"{flag} needs a full lowercase commit SHA")
    if not LOGIN.fullmatch(args.owner):
        parser.error("--owner is not a GitHub login")
    owner = args.author.lower() == args.owner.lower()
    admin = not owner and args.author_permission == "admin"
    bot = not (owner or admin) and args.author_type == "Bot"
    if not (owner or bot or LOGIN.fullmatch(args.author)):
        parser.error("--author is not a GitHub login")
    role = ("the repository owner" if owner else "an administrator of the repository" if admin
            else "a bot" if bot else "a partner")
    print(f"author {json.dumps(args.author)}: {role}")
    try:
        lines, count, n, paths, scanned = check_commits(args.repo, args.base, args.head,
                                                        None if owner or admin or bot else args.author)
    except GitError as e:
        print(f"partner files: {e}", file=sys.stderr)
        return 2
    for line in lines:
        print(line)
    if count:
        print(f"{count} finding{'s' if count > 1 else ''}; PARTNERS.md says what a partner's pull request may hold")
        return 1
    summary = f"{plural(n, 'commit')}, {plural(paths, 'changed path')}, {scanned} of them under partners/ scanned"
    print(f"no finding: {summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
