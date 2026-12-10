#!/usr/bin/env python3
"""Refresh the daily section of the profile README.

The section is curated on purpose. Only pull requests in repositories
with at least MIN_STARS stars are shown, so small merges stay off the
profile. The QA suite line counts files and test case ids only. It
never claims any test was run or passed.
"""

import base64
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

USERNAME = "gihanhemachandra"
QA_REPO = "gihanhemachandra/SauceDemo-QA-Suite"
MIN_STARS = 10
START = "<!--DAILY_START-->"
END = "<!--DAILY_END-->"
API = "https://api.github.com"


def fetch(url):
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "profile-readme-daily-update",
    }
    token = os.environ.get("GITHUB_TOKEN", "")
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def search_pull_requests(state):
    query = "author:%s type:pr is:%s" % (USERNAME, state)
    url = API + "/search/issues?" + urllib.parse.urlencode(
        {"q": query, "per_page": 100}
    )
    return fetch(url)["items"]


def qualifying_pull_requests(state, repo_cache):
    results = []
    for item in search_pull_requests(state):
        repo = repo_cache.get(item["repository_url"])
        if repo is None:
            repo = fetch(item["repository_url"])
            repo_cache[item["repository_url"]] = repo
        if repo["owner"]["login"].lower() == USERNAME.lower():
            continue
        if repo["stargazers_count"] < MIN_STARS:
            continue
        merged_at = (item.get("pull_request") or {}).get("merged_at")
        if state == "merged" and not merged_at:
            merged_at = fetch(item["pull_request"]["url"]).get("merged_at")
        results.append(
            {
                "repo": repo["full_name"],
                "number": item["number"],
                "url": item["html_url"],
                "merged_at": merged_at or "",
                "created_at": item["created_at"],
            }
        )
    return results


def count_manual_cases(texts):
    ids = set()
    for text in texts:
        ids.update(re.findall(r"\bTC_[A-Z]+_\d+\b", text))
    return len(ids)


def count_spec_files(paths):
    pattern = re.compile(r"^tests/.*\.spec\.(js|ts|mjs|cjs)$")
    return sum(1 for path in paths if pattern.match(path))


def qa_suite_counts():
    tree = fetch(API + "/repos/" + QA_REPO + "/git/trees/main?recursive=1")
    entries = [entry for entry in tree["tree"] if entry["type"] == "blob"]
    paths = [entry["path"] for entry in entries]
    texts = []
    for entry in entries:
        if entry["path"].startswith("test-cases/") and entry["path"].endswith(".md"):
            blob = fetch(entry["url"])
            texts.append(base64.b64decode(blob["content"]).decode("utf-8"))
    manual = count_manual_cases(texts)
    specs = count_spec_files(paths)
    if manual == 0 or specs == 0:
        raise RuntimeError("QA suite counts came back empty, refusing to write")
    return manual, specs


def link(pr):
    return "[%s#%d](%s)" % (pr["repo"], pr["number"], pr["url"])


def build_section(merged, open_prs, manual, specs):
    if merged:
        latest = max(merged, key=lambda pr: pr["merged_at"])
        latest_line = "**Latest merged contribution:** " + link(latest)
    else:
        latest_line = "**Latest merged contribution:** none yet"
    if open_prs:
        shown = sorted(open_prs, key=lambda pr: pr["created_at"], reverse=True)[:3]
        review_line = "**In review now:** " + ", ".join(link(pr) for pr in shown)
    else:
        review_line = "**In review now:** nothing at the moment"
    qa_line = "**QA suite:** %d manual test cases, %d Playwright spec files" % (
        manual,
        specs,
    )
    return "\n\n".join([latest_line, review_line, qa_line])


def replace_section(readme, section):
    pattern = re.compile(re.escape(START) + r".*?" + re.escape(END), re.DOTALL)
    if not pattern.search(readme):
        raise RuntimeError("Daily markers are missing from README.md")
    return pattern.sub(START + "\n\n" + section + "\n\n" + END, readme, count=1)


def main():
    repo_cache = {}
    merged = qualifying_pull_requests("merged", repo_cache)
    open_prs = qualifying_pull_requests("open", repo_cache)
    manual, specs = qa_suite_counts()
    section = build_section(merged, open_prs, manual, specs)
    path = Path("README.md")
    updated = replace_section(path.read_text(encoding="utf-8"), section)
    path.write_text(updated, encoding="utf-8")
    print(section)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("Daily README update failed: %s" % error, file=sys.stderr)
        raise SystemExit(1)
