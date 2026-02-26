#!/usr/bin/env python3
import json
import subprocess
from datetime import date, timedelta
from pathlib import Path
import pandas as pd
import matplotlib.pyplot as plt

ROOT = Path('/root/.openclaw/workspace')
GA_SCRIPT = '/root/.openclaw/skills/ga4/scripts/ga4_query.py'
PY = '/root/.openclaw/skills/ga4/.venv/bin/python3'
ENV_SETUP = 'set -a && source /root/.openclaw/skills/ga4/.env && set +a'


def run_ga(args):
    cmd = f"{ENV_SETUP} && {PY} {GA_SCRIPT} {args} --json"
    out = subprocess.check_output(['bash', '-lc', cmd], text=True)
    return json.loads(out)


def pct(a, b):
    if b == 0:
        return 0.0
    return (a - b) / b * 100.0


def main():
    today = date.today()
    yesterday = today - timedelta(days=1)
    start_7d = today - timedelta(days=6)

    t = today.isoformat()
    y = yesterday.isoformat()
    s = start_7d.isoformat()

    growth_7d = run_ga(f"--metrics sessions,totalUsers,newUsers,engagementRate --dimension date --start {s} --end {t} --limit 20")
    source_today = run_ga(f"--metric sessions --dimension sessionSource --start {t} --end {t} --limit 15")
    channel_today = run_ga(f"--metric sessions --dimension sessionDefaultChannelGroup --start {t} --end {t} --limit 10")
    country_today = run_ga(f"--metric sessions --dimension country --start {t} --end {t} --limit 15")
    funnel_7d = run_ga(f"--metrics screenPageViews --dimensions date,pagePath --start {s} --end {t} --filter \"pagePath=~^(/home|/paper-chat|/auth/sign-in|/auth/sign-up)$\" --limit 200")
    funnel_today = run_ga(f"--metric screenPageViews --dimension pagePath --start {t} --end {t} --limit 100")

    g = pd.DataFrame(growth_7d)
    for c in ['sessions', 'totalUsers', 'newUsers', 'engagementRate']:
        g[c] = pd.to_numeric(g[c])
    g['date'] = pd.to_datetime(g['date'], format='%Y%m%d')
    g = g.sort_values('date').reset_index(drop=True)
    g['returningUsers'] = g['totalUsers'] - g['newUsers']

    today_row = g[g['date'] == pd.to_datetime(t)]
    y_row = g[g['date'] == pd.to_datetime(y)]
    if today_row.empty:
        raise RuntimeError('No GA data for today')
    tr = today_row.iloc[0]
    yr = y_row.iloc[0] if not y_row.empty else tr

    sessions = int(tr['sessions'])
    total_users = int(tr['totalUsers'])
    new_users = int(tr['newUsers'])
    engage = float(tr['engagementRate'])
    returning = int(tr['returningUsers'])
    ret_ratio = (returning / total_users * 100.0) if total_users else 0.0

    sessions_y = int(yr['sessions'])
    total_y = int(yr['totalUsers'])
    new_y = int(yr['newUsers'])
    engage_y = float(yr['engagementRate'])
    returning_y = int(yr['returningUsers'])
    ret_ratio_y = (returning_y / total_y * 100.0) if total_y else 0.0

    # funnel today
    funnel_map = {r['pagePath']: int(r['screenPageViews']) for r in funnel_today}
    home = funnel_map.get('/home', 0)
    paper = funnel_map.get('/paper-chat', 0)
    signin = funnel_map.get('/auth/sign-in', 0)
    signup = funnel_map.get('/auth/sign-up', 0)

    hp = (paper / home * 100.0) if home else 0.0
    ps = (signin / paper * 100.0) if paper else 0.0
    ss = (signup / signin * 100.0) if signin else 0.0

    # sources/countries
    source_top = source_today[:5]
    channel_top = channel_today[:5]
    country_top = country_today[:8]

    # plot
    f = pd.DataFrame(funnel_7d)
    f['date'] = pd.to_datetime(f['date'], format='%Y%m%d')
    f['screenPageViews'] = pd.to_numeric(f['screenPageViews'])
    order = ['/home', '/paper-chat', '/auth/sign-in', '/auth/sign-up']
    pivot = f.pivot_table(index='date', columns='pagePath', values='screenPageViews', aggfunc='sum').fillna(0)
    for c in order:
        if c not in pivot.columns:
            pivot[c] = 0
    pivot = pivot[order].sort_index()

    plt.style.use('seaborn-v0_8-whitegrid')
    fig, axes = plt.subplots(3, 1, figsize=(11, 13), constrained_layout=True)

    axes[0].plot(g['date'], g['sessions'], marker='o', label='Sessions')
    axes[0].plot(g['date'], g['totalUsers'], marker='o', label='Total Users')
    axes[0].plot(g['date'], g['newUsers'], marker='o', label='New Users')
    axes[0].set_title('Kael GA 7-day Growth Trend')
    axes[0].legend()

    axes[1].plot(g['date'], g['returningUsers'], marker='o', label='Returning Users (proxy)')
    axes[1].plot(g['date'], g['engagementRate'] * 100, marker='o', label='Engagement Rate %')
    axes[1].set_title('Kael GA 7-day Retention Proxy')
    axes[1].legend()

    for col in order:
        axes[2].plot(pivot.index, pivot[col], marker='o', label=col)
    axes[2].set_title('Kael GA 7-day Funnel PageView Trend')
    axes[2].legend(loc='upper left', ncol=2)

    for ax in axes:
        ax.set_xlabel('Date')

    img_path = ROOT / 'kael_ga_7d_daily.png'
    fig.savefig(img_path, dpi=180)

    # text
    lines = []
    lines.append('TL;DR')
    lines.append(f"- 亮点：回访用户占比 {ret_ratio:.1f}%（昨日 {ret_ratio_y:.1f}%），复访基础在增强。")
    lines.append(f"- 风险：增长与参与度回落（Sessions {sessions}，DoD {pct(sessions, sessions_y):+.1f}%；Engagement {engage*100:.1f}% vs 昨日 {engage_y*100:.1f}%）。")
    lines.append('- 建议：优先优化 /paper-chat -> /auth/sign-in /sign-up 的转化链路；同时补齐 UTM，降低(not set)占比。')
    lines.append('')

    lines.append('今日表现（增长 / 留存 / 转化漏斗）')
    lines.append(f"- 增长：Sessions {sessions}（DoD {pct(sessions, sessions_y):+.1f}%）；Total Users {total_users}（DoD {pct(total_users, total_y):+.1f}%）；New Users {new_users}（DoD {pct(new_users, new_y):+.1f}%）")
    lines.append(f"- 留存（代理）：Returning Users {returning}（昨日 {returning_y}）；Returning Ratio {ret_ratio:.1f}%（昨日 {ret_ratio_y:.1f}%）；Engagement Rate {engage*100:.1f}%")
    lines.append(f"- 漏斗（PV）：/home {home} -> /paper-chat {paper} ({hp:.1f}%) -> /auth/sign-in {signin} ({ps:.1f}%) -> /auth/sign-up {signup} ({ss:.1f}%)")
    lines.append('')

    lines.append('用户来源（Origin）')
    for r in source_top:
        lines.append(f"- {r['sessionSource']}: {r['sessions']} sessions")
    lines.append('- 渠道分组（sessionDefaultChannelGroup）:')
    for r in channel_top:
        lines.append(f"  - {r['sessionDefaultChannelGroup']}: {r['sessions']}")
    lines.append('')

    lines.append('地理分布（Geographic）')
    for r in country_top:
        lines.append(f"- {r['country']}: {r['sessions']} sessions")
    lines.append('')

    lines.append(f"（统计区间：今日 {t}；趋势图 {s} ~ {t}）")

    out = {
        'message': '\n'.join(lines),
        'image_path': str(img_path),
    }
    print(json.dumps(out, ensure_ascii=False))


if __name__ == '__main__':
    main()
