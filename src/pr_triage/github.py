"""Optional GitHub mode: fetch a PR diff and post a review.

Used only when the operator passes --github and GITHUB_TOKEN is set.
All calls are read-only except posting the review itself, which the
operator explicitly requested. Failures here never break the local
analysis — the review is printed to stdout either way.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

API = "https://api.github.com"
UA = "pr-triage-agent/0.1 (+https://github.com/minibai2026/pr-triage-agent)"


def _token() -> str | None:
    return os.environ.get("GITHUB_TOKEN") or None


def _get(url: str, accept: str) -> str:
    req = urllib.request.Request(url, headers={
        "Accept": accept,
        "User-Agent": UA,
        "Authorization": f"Bearer {_token()}",
    })
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", "replace")


def fetch_pr_diff(owner: str, repo: str, number: int) -> tuple[str, str, str]:
    """Return (diff_text, title, body) for a pull request."""
    diff = _get(f"{API}/repos/{owner}/{repo}/pulls/{number}",
                "application/vnd.github.diff")
    meta = json.loads(_get(f"{API}/repos/{owner}/{repo}/pulls/{number}",
                           "application/vnd.github+json"))
    return diff, meta.get("title", ""), meta.get("body") or ""


def post_review(owner: str, repo: str, number: int, body: str,
                comments: list[dict], event: str) -> dict:
    """Post a PR review. event is APPROVE | REQUEST_CHANGES | COMMENT.

    The agent only ever posts COMMENT or REQUEST_CHANGES — it never
    approves a PR on a human's behalf.
    """
    if event not in ("COMMENT", "REQUEST_CHANGES"):
        raise ValueError("agent never posts APPROVE reviews")
    payload = {
        "body": body,
        "event": event,
        "comments": comments,
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        f"{API}/repos/{owner}/{repo}/pulls/{number}/reviews",
        data=data, method="POST", headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": UA,
            "Authorization": f"Bearer {_token()}",
            "Content-Type": "application/json",
        })
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(
            f"GitHub review post failed: HTTP {exc.code} "
            f"{exc.read().decode('utf-8', 'replace')[:300]}") from exc
