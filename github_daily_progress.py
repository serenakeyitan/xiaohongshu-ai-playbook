#!/usr/bin/env python3
import json
import subprocess
from datetime import datetime, timedelta, timezone
from collections import defaultdict

ORG = "unispark-inc"
MAX_ITEMS = 50


def run(cmd):
    return subprocess.check_output(cmd, text=True)


def gh_api(path):
    out = run(["gh", "api", path])
    return json.loads(out)


def parse_dt(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def within_24h(since, ts):
    if not ts:
        return False
    return parse_dt(ts) >= since


def main():
    now = datetime.now(timezone.utc)
    since = now - timedelta(hours=24)
    since_iso = since.isoformat().replace("+00:00", "Z")

    repos = gh_api(f"orgs/{ORG}/repos?per_page=100")
    repo_names = [r["full_name"] for r in repos]

    totals = defaultdict(int)
    by_repo = []

    for repo in repo_names:
        repo_stats = {
            "repo": repo,
            "commits": 0,
            "prs_opened": 0,
            "prs_merged": 0,
            "prs_closed": 0,
            "issues_opened": 0,
            "issues_closed": 0,
            "ci_failed": 0,
            "ci_success": 0,
        }

        # commits
        try:
            commits = gh_api(f"repos/{repo}/commits?since={since_iso}&per_page={MAX_ITEMS}")
            repo_stats["commits"] = len(commits)
        except Exception:
            commits = []

        # PRs (recent updated, then filter by created/merged/closed in last 24h)
        try:
            prs = gh_api(f"repos/{repo}/pulls?state=all&sort=updated&direction=desc&per_page={MAX_ITEMS}")
            for pr in prs:
                if within_24h(since, pr.get("created_at")):
                    repo_stats["prs_opened"] += 1
                if within_24h(since, pr.get("merged_at")):
                    repo_stats["prs_merged"] += 1
                if pr.get("state") == "closed" and not pr.get("merged_at") and within_24h(since, pr.get("closed_at")):
                    repo_stats["prs_closed"] += 1
        except Exception:
            prs = []

        # issues (exclude PR issues)
        try:
            issues = gh_api(f"repos/{repo}/issues?state=all&sort=updated&direction=desc&per_page={MAX_ITEMS}")
            for it in issues:
                if "pull_request" in it:
                    continue
                if within_24h(since, it.get("created_at")):
                    repo_stats["issues_opened"] += 1
                if it.get("state") == "closed" and within_24h(since, it.get("closed_at")):
                    repo_stats["issues_closed"] += 1
        except Exception:
            issues = []

        # actions runs
        try:
            runs = gh_api(f"repos/{repo}/actions/runs?per_page={MAX_ITEMS}").get("workflow_runs", [])
            for r in runs:
                if not within_24h(since, r.get("created_at")):
                    continue
                if r.get("conclusion") == "success":
                    repo_stats["ci_success"] += 1
                elif r.get("conclusion") in {"failure", "cancelled", "timed_out", "action_required", "startup_failure", "stale"}:
                    repo_stats["ci_failed"] += 1
        except Exception:
            runs = []

        for k in repo_stats:
            if k != "repo":
                totals[k] += repo_stats[k]

        by_repo.append(repo_stats)

    active = [r for r in by_repo if sum(v for k, v in r.items() if k != "repo") > 0]
    active.sort(key=lambda r: (r["commits"] + r["prs_merged"] * 2 + r["prs_opened"] + r["issues_opened"]), reverse=True)

    tldr = []
    tldr.append("TL;DR")
    tldr.append(
        f"- 过去24小时：{totals['commits']} commits，{totals['prs_merged']} PR merged，{totals['prs_opened']} PR opened，{totals['issues_opened']} issues opened。"
    )
    tldr.append(
        f"- CI：成功 {totals['ci_success']}，失败/取消 {totals['ci_failed']}。"
    )
    if active:
        tldr.append(f"- 最活跃仓库：{active[0]['repo']}（commits {active[0]['commits']}，merged {active[0]['prs_merged']}）。")

    lines = tldr + ["", "研发进展（按仓库）"]
    if not active:
        lines.append("- 过去24小时无可见研发活动。")
    else:
        for r in active:
            lines.append(
                f"- {r['repo']}: commits {r['commits']} | PR opened {r['prs_opened']} / merged {r['prs_merged']} / closed {r['prs_closed']} | issues opened {r['issues_opened']} / closed {r['issues_closed']} | CI success {r['ci_success']} / failed {r['ci_failed']}"
            )

    lines.append("")
    lines.append(f"统计口径：GitHub org `{ORG}`，时间窗 {since.strftime('%Y-%m-%d %H:%M UTC')} ~ {now.strftime('%Y-%m-%d %H:%M UTC')}")

    print("\n".join(lines))


if __name__ == "__main__":
    main()
