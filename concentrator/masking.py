"""Masks private repositories in the public view (ecosystem-control#501). The full view never uses this module.

A repository listed in `public_aliases` shows its alias `name` and `abstract`. Any other repository keeps its name only when GitHub
says it is public (`gh api repos/<r> --jq .visibility`, cached); private, internal or unknown (any error) shows as PRIVATE_n,
with no abstract. Every text of the public view is scrubbed too: links become [link]; a masked repository's `owner/name` and its
bare name, in any case and also inside a dotted or hyphenated identifier (`Name.Data`, `name-v1`), become its label, together with
any `#number` after them; PR, issue and comment numbers become [number] and long ids [id], since a text cannot say whose they are.
"""
import re
import threading
import time

from concentrator import collectors

VISIBILITY_TIMEOUT = 10
PUBLIC_TTL = 3600
ERROR_TTL = 300
PRIVATE_LABEL = "PRIVATE_{}"
LINK = re.compile(r"(?i)\b(?:https?|ssh|ftp)://[^\s<>\"')\]]+")
NUMBER = re.compile(r"(?i)\b(PRs?|pull requests?|issues?|comments?)(\s*#?\s*)\d+\b|\b(issues|pull|comments)/\d+\b|(?<!&)#\d+\b")
LONG_ID = re.compile(r"\b\d{7,}\b")
# `owner/repo` written before a `#number`, anywhere; in the handoff's free text also without one (two parts only, not a path).
NUMBERED_REF = re.compile(r"(?<![\w./-])([A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]*[A-Za-z0-9_-])(?=#\d)")
FREE_REF = re.compile(r"(?<![\w./-])([A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]*[A-Za-z0-9_-])(?!/|[A-Za-z0-9_-])")
# Fields the renderer reads (or that already hold a shown name) keep their value: only display text is scrubbed.
KEEP = {"repo", "state", "ci", "view", "prerelease"}
KEEP_RELEASE = ("none", "unknown", "yes")


class Visibility:
    """`gh api repos/<r> --jq .visibility`, cached per repository. Only the answer "public" makes a repository public."""

    def __init__(self, run=collectors.default_run, clock=time.monotonic, timeout=VISIBILITY_TIMEOUT):
        self._run, self._clock, self._timeout = run, clock, timeout
        self._cache = {}
        self._lock = threading.Lock()

    def _ask(self, repo):
        try:
            rc, out, _ = self._run(["gh", "api", f"repos/{repo}", "--jq", ".visibility"], self._timeout)
        except Exception:  # any failure means private
            rc, out = 1, ""
        answer = out.strip().lower() if rc == 0 else ""
        ttl = PUBLIC_TTL if answer in ("public", "private", "internal") else ERROR_TTL
        with self._lock:
            self._cache[repo.lower()] = (answer, self._clock() + ttl)

    def public(self, repos):
        """The subset of `repos` (lower case) that GitHub answered public; a lookup that is not back in time is private."""
        now = self._clock()
        with self._lock:
            todo = [r for r in dict.fromkeys(repos) if self._cache.get(r.lower(), ("", now))[1] <= now]
        threads = [threading.Thread(target=self._ask, args=(r,), daemon=True) for r in todo]
        for t in threads:
            t.start()
        deadline = time.monotonic() + self._timeout + 2
        for t in threads:
            t.join(max(0.0, deadline - time.monotonic()))
        now = self._clock()
        with self._lock:
            # An expired answer whose refresh is not back in time is not reused: the repository is private.
            return {r.lower() for r in repos if self._cache.get(r.lower(), ("", now))[0] == "public"
                    and self._cache[r.lower()][1] > now}


def aliases(cfg):
    """{"owner/repo" (lower case): (name, abstract)} from `public_aliases`; config.load has checked the shape."""
    out = {}
    for repo, entry in ((cfg or {}).get("public_aliases") or {}).items():
        if isinstance(entry, dict) and isinstance(entry.get("name"), str) and entry["name"].strip():
            out[str(repo).lower()] = (entry["name"].strip(), str(entry.get("abstract") or "").strip())
    return out


def _repo(value):
    return str(value).split("#")[0].strip()


def configured_repos(cfg):
    cfg = cfg or {}
    repos = [m for m in cfg.get("members") or [] if isinstance(m, str)]
    handoff = cfg.get("handoff") or {}
    if isinstance(handoff, dict) and isinstance(handoff.get("repo"), str):
        repos.append(handoff["repo"])
    repos += [s["repo"] for s in cfg.get("requirement_sources") or [] if isinstance(s, dict) and isinstance(s.get("repo"), str)]
    return repos


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def doc_repos(doc):
    sections = doc.get("sections") or {}
    repos = []
    for name in ("members", "requirements"):
        section = sections.get(name)
        if isinstance(section, dict):
            repos += [_repo(r["repo"]) for r in section.get("rows") or [] if isinstance(r, dict) and "repo" in r]
    handoff = sections.get("handoff")
    if isinstance(handoff, dict) and handoff.get("source"):
        repos.append(_repo(handoff["source"]))
    return repos


