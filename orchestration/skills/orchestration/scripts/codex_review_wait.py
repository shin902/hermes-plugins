#!/usr/bin/env python3
"""Wait until Codex finishes reviewing the current head of a PR, then print the result.

codex_review_wait.py OWNER/REPO PR [--timeout SECONDS]
First line: GOOD (thumbs-up, no findings), FINDINGS (new ones on this head), OLD_FINDINGS (nothing new,
but earlier threads are unresolved, so no thumbs-up comes), CLOSED or TIMEOUT. Findings follow the first line.
Exit code: 8 on timeout, otherwise 0.
"""
import argparse
import json
import re
import subprocess
import sys
import time

BOT = "chatgpt-codex-connector[bot]"
STATE = re.compile(r"codex-review-state:v1 (\{.*?\}) -->", re.S)


def api(path):
    out = subprocess.run(["gh", "api", "--paginate", "--slurp", path], capture_output=True, text=True, timeout=60)
    if out.returncode:
        raise RuntimeError(out.stderr.strip()[:300])
    pages = json.loads(out.stdout)
    return [item for page in pages for item in page] if isinstance(pages[0], list) else pages[0]


def unresolved(repo, pr):
    query = """query($owner:String!,$name:String!,$pr:Int!){repository(owner:$owner,name:$name){pullRequest(number:$pr){
      reviewThreads(first:100){nodes{isResolved comments(first:1){nodes{author{login} path body url}}}}}}}"""
    owner, name = repo.split("/")
    out = subprocess.run(["gh", "api", "graphql", "-f", f"query={query}", "-f", f"owner={owner}", "-f", f"name={name}", "-F", f"pr={pr}"],
                         capture_output=True, text=True, timeout=60)
    if out.returncode:
        raise RuntimeError(out.stderr.strip()[:300])
    threads = json.loads(out.stdout)["data"]["repository"]["pullRequest"]["reviewThreads"]["nodes"]
    first = [t["comments"]["nodes"][0] for t in threads if not t["isResolved"] and t["comments"]["nodes"]]
    # GraphQL drops the "[bot]" suffix.
    return [c for c in first if (c["author"] or {}).get("login") == BOT.removesuffix("[bot]")]


def by_bot(items):
    return [item for item in items if (item.get("user") or {}).get("login") == BOT]


def check(repo, pr):
    """Return (result, lines), or (None, reason) while the review is not finished."""
    pull = api(f"repos/{repo}/pulls/{pr}")
    head = pull["head"]["sha"]
    if pull["state"] != "open":
        return "CLOSED", ["merged" if pull["merged"] else "closed"]
    states = [m.group(1) for c in by_bot(api(f"repos/{repo}/issues/{pr}/comments")) if (m := STATE.search(c["body"]))]
    review = (json.loads(states[-1]).get("code_review") or {}) if states else {}
    # A result for an older commit, and the thumbs-up that came with it, say nothing about this head.
    if review.get("commit_sha") != head or review.get("status") != "completed":
        return None, f"no finished review for {head[:8]} yet"
    if review.get("has_any_findings"):
        comments = [c for c in by_bot(api(f"repos/{repo}/pulls/{pr}/comments")) if c["original_commit_id"] == head]
        if not comments:
            return "OLD_FINDINGS", [f"{c['path']}\n{c['body']}\n{c['url']}\n---" for c in unresolved(repo, pr)]
        return "FINDINGS", [f"{c['path']}:{c.get('line') or c.get('original_line')}\n{c['body']}\n{c['html_url']}\n---" for c in comments]
    if not any(r["content"] == "+1" for r in by_bot(api(f"repos/{repo}/issues/{pr}/reactions"))):
        return None, f"{head[:8]} has no findings, but no thumbs-up yet"
    return "GOOD", []


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("repo")
    parser.add_argument("pr", type=int)
    parser.add_argument("--timeout", type=int, default=3600)
    parser.add_argument("--interval", type=int, default=20)
    args = parser.parse_args()
    url = f"https://github.com/{args.repo}/pull/{args.pr}"
    deadline = time.monotonic() + args.timeout
    previous = None
    while True:
        try:
            result, detail = check(args.repo, args.pr)
        except (RuntimeError, subprocess.TimeoutExpired, ValueError) as error:
            result, detail = None, f"could not read the PR: {error}"
        # Inline comments could lag behind the summary, so look twice before saying there is nothing new.
        if result == "OLD_FINDINGS" and previous != result:
            previous, result, detail = result, None, "checking again for new comments"
        if result:
            print(result, url, *detail, sep="\n")
            return 0
        if time.monotonic() >= deadline:
            print("TIMEOUT", url, detail, sep="\n")
            return 8
        time.sleep(args.interval)


if __name__ == "__main__":
    sys.exit(main())
