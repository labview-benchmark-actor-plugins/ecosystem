# Ecosystem: system requirements specification

## Document Control

- System of interest: the ecosystem as a whole: its members, its hosts and CI, the versioned releases of this repository, the stakeholder site (`ecosystem-site`), the local AI personas and the zero-overage goal (ecosystem-control#480, decision D6).
- Version: draft 1, written against `main` at `ec15fad` (2026-12-01).
- Owner: the operator.
- Status: Draft. No row is verified: every row's status is `specified`, as in the [RTM](./rtm.md).
- Standard: `rsr/ecosystem-wiki-standard@8`, `system` scope: directory `system-requirements`, ID prefix `SYS-REQ`, sections Requirement, Rationale, Fit Criterion, Verification, Source, Priority, TestID, TestArtifact, CodeRef, Status. RSR `v0.15.0` holds it, the tag that `.repo-standards-review.json` pins.
- Location: this file sits beside the [SRS](./srs.md) because the wiki generator (`wiki_generate.py`) reads every page from one `docs` folder and has no source path per scope.
- Publication: until the RSR consumer kit generates the `system` scope (repo-standards-review#1), the wiki publishes this file as a document page, not as one page per requirement.

## System Purpose

- Keep the ecosystem's members, their wikis and the stakeholder site consistent with one standard and with each other.
- Run one CPython version, 3.14.4, on every host and in CI, and ship it with each release.
- Version the Windows toolchain of this repository through immutable GitHub releases.
- Keep the stakeholder site current with this repository's wiki and releases.
- Provide local AI personas, starting with one vision persona that reads the north-star TDMS, so that paid model calls fall, challenge by challenge, until a billing period has no overage.

## System Scope

- In scope:
  - the membership record and the public presentation of members, both public and private;
  - the CPython version of the ecosystem's hosts and CI;
  - this repository: the installer (`installer/`), the claim-verification loop (`verify/`), the Windows build toolchain (`tools/build-windows.ps1`, `installer/pins.json`), its wiki and its releases, including the CPython and npTDMS packages they carry;
  - the stakeholder site's sync from this repository;
  - the local personas, the Open WebUI Knowledge bases they read, and the paid-call record per operator challenge.
- Out of scope:
  - each member's own software requirements, which its own SRS and wiki hold (this repository's are the [SRS](./srs.md));
  - the north-star TDMS format itself, which wei05 specifies;
  - customer projects, and every other use of the operator's laptop: the laptop is in scope only as an ecosystem host (SYS-REQ-005, SYS-REQ-006), as a machine that runs the installer and the first persona (SYS-REQ-026 to SYS-REQ-032), and for the data boundary (SYS-REQ-050);
  - the choice of billing plan and persona prompts.

## Members

The site's member list (`src/data/members.json` in ecosystem-site, last changed on 2026-11-25) names eight members. Per the standard, the RSR requirement-registry constellation is the membership authority, not this table.

| Member | Visibility | Role, as the site states it |
|---|---|---|
| repo-standards-review (RSR) | private | The standard every member is assessed against |
| projectbuddy | public | VM, runner and SBOM engine; hosts the wiki generator and checker |
| labview-benchmark-actor (LBA) | public | VS Code extension for LabVIEW launch capture and benchmarking |
| vi-history-suite | public | VS Code extension for VI history |
| mprr | private | The manual procedure record/replay transport, aligned to LBA's shared contract |
| lbabus | public | The coordination bus CLI, split from LBA |
| repo-standards-review-consumer-kit | public | RSR's published consumer template (no requirements of its own) |
| ecosystem | public | Ecosystem Runner installer |

## Stakeholders

- The operator: sets the challenges and the decisions (ecosystem-control#480).
- The laptop commander: the operator's agent; it opens and merges the sync PRs (D3).
- Contributors and partners: build and run the installer ([SRS](./srs.md)).
- Readers of the stakeholder site: see only public sources.

## Conventions

- Priority: M = must, S = should.
- Verification: T = test, I = inspection, D = demonstration, A = analysis, followed by how.
- Source: a decision recorded on ecosystem-control#480: D1 to D6 (comment 7309635743), D9 to D16 (comment 7310838167), the commander's answers C1 to C5 (comment 7312215164), or D17 (comment 7312357500); the operator's follow-up of 2026-12-01 13:02 to that issue ("follow-up"); the operator's standing grant G22 (ecosystem-ops#49); or a named document. wei05 is a private repository: its documents are cited by name only.
- Ecosystem host: the operator's laptop or the workstation, the operator's machines of D12. A partner's PC is not an ecosystem host (C3).
- Test set: the fixed set of north-star test frames of the bake-off (SYS-REQ-029). The fit criteria of SYS-REQ-035 to SYS-REQ-039 take each frame, hit and frame pair of it to be labelled with the expected answer.
- Trace cells: CodeRef names only `INST-REQ` rows of the [SRS](./srs.md), TestID only `INST-TC` cases of the [test plan](./test-plan.md), and TestArtifact only test files of this repository. An empty cell means that no software requirement, test case or test file exists for the row yet.

## 1. System boundary and members

| ID | Requirement | Rationale | Fit Criterion | Verification | Source | Priority | TestID | TestArtifact | CodeRef | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| SYS-REQ-001 | The ecosystem shall count as members exactly the sources recorded in the RSR requirement-registry constellation. | The standard makes that record the membership authority, so neither a page nor the site can add or drop a member. | The member list of this SyRS and of the stakeholder site differs from the constellation's source list in 0 entries. | A: compare the constellation's source list with `src/data/members.json` in ecosystem-site. | `rsr/ecosystem-wiki-standard@8`, Members; ecosystem-control#480 D6 | M | | | | specified |
| SYS-REQ-002 | The stakeholder site shall show a private member only as counts, export times and rule names. | Private members (RSR, mprr) are confidential; the site is public. | `npm run build` in ecosystem-site fails when a private member's entry holds any other field, and passes on the published site. | T: `scripts/check-site.mjs` in ecosystem-site. | ecosystem-site README | M | | | | specified |
| SYS-REQ-003 | Each member's wiki shall conform to `rsr/ecosystem-wiki-standard@8`. | One standard keeps the members' wikis comparable and checkable. | For each public member's wiki head, the reference checker `projectbuddy-wiki` (VITechnologies/projectbuddy `tools/wiki` at `946469e`) accepts the state in `seed`, and `project --commit` reports 0 findings with exit 0. | T: run the reference checker per member. | `rsr/ecosystem-wiki-standard@8`, introduction; ecosystem-control#480 D6 | M | | | | specified |
| SYS-REQ-004 | The ecosystem repository shall be public. | The installer source, its releases and its wiki are the public sources that the site and the personas read. | The repository's visibility is `public`. | I: `gh api repos/svelderrainruiz/ecosystem --jq .visibility`. | [SRS](./srs.md) INST-REQ-063; ecosystem-control#480 D6 | M | INST-TC-050 | | INST-REQ-063 | specified |

## 2. Hosts and CI

| ID | Requirement | Rationale | Fit Criterion | Verification | Source | Priority | TestID | TestArtifact | CodeRef | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| SYS-REQ-005 | Each ecosystem host and each CI job of the ecosystem shall run the ecosystem's Python code on CPython 3.14.4, the version pinned in `.python-version`. | One interpreter version makes a result on any host comparable with CI. | On each ecosystem host and in each CI job, every interpreter that runs the ecosystem's Python code prints `Python ` followed by the content of `.python-version` (`3.14.4`) for `--version`; a host or job where it prints anything else fails a check. | T: the CI step "The interpreter is the pinned patch version" (`.github/workflows/ci.yml` line 28); I: `--version` on each host. | ecosystem-control#480 D9 (comment 7310838167); `.python-version`; `.github/workflows/ci.yml` | M | | | | specified |
| SYS-REQ-006 | An ecosystem host shall have no Python interpreter other than CPython 3.14.4 on its `PATH` or registered under PEP 514. | A second interpreter can run the ecosystem's code unnoticed; D11 removed CPython 3.11, 3.12 and 3.15 from the laptop (ecosystem-control#481). A runtime private to an application or a container is not counted, and neither is the Linux OS-owned `/usr/bin/python3`, which apt needs. | On Windows, `py -0p` (the PEP 514 registrations) lists only CPython 3.14.4, and every `python.exe` and `python3.exe` that `where.exe` finds on `PATH` prints `Python 3.14.4` for `--version`. On Linux, every `python`, `python3` and `python3.N` on `PATH` prints `Python 3.14.4`, except the OS-owned `/usr/bin/python3` and the `/usr/bin/python3.N` it links to. A host that shows any other interpreter fails the check. | T: a host check for each operating system (none exists yet). | ecosystem-control#480 D11 (comment 7310838167), C3 (comment 7312215164) | M | | | | specified |

## 3. Wiki

| ID | Requirement | Rationale | Fit Criterion | Verification | Source | Priority | TestID | TestArtifact | CodeRef | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| SYS-REQ-007 | The ecosystem wiki shall be regenerated from `main` by the RSR consumer kit's `wiki_generate.py` on every push to `main`. | On 2026-12-01 the wiki was 8 commits behind `main`, so it was stale against its own specification. | After each push to `main` has been processed, `wiki_generate.py --check` on a clone of the wiki reports no drift against that `main` commit (exit 0). | D: push to `main`, then run the check. | ecosystem-control#480, plan item 2 | M | | | | specified |
| SYS-REQ-008 | The ecosystem wiki shall conform to `rsr/ecosystem-wiki-standard@8`. | The ecosystem repository is a member (SYS-REQ-003), and its wiki is a knowledge source of the first persona (SYS-REQ-041). | For the wiki head, the reference checker accepts the state in `seed`, and `project --commit` reports 0 findings with exit 0. | T: reference checker on the wiki head. | `rsr/ecosystem-wiki-standard@8`; `.repo-standards-review.json` | M | | | | specified |
| SYS-REQ-009 | The ecosystem wiki shall hold one page in `system-requirements/` for each `SYS-REQ` row of this SyRS. | The SyRS lives as the standard's `system` scope, so each system requirement is a governed page. | The page count in `system-requirements/` equals the `SYS-REQ` row count (50), and each page has the ten sections of the standard's `system` scope in order. | I: list the pages and their sections. | ecosystem-control#480 D6; `rsr/ecosystem-wiki-standard@8`, Wiki Profile | M | | | | specified |

## 4. Versioned releases of the Windows toolchain

| ID | Requirement | Rationale | Fit Criterion | Verification | Source | Priority | TestID | TestArtifact | CodeRef | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| SYS-REQ-010 | Each versioned release shall carry the installer kit: `installer.exe`, `VM-TEST.md` and `vm-state.ps1`. | A tester needs the whole kit from one release, and a partner, who still builds from source, counts as calibrated only when their own build reproduces the published installer's fingerprint. | The release's asset list holds all three files. | I: `gh api repos/svelderrainruiz/ecosystem/releases/tags/<tag>`. | ecosystem-control#480 D1, D17 (comment 7312357500) | M | INST-TC-005 | | INST-REQ-068 | specified |
| SYS-REQ-011 | Each versioned release shall carry the `verify/` package. | D1 makes the claim-verification loop part of the toolchain. | The release holds one asset whose files are byte-identical to the tracked files under `verify/` at the tag's commit. | T: unpack the asset and compare it with `git ls-tree` of the tag. | ecosystem-control#480 D1 | M | | | | specified |
| SYS-REQ-012 | Each versioned release shall carry the NSIS 3.10 ZIP whose sha256 equals the one recorded in `installer/pins.json`. | The Windows build uses only the pinned ZIP, so the release keeps it available. | The asset's sha256 equals `nsis.sha256` in `installer/pins.json` at the tag's commit. | T: `Get-FileHash` of the asset against the pin. | ecosystem-control#480 D1; `installer/pins.json` | M | INST-TC-007 | tests/test_installer_build.py | INST-REQ-007, INST-REQ-008 | specified |
| SYS-REQ-013 | Each versioned release shall carry `tools/build-windows.ps1`. | The Windows build script is part of the toolchain. | The asset is byte-identical to `tools/build-windows.ps1` at the tag's commit. | I: compare the sha256 of the asset and of the file. | ecosystem-control#480 D1 | M | | | | specified |
| SYS-REQ-014 | Each versioned release shall carry the Windows embeddable ZIP of CPython 3.14.4, with its sha256 pinned in `installer/pins.json`. | The installer installs this interpreter for the ecosystem tools (SYS-REQ-049), so each release brings the one pinned version (SYS-REQ-005). | The asset's sha256 equals the CPython pin in `installer/pins.json` at the tag's commit, and the `python.exe` it holds prints `Python 3.14.4` for `--version`. | T: `Get-FileHash` of the asset against the pin, then `--version`. | ecosystem-control#480 D10, D9 (comment 7310838167) | M | | | | specified |
| SYS-REQ-015 | Each versioned release shall carry npTDMS and every package that npTDMS needs at run time, each pinned by version and sha256, for an install without network access. | The first persona reads the north star with npTDMS (SYS-REQ-031), which needs numpy. These are the repository's first runtime dependencies outside the standard library: `pyproject.toml` says standard library only. | Each package file in the release has the sha256 of its pin at the tag's commit; with the network disabled, the files install into the release's CPython 3.14.4 and `import nptdms` succeeds. | T: an offline install into the release's interpreter. | ecosystem-control#480 D15 (comment 7310838167) | M | | | | specified |
| SYS-REQ-016 | Each versioned release shall carry one `SHA256SUMS` file that lists the sha256 of every other asset of the release. | One file lets a user check every asset at once. | `SHA256SUMS` has exactly one line per other asset, and each listed hash equals the asset's sha256. | T: the check line of the README, with every line ending in `True`. | ecosystem-control#480 D1 | M | | | | specified |
| SYS-REQ-017 | The pull request that prepares a versioned release shall check the redistribution terms of every component that the release redistributes: NSIS (zlib/libpng), the CPython 3.14.4 embeddable ZIP (PSF-2.0), npTDMS (LGPL-3.0-only) and numpy (BSD-3-Clause, plus the notices of its bundled libraries). | A release that redistributes third-party software must meet each component's licence terms. The list is stricter than D1, which names only NSIS, and follows from D10 and D15. | The release PR's checks include a licence check that names each redistributed component with its licence and passes; a component without an entry, or whose required notices are missing from the release, fails it. | I: the release PR's checks. | ecosystem-control#480 C2 (comment 7312215164), D1, D10, D15 | M | | | | specified |
| SYS-REQ-018 | Each versioned release tag shall have the form `vX.Y.Z` of Semantic Versioning 2.0.0, the first being `v0.1.0`. | One version scheme orders the releases. | Each version tag is `v` followed by three dot-separated non-negative integers without leading zeros, and the earliest is `v0.1.0`. | I: `gh api repos/svelderrainruiz/ecosystem/tags`. | ecosystem-control#480 D2 | M | | | | specified |
| SYS-REQ-019 | A versioned release shall keep major version 0 while the runner payload is a stand-in. | A stand-in payload is not a production release. | Each `vX.Y.Z` tag whose `installer/pins.json` has `runner_payload.sha256` null has X = 0. | I: read `installer/pins.json` at each tag. | ecosystem-control#480 D2 | M | | | | specified |
| SYS-REQ-020 | Each `installer-test-*` release shall be marked as a prerelease. | Test kits continue beside the versioned releases and must not look like them. | 100 % of `installer-test-*` releases have `prerelease=true` (5 of 5 on 2026-12-01). | I: `gh api repos/svelderrainruiz/ecosystem/releases`. | ecosystem-control#480 D2 | M | | | | specified |
| SYS-REQ-021 | Each release shall be immutable once published. | A published release must never change under its users. | The repository's immutable-releases setting is enabled, and 100 % of releases have `immutable=true`. | I: `gh api repos/svelderrainruiz/ecosystem/immutable-releases` and the release list. | ecosystem-control#480 D2 | M | | | | specified |

## 5. Stakeholder site

| ID | Requirement | Rationale | Fit Criterion | Verification | Source | Priority | TestID | TestArtifact | CodeRef | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| SYS-REQ-022 | The stakeholder site shall be built only from public sources. | The site is public, and the laptop holds confidential data. | The sync clones anonymously with credential helpers disabled, and a build in an environment without credentials produces the published site. | D: build in a clean environment without credentials. | ecosystem-site README | M | | | | specified |
| SYS-REQ-023 | The stakeholder site shall receive the ecosystem wiki pages and release data through a sync pull request opened by a daily schedule. | The site lagged the wiki by days because the sync was manual. | A scheduled workflow in ecosystem-site runs once a day; on each day when the wiki or the releases changed, it opens one sync PR that changes only wiki-page content and release data. | I: the workflow's schedule and the PR list. | ecosystem-control#480 D3 | M | | | | specified |
| SYS-REQ-024 | Each sync pull request's body shall name the manual `npm run status` step for `status.json`. | `status.json` needs the registry, which CI cannot reach. | 100 % of sync PR bodies name `npm run status` and `status.json`. | I: the sync PR bodies. | ecosystem-control#480 D3 | M | | | | specified |
| SYS-REQ-025 | The laptop commander shall merge a sync pull request only after its checks pass. | A red sync PR would publish a broken site. | 0 sync PRs are merged with a failing or pending check. | I: the merged sync PRs and their check runs. | ecosystem-control#480 D3 | M | | | | specified |

## 6. Local personas

| ID | Requirement | Rationale | Fit Criterion | Verification | Source | Priority | TestID | TestArtifact | CodeRef | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| SYS-REQ-026 | Planning of the ecosystem's first persona shall start only once the Ecosystem Runner installer is delivered, that is, installed and passing on both the operator's laptop and the workstation. | The first persona builds on the delivered installer. | The first persona's planning record is dated after the later of the two records of a passing install, one per machine. | I: the planning record against the two install records. | ecosystem-control#480 D12 (comment 7310838167); follow-up | M | | | | specified |
| SYS-REQ-027 | The first persona shall run on both the operator's laptop and the workstation. | Each machine has its own north star, and the laptop's frames stay on the laptop (SYS-REQ-032). | On each of the two machines, a question to the persona is answered by a model process on that machine. | D: ask the persona on each machine while listing its model process. | ecosystem-control#480 D13 (comment 7310838167) | M | | | | specified |
| SYS-REQ-028 | The first persona shall use a vision-capable model that runs locally. | The persona works on images, and a local model makes no paid call (SYS-REQ-045). | The persona's model accepts an image as input, and a call to the persona sends no request beyond the machine it runs on. | D: send the persona one image while capturing the machine's network traffic. | follow-up | M | | | | specified |
| SYS-REQ-029 | The first persona's model shall be the best scorer that fits the laptop's 8 GB GPU in a scored bake-off between `qwen2.5vl:3b` and `gemma4:e4b` on a fixed set of north-star test frames. | A scored comparison on the persona's own material picks the model, not a guess. The laptop's frames stay on the laptop (SYS-REQ-032), so the laptop's GPU bounds the choice. | The bake-off record scores both models on the same test set and states each model's peak memory on the laptop's GPU; the persona's model is the highest scorer whose peak is at most 8 GB. | I: the bake-off record and the persona's settings. | ecosystem-control#480 D14 (comment 7310838167), C4 (comment 7312215164) | M | | | | specified |
| SYS-REQ-030 | The first persona shall read the wei05 north star of the machine it runs on: its `northstar.tdms`, the `index.json` sidecar beside it, and, on the laptop, the split TDMS files that hold its frames. | The north star is the operator's reference record of a machine's capture. It has four groups (the machine's metric group, `ImageIndex`, `Splits` and `Hits`). The laptop's frames are stored as IMAQ RGB U32 in split TDMS files of at most 4 GB each; the workstation's north star has metrics only and no images. | For a north star built from wei05's test fixtures, the persona lists every indexed frame, every split and every hit with 0 differences from `index.json` and names the channels of the metric group; for the workstation's north star, it reads the metric group and reports 0 frames. | T: compare the persona's answers with `index.json`. | ecosystem-control#480 D13 (comment 7310838167); wei05 `docs/formats/tdms-layout.md`; wei05 SRS WEI05-REQ-027, WEI05-REQ-035, WEI05-REQ-036, WEI05-REQ-037; follow-up | M | | | | specified |
| SYS-REQ-031 | The first persona shall read north-star TDMS files with CPython 3.14.4 and the npTDMS library. | npTDMS reads TDMS in Python, on the one pinned interpreter (SYS-REQ-005). | The persona's TDMS reader runs on an interpreter that prints `Python 3.14.4` and imports `nptdms` at the version pinned for the release (SYS-REQ-015). | I: the reader's interpreter and `nptdms.__version__`. | ecosystem-control#480 D15, D9 (comment 7310838167) | M | | | | specified |
| SYS-REQ-032 | Nothing that the first persona reads from the laptop's north star shall leave the laptop, except redacted metadata. | The frames are the laptop's screenshots and may show customer data (SYS-REQ-050). | While the persona on the laptop reads frames, a capture of the laptop's outbound traffic holds 0 bytes of frame data, PNG, on-screen text or frame description; any other outbound payload is redacted metadata. | D: a persona session on the laptop with its outbound traffic captured. | ecosystem-control#480 D13 (comment 7310838167); [SRS](./srs.md) INST-REQ-060 | M | | | | specified |
| SYS-REQ-033 | The first persona shall extract the frame recorded for a given capture time from `ImageIndex` and `Splits` and decode it from IMAQ RGB U32. | Every other vision capability starts from a decoded frame. | For 100 % of the capture times in `ImageIndex` of the test north star, the decoded frame's pixel SHA-256 equals the one the north star records for it. | T: decode each indexed frame and compare the hashes. | ecosystem-control#480 D16 frame-extract (comment 7310838167); wei05 `docs/formats/tdms-layout.md` | M | | | | specified |
| SYS-REQ-034 | The first persona shall use a frame only after its PNG SHA-256 and its pixel SHA-256 match the values that the north star records for it. | A damaged or substituted frame would give a wrong answer that looks right. | A frame whose stored bytes differ from the recording in one byte is refused in 100 % of cases, and an unchanged frame is used. | T: alter one byte of a test frame, then ask about it. | ecosystem-control#480 D16 hash-verify (comment 7310838167) | M | | | | specified |
| SYS-REQ-035 | For each entry of `Hits`, the first persona shall describe what was on screen. | A hit marks a moment the operator wants explained. | Each hit of the test set gets a description, and at least 90 % of the descriptions name the application and the window state of the hit's label. | T: score the descriptions against the labels. | ecosystem-control#480 D16 hit-correlate (comment 7310838167) | M | | | | specified |
| SYS-REQ-036 | The first persona shall recognize application and window states on a frame, such as LabVIEW launch phases and dialogs. | The states show where a capture's run stood. | For at least 90 % of the test frames, the persona names the labelled application and window state. | T: score the answers against the labels. | ecosystem-control#480 D16 ui-state (comment 7310838167) | M | | | | specified |
| SYS-REQ-037 | The first persona shall read the text shown on a frame (OCR). | On-screen text, such as an error message, carries the detail that a state name does not. | Over the labelled text of the test frames, the persona's text has a character error rate of at most 5 %. | T: compare the read text with the labels. | ecosystem-control#480 D16 ocr (comment 7310838167) | M | | | | specified |
| SYS-REQ-038 | The first persona shall compare two frames and describe the change between them. | The change between two moments shows what a step did. | For at least 90 % of the labelled frame pairs of the test set, the description names the labelled change, and for 100 % of identical pairs, it reports no change. | T: score the descriptions against the labels. | ecosystem-control#480 D16 frame-diff (comment 7310838167) | M | | | | specified |
| SYS-REQ-039 | The first persona shall read charts rendered from the north star's metric group. | The metrics put a frame into the context of the machine's load. | For at least 90 % of the points asked, the value read differs from the metric group's value by at most 5 % of the chart's axis range. | T: render charts from the test north star and compare the values read. | ecosystem-control#480 D16 chart-read (comment 7310838167) | M | | | | specified |
| SYS-REQ-040 | A persona other than the first shall be prioritized only if it augments the first persona's capabilities. | The first persona's work sets the order of persona work; the wikis are its knowledge sources, not grounds for unrelated personas. | Each prioritized persona's record names the capability of SYS-REQ-033 to SYS-REQ-039 that it augments; 0 prioritized personas lack one. | I: the persona records. | operator grant G22 (ecosystem-ops#49); follow-up | M | | | | specified |
| SYS-REQ-041 | The first persona shall take its knowledge from an Open WebUI Knowledge base built only from the ecosystem GitHub wiki and ecosystem-site's published pages. | The wiki and the site are the ecosystem's curated public text. | The persona has the Knowledge base attached, and each file of the Knowledge base traces to a page of the ecosystem wiki or of the published site, with 0 other files. | I: the Knowledge base's file list and the persona's settings. | ecosystem-control#480 D4, D5; follow-up | M | | | | specified |
| SYS-REQ-042 | The `owui-doc-sync` job shall refresh the Knowledge base of SYS-REQ-041 every hour. | Hourly sync keeps the persona no more than an hour behind its sources. | The Knowledge base matches the wiki head and the published site as they were at most 60 minutes plus one sync run earlier. | D: change a wiki page, then query the Knowledge base after the next run. | ecosystem-control#480 D5 | M | | | | specified |
| SYS-REQ-043 | A caller of the Open WebUI chat-completions API that needs retrieval shall pass `files: [{"type": "collection", "id": "<knowledge base id>"}]`. | Without that field the API does no retrieval, measured on 2026-12-01. | A request with the field returns sources from the Knowledge base; the same request without it returns none. | T: two API calls, with and without the field. | ecosystem-control#480, measured state | M | | | | specified |

## 7. Zero-overage goal

| ID | Requirement | Rationale | Fit Criterion | Verification | Source | Priority | TestID | TestArtifact | CodeRef | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| SYS-REQ-044 | The ecosystem shall record, for each operator challenge, the number of paid model calls and the number of calls answered by local personas. | Progress toward zero overage must be measured per challenge. | 100 % of closed challenges have both counts recorded. | I: the challenge records. | ecosystem-control#480, directive; D6 | M | | | | specified |
| SYS-REQ-045 | The ecosystem shall reach a billing period with no overage charge. | This is the operator's stated goal, reached progressively. | One billing period's statement shows no overage charge. | I: the billing statement. | ecosystem-control#480, directive; D6 | S | | | | specified |

## 8. Claim-verification loop

| ID | Requirement | Rationale | Fit Criterion | Verification | Source | Priority | TestID | TestArtifact | CodeRef | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| SYS-REQ-046 | The claim-verification loop (`verify/`) shall accept a claim only when its quote is found on the cited page and the local verifier model answers `supports`. | A writer model's claim counts only when a deterministic quote check and a separate verifier agree. | A claim with a dead URL, a quote not found, an empty quote, or a verifier answer of `contradicts`, `insufficient` or an unparseable reply is rejected in 100 % of cases. | T: `python -m unittest tests.test_loop tests.test_loop_writer_verifier tests.test_quote_check`. | `verify/loop.py`, `verify/quote_check.py` | M | | tests/test_loop.py, tests/test_loop_writer_verifier.py, tests/test_quote_check.py | | specified |
| SYS-REQ-047 | The claim-verification loop shall give the writer model exactly one feedback round for the claims that failed. | One retry bounds the cost; a claim that still fails is rejected, and one marked `UNVERIFIED` is dropped. | Per run, the writer model is called at most twice, and a second time only when a claim failed. | T: `tests/test_loop.py` (`test_writer_is_never_called_a_third_time`). | `verify/loop.py` | M | | tests/test_loop.py | | specified |

## 9. Installer and data boundary

| ID | Requirement | Rationale | Fit Criterion | Verification | Source | Priority | TestID | TestArtifact | CodeRef | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| SYS-REQ-048 | The ecosystem shall provide the Ecosystem Runner installer, which a contributor builds from source and which sets up a runner in "Local only (no forge)", GitHub or GitLab mode. | The installer is this repository's product; the [SRS](./srs.md) holds its software requirements. | Each of the three modes has a software requirement and a test case, and the unit tests pass. | T: `python3 -m unittest discover -s tests -t . -v`. | [SRS](./srs.md), section 4 | M | INST-TC-029, INST-TC-030, INST-TC-031 | tests/test_installer_runners.py | INST-REQ-034, INST-REQ-035, INST-REQ-036 | specified |
| SYS-REQ-049 | The Ecosystem Runner installer shall install the release's CPython 3.14.4 for the ecosystem tools. | The tools then run on the one pinned version (SYS-REQ-005) without a separate Python install. | After an install on a clean Windows VM, the ecosystem tools run on an interpreter that prints `Python 3.14.4` for `--version` and whose files match the embeddable ZIP of SYS-REQ-014. | T: an install on a clean VM, then `--version` and a file comparison. | ecosystem-control#480 D10 (comment 7310838167) | M | | | | specified |
| SYS-REQ-050 | Customer data shall never leave the operator's laptop. | The laptop holds confidential customer data; the releases, wiki, site and Knowledge bases are public or built from public sources. | Every input of the releases, the wikis, the site and the Knowledge bases is a public repository, wiki or site page (0 other inputs), and the installer lets only redacted metadata leave a PC. | A: list each artefact's inputs; T: the installer's network test. | ecosystem-control#480 D4, D6; [SRS](./srs.md) INST-REQ-060 | M | INST-TC-049 | tests/test_installer_logs.py | INST-REQ-060 | specified |

## Open Issues

1. The wiki generator cannot write this scope yet. `wiki_generate.py` at RSR `v0.15.0` generates only the `software` and `test` scopes, and its configuration has one SRS path; repo-standards-review#1 tracks the gap. Until it ships, `.wiki-generator.json` leaves the `system` scope out, the wiki publishes this file as a document page, and SYS-REQ-009 is not met (C1).
2. `tools/build-windows.ps1` still clones and builds `svelderrainruiz/ecosystem-control` (branch `develop`), a private repository, so a released copy (SYS-REQ-013) cannot build for a reader of this repository.
3. On 2026-12-01 the release `installer-test-4d71a8a09e98` has `immutable=false`, while the other four `installer-test-*` releases have `immutable=true`; SYS-REQ-021 does not hold yet.
4. D10, D15 and C2 are not in the software specification yet. `installer/pins.json` has no CPython or npTDMS pins, `installer/licences.py` checks none of the terms of SYS-REQ-017, the [SRS](./srs.md) has no `INST-REQ` row for installing CPython, and slice-plan answer O-2 (Python is not assumed on the target PC) predates D10. SYS-REQ-014, SYS-REQ-015, SYS-REQ-017 and SYS-REQ-049 have no CodeRef until the SRS gains those rows.
5. Where the laptop persona's Knowledge base lives is decided in ecosystem-control#482.
6. `verify/owui_client.py` sends only `model` and `messages`, so the claim-verification loop uses no Knowledge base. SYS-REQ-043 applies to it only if it is meant to retrieve.
7. The place of the challenge records of SYS-REQ-044 is not decided.
8. Some fit criteria are the commander's proposal, not a stated threshold: those of SYS-REQ-007, SYS-REQ-042 and SYS-REQ-044, which rest on the commander's reading of ecosystem-control#480, and the 90 % and 5 % thresholds and the labelled test set of SYS-REQ-035 to SYS-REQ-039.

## Change log

| Date | Change |
|------|--------|
| 2026-12-01 | First draft from ecosystem-control#480: decisions D1 to D6, the operator's follow-up of 13:02, decisions D9 to D16, grant G22, the commander's answers C1 to C5 and decision D17: 50 system requirements. |
