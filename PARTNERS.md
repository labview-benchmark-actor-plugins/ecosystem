# Partners

A partner runs the LabVIEW Benchmark Actor on their own PC and reports the result to this repository, in one folder,
`partners/<login>/`, where `<login>` is the partner's GitHub login. The SyRS rows are SYS-REQ-061 to SYS-REQ-065
([`docs/installer-spec/syrs.md`](docs/installer-spec/syrs.md)); the decisions are recorded on
labview-benchmark-actor discussion #151.

## How a partner joins

1. A kickoff issue on this repository starts the work. Its first comment reports the partner's LabVIEW version and
   bitness, DETT version, Windows build and GPU.
2. The partner installs the LabVIEW Benchmark Actor into VS Code with the concentrator installer's partner choice
   ([`concentrator/README.md`](concentrator/README.md)).
3. The partner opens a pull request from a fork that adds only `partners/<login>/`, with:
   - `intake.md`, copied from [`partners/_template/intake.md`](partners/_template/intake.md) and filled in: the Copilot
     agent and model used, each step's estimated and actual time, and the hardware summary (CPU, GPU and driver, RAM,
     Windows build, monitors with resolution and refresh rate, and the LabVIEW and DETT versions);
   - `stage6-verdict.json`, the verdict that `experiments/dett-timing/crosscheck.mjs` of the LabVIEW Benchmark Actor
     prints; it holds aggregates only;
   - the DETT trace `.det` from the capture run folder, only if the partner agrees.

   The pull request never carries frames, `capture.json`, `resources.jsonl`, paths, host names or user names.

## The `partner files` check

CI's `partner files` check (`tools/partner_check.py`) runs on every pull request. It checks each commit of the pull
request against its parent, not only the pull request's total change, because a merge keeps every commit in the
history of `main`:

- A partner is a pull request author who is not the repository owner, not an administrator of the repository and not
  a bot; a collaborator with write access is a partner. The check reads the author's permission on the repository
  (`admin`, `write`, `read` or `none`) from GitHub, not from the pull request event, whose author association hides a
  private membership of an organization that owns a fork of this repository; a failed read counts as `none`. Each
  commit of a partner's pull request may only add, change or delete regular files under `partners/<login>/`, the login
  compared case-insensitively: it touches no other path, renames nothing into or out of the folder, and adds no
  symlink.
- No file that a commit of a pull request adds or changes under `partners/`, and no such file's path, may hold a URL,
  an access token, a private key, an e-mail address or an IPv4 or IPv6 address. Binary files such as a `.det` are
  read as Latin-1.
- A pull request, whoever its author, holds no merge commit and no commit without a parent. A partner brings the
  branch up to date by rebasing it on `main`, never by merging `main` into it.
- A finding starts with the commit's short SHA and names the file, the line and the kind, never the matched text, and
  fails the check.

A later commit that removes a finding does not clear it, because the value stays in the earlier commit. The partner
rewrites the branch without it, for example with `git rebase -i`, and force-pushes the clean history. A token, key or
password that reached any pushed commit counts as public even after the force-push, so its owner also revokes it and
replaces it.

[`.github/CODEOWNERS`](.github/CODEOWNERS) makes the operator the code owner of every file. The check runs the pull
request's own workflow and script, so the operator's code-owner review is what stops a pull request that changes
them.

## Before the first partner (INST-REQ-059)

INST-REQ-059 of the [SRS](docs/installer-spec/srs.md) needs three prerequisites in place before the first partner. This
list is the inspection record of its test case, INST-TC-048 ([test plan](docs/installer-spec/test-plan.md)).

| Prerequisite | Owner | Status |
|---|---|---|
| Two matching builds: `concentrator-v0.2.0`, built twice on two different machines, gives the same SHA-256. | the commander | pending |
| Marketplace account security: the account that owns publisher `svelderrainruiz` signs in with two-factor authentication, and no personal access token able to publish to it is active, so publishing goes only through Trusted Publishing. | the operator | confirmed by the operator on 2026-12-03 (labview-benchmark-actor discussion #151, item K5) |
| Key replacement. The SRS defines it only for the Runner installer, whose reference model `installer/trust.py` accepts a new key only when the old key signed it. The partner choice uses no signing key: the installer is checked against `SHA256SUMS`, and the VSIX against its pinned size and SHA-256. | none | not applicable to this kickoff; it stays open for the Runner installer |

## The operator's own run (INST-REQ-097)

The operator is partner 0. After the LabVIEW Benchmark Actor 2.0.0 is published, the operator runs the partner choice
on the laptop and replies under item K6 of labview-benchmark-actor discussion #151 with the result: VS Code shows
LabVIEW Benchmark Actor 2.0.0, and the concentrator's configuration, server and Startup entry are unchanged. For the
partner choice, this check replaces the footprint check of INST-TC-051, which was written for the Runner installer: one
folder, one service, one uninstall entry.

Status: pending.

## Partners

| Login | Kickoff issue | Folder | Status |
|---|---|---|---|
