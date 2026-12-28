<h1 align="center">ai-crawler-audit</h1>

<p align="center">
  <strong>Check which AI crawlers your robots.txt blocks, allows or doesn't name.</strong>
</p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="#usage">Usage</a> ·
  <a href="#what-it-checks">What it checks</a> ·
  <a href="#limits">Limits</a>
</p>

<p align="center">
  <img alt="Python 3.8+" src="https://img.shields.io/badge/python-3.8%2B-blue">
  <img alt="Zero dependencies" src="https://img.shields.io/badge/dependencies-0-brightgreen">
  <img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-black">
</p>

---

It reads a site's `robots.txt` (live or a local file), tests 27 AI crawlers against it for one path, and prints which are blocked, which are allowed and which aren't named. No API key or sign-up.

```
AI-Crawler Policy Audit  example.com  (path: /)
==================================================================

Model training
  ○ allowed  AI2Bot                Allen AI       (not named)
  ○ allowed  Applebot-Extended     Apple          (not named)
  ● BLOCKED  Bytespider            ByteDance     
  ● BLOCKED  CCBot                 Common Crawl  
  ○ allowed  ClaudeBot             Anthropic      (not named)
  ...
------------------------------------------------------------------
  3/27 AI crawlers blocked · 4 explicitly named · 14.8% coverage

  ⚠ Gap: you address some AI bots but not all. Not named in robots.txt:
    ChatGPT-User, ClaudeBot, anthropic-ai, Claude-Web, Claude-User, Claude-SearchBot, Google-Extended, PerplexityBot, Perplexity-User, Amazonbot, Applebot-Extended, Meta-ExternalAgent…
```

## Install

```bash
git clone https://github.com/neovalabs/ai-crawler-audit.git
cd ai-crawler-audit
python3 ai_crawler_audit.py example.com
```

Python 3.8+, standard library only. Nothing to `pip install`.

## Usage

```bash
# Audit a live site
python3 ai_crawler_audit.py example.com

# Test a specific path (rules can differ per directory)
python3 ai_crawler_audit.py example.com --path /blog/

# JSON output
python3 ai_crawler_audit.py example.com --json

# Audit a local robots.txt without hitting the network
python3 ai_crawler_audit.py --file ./robots.txt
```

`--path` defaults to `/`. `--version` prints the version. The exit code is 0 after a completed audit, whatever it finds, and 2 if the file can't be read or fetched. A 404 on `robots.txt` counts as everything allowed.

The JSON has a `summary` plus one entry per crawler with `bot`, `operator`, `purpose`, `verdict`, `reason` and `explicit`.

## What it checks

The 27 crawlers are grouped by what access means:

| Category | What access means | Example bots |
|---|---|---|
| **Model training** | Content can be used to train a model | GPTBot, ClaudeBot, Google-Extended, CCBot, Bytespider |
| **AI search / citations** | Pages can show up in AI search answers | OAI-SearchBot, PerplexityBot, Claude-SearchBot, YouBot |
| **Assistant live-fetch** | Fetched when a user asks an assistant | ChatGPT-User, Perplexity-User, Claude-User, Amazonbot |

Matching covers user-agent groups, longest match, `*` wildcards, `$` end anchors and Allow winning a tie with Disallow.

The coverage figure is the share of the 27 crawlers that your `robots.txt` names.

## Limits

- `robots.txt` is a request. Some user-triggered fetchers, including ChatGPT-User and Perplexity-User, may not follow it, and the script can't tell you whether a bot obeys.
- The crawler list is fixed in the script. `anthropic-ai` and `Claude-Web` are old Anthropic tokens, and Amazonbot is listed under live-fetch although Amazon may also use it for training.
- It doesn't check firewall or CDN blocks, meta robots tags or HTTP headers.

## License

MIT license. Made by [Neova Labs](https://neovalabs.net), first published by [SEO ProCheck](https://seoprocheck.com).
