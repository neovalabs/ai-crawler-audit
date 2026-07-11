#!/usr/bin/env python3
"""
ai-crawler-audit — Audit a website's robots.txt for AI / LLM crawler policy.

Answers the question every site owner is asking in 2026:
"Which AI bots am I actually allowing or blocking — and did I miss any?"

It fetches robots.txt, evaluates every known AI/LLM crawler against the real
matching rules (longest-match, wildcards, $ anchors, per-agent groups), and
flags the silent gaps — e.g. you blocked GPTBot but left ClaudeBot wide open.

Zero dependencies. Standard library only.

Usage:
    python3 ai_crawler_audit.py example.com
    python3 ai_crawler_audit.py https://example.com --path /blog/
    python3 ai_crawler_audit.py example.com --json
    python3 ai_crawler_audit.py --file ./robots.txt        # audit a local file

MIT License. https://github.com/spc-serprank/ai-crawler-audit
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from urllib.parse import urlparse, urljoin
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

__version__ = "1.0.0"

# ---------------------------------------------------------------------------
# Registry of known AI / LLM crawlers (curated, current as of 2026).
# Grouped by purpose so the report tells you *what* access you're granting.
# ---------------------------------------------------------------------------
AI_CRAWLERS = [
    # token,                operator,       purpose
    ("GPTBot",              "OpenAI",       "training"),
    ("OAI-SearchBot",       "OpenAI",       "ai-search"),
    ("ChatGPT-User",        "OpenAI",       "assistant-fetch"),
    ("ClaudeBot",           "Anthropic",    "training"),
    ("anthropic-ai",        "Anthropic",    "training"),
    ("Claude-Web",          "Anthropic",    "assistant-fetch"),
    ("Claude-User",         "Anthropic",    "assistant-fetch"),
    ("Claude-SearchBot",    "Anthropic",    "ai-search"),
    ("Google-Extended",     "Google",       "training"),
    ("PerplexityBot",       "Perplexity",   "ai-search"),
    ("Perplexity-User",     "Perplexity",   "assistant-fetch"),
    ("CCBot",               "Common Crawl", "training"),
    ("Bytespider",          "ByteDance",    "training"),
    ("Amazonbot",           "Amazon",       "assistant-fetch"),
    ("Applebot-Extended",   "Apple",        "training"),
    ("Meta-ExternalAgent",  "Meta",         "training"),
    ("Meta-ExternalFetcher","Meta",         "assistant-fetch"),
    ("cohere-ai",           "Cohere",       "training"),
    ("Diffbot",             "Diffbot",      "training"),
    ("YouBot",              "You.com",      "ai-search"),
    ("DuckAssistBot",       "DuckDuckGo",   "assistant-fetch"),
    ("ImagesiftBot",        "ImageSift",    "training"),
    ("Timpibot",            "Timpi",        "training"),
    ("AI2Bot",              "Allen AI",     "training"),
    ("Kangaroo Bot",        "Kangaroo",     "training"),
    ("PanguBot",            "Huawei",       "training"),
    ("Webzio-Extended",     "Webz.io",      "training"),
]

PURPOSE_LABEL = {
    "training": "Model training",
    "ai-search": "AI search / citations",
    "assistant-fetch": "Assistant live-fetch",
}

# ---------------------------------------------------------------------------
# robots.txt parser (focused, spec-aligned subset)
# ---------------------------------------------------------------------------
@dataclass
class Group:
    agents: list[str] = field(default_factory=list)
    rules: list[tuple[str, str]] = field(default_factory=list)  # (Allow|Disallow, path)


def parse_robots(text: str) -> list[Group]:
    """Parse robots.txt into user-agent groups."""
    groups: list[Group] = []
    current: Group | None = None
    expecting_agent = False  # consecutive User-agent lines share one group

    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        field_name, _, value = line.partition(":")
        field_name = field_name.strip().lower()
        value = value.strip()

        if field_name == "user-agent":
            if current is None or not expecting_agent:
                current = Group()
                groups.append(current)
            current.agents.append(value)
            expecting_agent = True
        elif field_name in ("allow", "disallow"):
            if current is None:
                current = Group(agents=["*"])
                groups.append(current)
            current.rules.append((field_name, value))
            expecting_agent = False
        else:
            expecting_agent = False
    return groups


def _pattern_match(path: str, pattern: str) -> bool:
    """Match a URL path against a robots pattern supporting * and $."""
    if pattern == "":
        return False
    anchored_end = pattern.endswith("$")
    if anchored_end:
        pattern = pattern[:-1]
    parts = pattern.split("*")

    pos = 0
    # First segment must match at the start.
    first = parts[0]
    if not path.startswith(first):
        return False
    pos = len(first)
    for seg in parts[1:]:
        if seg == "":
            continue
        idx = path.find(seg, pos)
        if idx == -1:
            return False
        pos = idx + len(seg)
    if anchored_end:
        # Nothing (or only trailing wildcard) may follow.
        if parts[-1] == "":
            return True
        return pos == len(path)
    return True


def _select_group(groups: list[Group], token: str) -> Group | None:
    """Pick the group whose user-agent best matches the bot token.
    Exact (case-insensitive) product-token match wins; else the '*' group."""
    token_l = token.lower()
    exact = None
    star = None
    for g in groups:
        for a in g.agents:
            al = a.lower()
            if al == token_l:
                exact = g
            elif al == "*":
                star = g
    return exact or star


def evaluate(groups: list[Group], token: str, path: str) -> tuple[str, str]:
    """Return (verdict, reason) for a bot token at a given path.
    verdict in {'allowed', 'blocked'}."""
    group = _select_group(groups, token)
    if group is None:
        return "allowed", "no robots rules (default allow)"

    matched_via_star = "*" in [a.lower() for a in group.agents] and \
        token.lower() not in [a.lower() for a in group.agents]

    # Longest-match rule: most specific (longest) matching pattern wins;
    # Allow breaks ties over Disallow.
    best: tuple[int, str, str] | None = None  # (length, type, pattern)
    for rtype, pattern in group.rules:
        if _pattern_match(path, pattern):
            length = len(pattern.rstrip("$"))
            if best is None or length > best[0] or (
                length == best[0] and rtype == "allow" and best[1] == "disallow"
            ):
                best = (length, rtype, pattern)

    scope = "via wildcard *" if matched_via_star else "explicit rule"
    if best is None:
        return "allowed", f"no matching rule ({scope}, default allow)"
    if best[1] == "disallow":
        if best[2] == "/":
            return "blocked", f"Disallow: / ({scope})"
        return "blocked", f"Disallow: {best[2]} ({scope})"
    return "allowed", f"Allow: {best[2]} ({scope})"


# ---------------------------------------------------------------------------
# Fetching
# ---------------------------------------------------------------------------
def fetch_robots(domain: str, timeout: int = 15) -> tuple[str, str]:
    """Return (robots_url, text). Raises RuntimeError on failure."""
    if not domain.startswith(("http://", "https://")):
        domain = "https://" + domain
    base = urlparse(domain)
    robots_url = urljoin(f"{base.scheme}://{base.netloc}", "/robots.txt")
    req = Request(robots_url, headers={
        "User-Agent": f"ai-crawler-audit/{__version__} (+https://github.com/spc-serprank/ai-crawler-audit)"
    })
    try:
        with urlopen(req, timeout=timeout) as resp:
            charset = resp.headers.get_content_charset() or "utf-8"
            return robots_url, resp.read().decode(charset, errors="replace")
    except HTTPError as e:
        if e.code == 404:
            return robots_url, ""  # no robots.txt == everything allowed
        raise RuntimeError(f"HTTP {e.code} fetching {robots_url}")
    except URLError as e:
        raise RuntimeError(f"could not fetch {robots_url}: {e.reason}")


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------
class C:
    """ANSI colors (auto-disabled when not a TTY)."""
    on = sys.stdout.isatty()
    RED = "\033[31m" if on else ""
    GRN = "\033[32m" if on else ""
    YEL = "\033[33m" if on else ""
    DIM = "\033[2m" if on else ""
    BLD = "\033[1m" if on else ""
    RST = "\033[0m" if on else ""


def build_report(groups: list[Group], path: str) -> dict:
    rows = []
    for token, operator, purpose in AI_CRAWLERS:
        verdict, reason = evaluate(groups, token, path)
        explicit = _select_group(groups, token) is not None and \
            token.lower() in [a.lower() for g in groups for a in g.agents]
        rows.append({
            "bot": token, "operator": operator, "purpose": purpose,
            "verdict": verdict, "reason": reason, "explicit": explicit,
        })
    total = len(rows)
    blocked = sum(1 for r in rows if r["verdict"] == "blocked")
    explicit = sum(1 for r in rows if r["explicit"])
    return {
        "path": path,
        "summary": {
            "total_known_ai_crawlers": total,
            "blocked": blocked,
            "allowed": total - blocked,
            "explicitly_named": explicit,
            "coverage_pct": round(100 * explicit / total, 1),
        },
        "crawlers": rows,
    }


def print_report(report: dict, target: str) -> None:
    s = report["summary"]
    print(f"\n{C.BLD}AI-Crawler Policy Audit{C.RST}  {C.DIM}{target}  (path: {report['path']}){C.RST}")
    print("=" * 66)

    order = ["training", "ai-search", "assistant-fetch"]
    rows = sorted(report["crawlers"], key=lambda r: (order.index(r["purpose"]), r["bot"]))
    last_purpose = None
    for r in rows:
        if r["purpose"] != last_purpose:
            print(f"\n{C.BLD}{PURPOSE_LABEL[r['purpose']]}{C.RST}")
            last_purpose = r["purpose"]
        if r["verdict"] == "blocked":
            badge = f"{C.RED}● BLOCKED{C.RST}"
        else:
            badge = f"{C.GRN}○ allowed{C.RST}"
        named = "" if r["explicit"] else f" {C.YEL}(not named){C.RST}"
        print(f"  {badge}  {r['bot']:<22}{C.DIM}{r['operator']:<14}{C.RST}{named}")

    print("\n" + "-" * 66)
    print(f"  {s['blocked']}/{s['total_known_ai_crawlers']} AI crawlers blocked · "
          f"{s['explicitly_named']} explicitly named · "
          f"{s['coverage_pct']}% coverage")
    # Actionable insight: the silent gap.
    unnamed = [r["bot"] for r in report["crawlers"] if not r["explicit"]]
    if 0 < s["blocked"] < s["total_known_ai_crawlers"] and unnamed:
        print(f"\n  {C.YEL}⚠ Gap:{C.RST} you address some AI bots but not all. "
              f"Not named in robots.txt:")
        print(f"    {C.DIM}{', '.join(unnamed[:12])}"
              f"{'…' if len(unnamed) > 12 else ''}{C.RST}")
    print()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="ai-crawler-audit",
        description="Audit a site's robots.txt for AI / LLM crawler policy.",
    )
    p.add_argument("target", nargs="?", help="domain or URL (e.g. example.com)")
    p.add_argument("--path", default="/", help="URL path to test (default: /)")
    p.add_argument("--file", help="audit a local robots.txt file instead of fetching")
    p.add_argument("--json", action="store_true", help="output machine-readable JSON")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = p.parse_args(argv)

    if not args.target and not args.file:
        p.error("provide a domain/URL or --file")

    try:
        if args.file:
            with open(args.file, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
            source = args.file
        else:
            source, text = fetch_robots(args.target)
    except (RuntimeError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    groups = parse_robots(text)
    report = build_report(groups, args.path)
    report["source"] = source

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print_report(report, args.target or args.file)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
