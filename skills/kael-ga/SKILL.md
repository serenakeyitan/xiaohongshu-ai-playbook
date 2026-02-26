---
name: kael-ga
description: 生成 Kael 每日 GA 总结（TL;DR + Bullet points + 7天趋势图），并发送到指定 Feishu 群。
---

# Kael GA Daily Skill

## What it does
- 拉取 GA4 Data API 数据（property: 514408675）
- 输出今日表现：增长、留存代理、转化漏斗
- 输出用户来源：origin（sessionSource + channel group）和 geographic（country）
- 生成过去7天趋势图

## Run manually
```bash
/root/.openclaw/skills/ga4/.venv/bin/python3 /root/.openclaw/workspace/kael_ga_daily_report.py
```
返回 JSON：
- `message`: 可直接发送的 bullet points 文本
- `image_path`: 图文件路径

## Schedule
建议用 cron 每天北京时间 09:30 触发，由 agent 自动发送到 Feishu 群。