class Masker:
    """Labels and scrubs for one document."""

    def __init__(self, labels, handoff="", full_only=()):
        # labels: {"owner/repo" (lower case): (label, abstract)} for every masked repository; a repository in `full_only` is
        # masked by its `owner/repo` only, as its bare name was never configured (it may be an ordinary word).
        self.labels, self.handoff = labels, handoff
        self.names = {}
        for repo in labels:
            self.names.setdefault(repo, labels[repo][0])
        for repo in labels:
            name = repo.partition("/")[2]
            if name and repo not in full_only:
                self.names.setdefault(name, labels[repo][0])
        # One pass over the original text, longest name first, so a shown name is never matched again. Only a letter or
        # digit continues a name: `.`, `-` and `_` end it, so masking too much is the safe side.
        alternatives = "|".join(re.escape(n) for n in sorted(self.names, key=len, reverse=True))
        self.pattern = re.compile(r"(?i)(?<![A-Za-z0-9])(" + alternatives + r")(?:#\d+)?(?![A-Za-z0-9])") if self.names else None

    def masked(self, repo):
        return _repo(repo).lower() in self.labels

    def label(self, repo):
        """(shown name, abstract) of a repository; a public, unlisted one keeps its own name."""
        return self.labels.get(_repo(repo).lower(), (_repo(repo), ""))

    def text(self, value):
        value = LINK.sub("[link]", value)
        if self.pattern:
            value = self.pattern.sub(lambda m: self.names[m.group(1).lower()], value)
        value = NUMBER.sub(lambda m: f"{m.group(1)} [number]" if m.group(1) else f"{m.group(3)}/[number]" if m.group(3) else "[number]",
                           value)
        return LONG_ID.sub("[id]", value)

    def scrub(self, value):
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, dict):
            return {k: v if isinstance(v, str) and (k in KEEP or k == "release" and v in KEEP_RELEASE) else self.scrub(v)
                    for k, v in value.items()}
        if isinstance(value, list):
            return [self.scrub(v) for v in value]
        return value


class RepoMask:
    """Builds a document's Masker from the configuration and the visibility lookups. With no configuration and no lookups,
    every repository is private: the public view fails closed."""

    def __init__(self, cfg=None, visibility=None):
        self.aliases = aliases(cfg)
        self.configured = configured_repos(cfg)
        handoff = (cfg or {}).get("handoff") or {}
        self.handoff = handoff.get("repo") if isinstance(handoff, dict) and isinstance(handoff.get("repo"), str) else ""
        self.visibility = visibility

    def masker(self, doc):
        order = self.configured + doc_repos(doc)
        owners = {r.split("/")[0].lower() for r in order + list(self.aliases) if collectors.REPO.match(r)}
        if owners:
            mention = re.compile(r"(?i)(?<![\w.-])((?:" + "|".join(map(re.escape, sorted(owners))) + r")/[A-Za-z0-9_.-]*[A-Za-z0-9_-])")
            for text in _strings(doc.get("sections") or {}):
                order += mention.findall(LINK.sub(" ", text))
        seen = {}
        for repo in order:
            seen.setdefault(repo.lower(), repo)
        # A repository of any other owner, named in a text, is masked by its `owner/repo` unless GitHub says it is public.
        sections = doc.get("sections") or {}
        refs = [r for text in _strings(sections) for r in NUMBERED_REF.findall(LINK.sub(" ", text))]
        handoff = sections.get("handoff")
        if isinstance(handoff, dict):
            refs += [r for text in _strings(handoff.get("rows") or []) for r in FREE_REF.findall(LINK.sub(" ", text))]
        full_only = set()
        for repo in refs:
            if repo.lower() not in seen and collectors.REPO.match(repo):
                seen[repo.lower()] = repo
                full_only.add(repo.lower())
        lookup = [r for k, r in seen.items() if k not in self.aliases and collectors.REPO.match(r)]
        public = self.visibility.public(lookup) if self.visibility and lookup else set()
        labels, n = {}, 0
        for key in seen:
            if key in self.aliases:
                labels[key] = self.aliases[key]
            elif key not in public:
                n += 1
                labels[key] = (PRIVATE_LABEL.format(n), "")
        for key, alias in self.aliases.items():
            labels.setdefault(key, alias)
        return Masker(labels, self.handoff, full_only)
