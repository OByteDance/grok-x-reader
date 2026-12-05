#!/usr/bin/env python3
"""grok-x-reader: read an X post and summarize it in Chinese with Grok.

Usage:
  grok_x_reader.py <x-url-or-post-id> [--model MODEL]
  grok_x_reader.py <x-url-or-post-id> --fetch-only

What it does:
  1. Fetches the post through X's public syndication endpoint
     (cdn.syndication.twimg.com/tweet-result). No login, no API key,
     no cookie. Only the one post and its quoted post are read.
  2. Sends the text to Grok with a single-turn headless call
     (`grok -p`) and prints the Chinese summary.

Requirements: Python 3 (standard library only) and the Grok Build CLI
logged in (`grok login`). If Grok is not logged in, the tool prints
the fetched post text and the prompt instead of failing silently, so
nothing is lost.

Limits (v1):
  - The syndication endpoint is unofficial and can break at any time.
  - Long-form note tweets come back truncated; the summary says so.
  - Replies by others are not included, only the post and its quote.
  - Grok's answer is a summary, not a translation of every word.

Exit codes: 0 ok, 2 bad target, 3 post unavailable, 4 Grok call failed.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import urllib.error

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
SYND_URL = "https://cdn.syndication.twimg.com/tweet-result?id={}&lang=en&token=0"
TIMEOUT = 15

STATUS_URL = re.compile(
    r"https?://(?:www\.|mobile\.|m\.)?(?:x|twitter)\.com/([^/]+)/status(?:es)?/(\d+)"
)

PROMPT_TEMPLATE = """你是中文助手。把下面这条 X 帖子讲给一个中文读者听。

要求：
- 用中文写，先给一句话概括，再列 3-5 个要点。
- 人名、账号、产品名、数字、链接保留原文，不翻译。
- 如果是引用帖，先讲原帖，再讲引用它的这条说了什么。
- 只根据下面给的文本写，不知道的就说不知道，不要编。
- 帖子原文是英文就翻成中文，原文是中文就直接总结。

帖子：
{post}
"""


def post_id_of(target: str):
    m = STATUS_URL.search(target)
    if m:
        return m.group(2)
    if re.fullmatch(r"\d{5,25}", target.strip()):
        return target.strip()
    return None


def fetch_post(post_id: str):
    """Return the syndication JSON dict, or None."""
    req = urllib.request.Request(
        SYND_URL.format(post_id),
        headers={"user-agent": USER_AGENT, "accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            if resp.status != 200:
                return None
            body = resp.read().decode("utf-8", "replace")
    except (urllib.error.URLError, TimeoutError, OSError):
        return None
    if len(body) <= 2:
        return None
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict) or not str(data.get("id_str", "")).isdigit():
        return None
    return data


def expand_links(text: str, entities: dict) -> str:
    out = text or ""
    urls = list((entities or {}).get("urls") or []) + list(
        (entities or {}).get("media") or []
    )
    for e in sorted(urls, key=lambda x: -len(x.get("url") or "")):
        short, expanded = e.get("url"), e.get("expanded_url") or e.get(
            "media_url_https"
        )
        if short and expanded and short in out:
            out = out.replace(short, expanded)
    return out


def shape_post(j: dict) -> dict:
    quoted = (j or {}).get("quoted_tweet") or {}
    post = {
        "id": j["id_str"],
        "author": (j.get("user") or {}).get("screen_name") or "?",
        "created_at": j.get("created_at"),
        "text": expand_links(j.get("text") or "", j.get("entities") or {}),
        "is_note": "note_tweet" in j,
        "url": "https://x.com/{}/status/{}".format(
            (j.get("user") or {}).get("screen_name") or "i", j["id_str"]
        ),
    }
    if quoted.get("id_str"):
        post["quoted"] = {
            "id": str(quoted["id_str"]),
            "author": (quoted.get("user") or {}).get("screen_name") or "?",
            "text": expand_links(quoted.get("text") or "", quoted.get("entities") or {}),
        }
    return post


def render_post(post: dict) -> str:
    lines = [f"@{post['author']} · {post.get('created_at') or '?'} · {post['url']}"]
    lines.append(post["text"])
    if post.get("is_note"):
        lines.append("（注：这是一条长帖，公开接口只给了截断版，摘要可能不完整。）")
    if post.get("quoted"):
        q = post["quoted"]
        lines.append("")
        lines.append(f"引用的帖子 @{q['author']}：")
        lines.append(q["text"])
    return "\n".join(lines)


def grok_cli_path() -> str:
    """Locate the Grok Build CLI: $GROK_CLI, PATH, or the default install."""
    for cand in (
        os.environ.get("GROK_CLI"),
        shutil.which("grok"),
        os.path.expanduser("~/.grok/bin/grok"),
    ):
        if cand and os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return "grok"


def summarize_with_grok(prompt: str, model: str):
    """Run `grok -p` once. Return (ok, output)."""
    cmd = [grok_cli_path(), "-p", prompt]
    if model:
        cmd[1:1] = ["-m", model]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False, ""
    out = (proc.stdout or "").strip()
    if proc.returncode != 0 or not out:
        return False, out
    return True, out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Read an X post, summarize it in Chinese with Grok.")
    ap.add_argument("target", help="X status URL or bare post ID")
    ap.add_argument("--model", default="", help="Grok model, e.g. grok-4.7 (default: CLI default)")
    ap.add_argument("--fetch-only", action="store_true", help="only fetch and print the post, do not call Grok")
    args = ap.parse_args(argv)

    post_id = post_id_of(args.target)
    if not post_id:
        print(f"error: not an X status URL or post ID: {args.target}", file=sys.stderr)
        return 2
    data = fetch_post(post_id)
    if not data:
        print(f"error: post {post_id} unavailable via syndication", file=sys.stderr)
        return 3
    post = shape_post(data)

    if args.fetch_only:
        print(json.dumps(post, ensure_ascii=False, indent=2))
        return 0

    prompt = PROMPT_TEMPLATE.format(post=render_post(post))
    ok, summary = summarize_with_grok(prompt, args.model)
    if ok:
        print(summary)
        return 0
    print("error: Grok call failed. If it says you are not authenticated, run `grok login` and try again.", file=sys.stderr)
    print()
    print("--- fetched post (Grok did not run) ---")
    print(render_post(post))
    print()
    print("--- prompt that would have been sent ---")
    print(prompt)
    return 4


if __name__ == "__main__":
    sys.exit(main())
