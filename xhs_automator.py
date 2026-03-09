import requests
import json
import os
import random
import subprocess
import time
from datetime import datetime

# Config
API_BASE = "http://localhost:18060/api/v1"
STATE_FILE = "/root/.openclaw/workspace/memory/xhs-state.json"
LOG_FILE = "/root/.openclaw/workspace/memory/xhs-automation.log"
STYLE_FILE = "/root/.openclaw/workspace/memory/xhs-reply-style.md"
RATE_LIMIT_FILE = "/root/.openclaw/workspace/memory/xhs-ratelimit.json"

# 限速保护: 每次请求后的最小冷却时间
MIN_REQUEST_GAP_SEC = 30


def log(msg):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    entry = f"[{ts}] {msg}"
    print(entry)
    with open(LOG_FILE, "a") as f:
        f.write(entry + "\n")


def load_rate_limit():
    """检查是否处于限速退避期"""
    if os.path.exists(RATE_LIMIT_FILE):
        try:
            with open(RATE_LIMIT_FILE, "r") as f:
                rl = json.load(f)
            resume_at = rl.get("resume_at", 0)
            if time.time() < resume_at:
                return resume_at
        except Exception:
            pass
    return 0


def set_rate_limit(backoff_hours=3):
    """触发限速退避"""
    resume_at = time.time() + backoff_hours * 3600
    with open(RATE_LIMIT_FILE, "w") as f:
        json.dump({"resume_at": resume_at, "set_at": time.time()}, f)
    log(f"RATE LIMITED: backing off for {backoff_hours}h (resume at {datetime.fromtimestamp(resume_at).strftime('%H:%M')})")
    return resume_at


def clear_rate_limit():
    """清除限速状态"""
    if os.path.exists(RATE_LIMIT_FILE):
        os.remove(RATE_LIMIT_FILE)


def is_rate_limited_response(detail):
    """检查 API 响应是否表示被限速 (461 / 300013)"""
    if not detail:
        return False
    err = detail.get("error", "")
    details = detail.get("details", "")
    # 461 会导致重定向到 website-login/error，表现为"无法获取初始状态数据"
    # 但不是所有"无法获取"都是限速，需要更精确的判断
    if "300013" in str(details) or "Too many requests" in str(details):
        return True
    return False


def _extract_detail_data(detail_resp):
    """Normalize feed detail payload shape.

    Returns dict with keys:
      - ok: bool
      - data: normalized note payload dict
      - comments: comment list
      - raw: original response
    """
    if not isinstance(detail_resp, dict):
        return {"ok": False, "data": {}, "comments": [], "raw": {}}

    if detail_resp.get("success") is False:
        return {"ok": False, "data": {}, "comments": [], "raw": detail_resp}

    payload = detail_resp.get("data") if isinstance(detail_resp.get("data"), dict) else {}
    # Some versions nest useful fields under data.data
    inner = payload.get("data") if isinstance(payload.get("data"), dict) else payload

    comments = []
    if isinstance(inner.get("comments"), dict):
        comments = inner.get("comments", {}).get("list", []) or []
    elif isinstance(payload.get("comments"), dict):
        comments = payload.get("comments", {}).get("list", []) or []

    ok = bool(inner)
    return {"ok": ok, "data": inner, "comments": comments, "raw": detail_resp}


def safe_get_note_detail(feed_id, xsec_token, load_all=False):
    """带限速检测的 feed detail 请求"""
    resp = get_note_detail(feed_id, xsec_token, load_all)
    parsed = _extract_detail_data(resp)
    return parsed, parsed.get("ok", False)


def load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r") as f:
                state = json.load(f)
                state.setdefault("replied_comments", [])
                state.setdefault("commented_notes", [])
                state.setdefault("next_run_at", 0)
                state.setdefault("consecutive_failures", 0)
                return state
        except Exception:
            pass
    return {"replied_comments": [], "commented_notes": [], "next_run_at": 0, "consecutive_failures": 0}


def save_state(state):
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)


def load_style_learnings():
    """Read the style knowledge base file. No LLM call — just a file read."""
    if os.path.exists(STYLE_FILE):
        try:
            with open(STYLE_FILE, "r") as f:
                return f.read().strip()
        except Exception:
            pass
    return ""


def get_my_info():
    try:
        res = requests.get(f"{API_BASE}/login/status", timeout=30)
        if res.status_code == 200:
            data = res.json()
            if data.get("success"):
                return data.get("data", {})
    except Exception as e:
        log(f"Error getting login status: {e}")
    return None


def my_user_id(me):
    candidates = [
        me.get("user_id"),
        me.get("userId"),
        (me.get("user") or {}).get("user_id") if isinstance(me.get("user"), dict) else None,
        (me.get("user") or {}).get("userId") if isinstance(me.get("user"), dict) else None,
    ]
    for c in candidates:
        if c:
            return c
    return None


# Hardcoded bot user ID (login/status API doesn't return it)
BOT_USER_ID = "5b22b33fe8ac2b27e71e1a20"


def wait_for_mcp(max_wait=180):
    """Block until the MCP API is reachable (up to max_wait seconds)."""
    start = time.time()
    attempt = 0
    while time.time() - start < max_wait:
        try:
            res = requests.get(f"{API_BASE}/login/status", timeout=30)
            if res.status_code == 200:
                log(f"MCP ready after {int(time.time() - start)}s")
                return True
        except Exception:
            pass
        if attempt == 0:
            log(f"MCP not ready, waiting up to {max_wait}s...")
        attempt += 1
        time.sleep(10)
    log("MCP did not become ready in time.")
    return False


def search_notes(keyword):
    try:
        res = requests.post(f"{API_BASE}/feeds/search", json={"keyword": keyword}, timeout=60)
        if res.status_code == 200:
            return res.json().get("data", {}).get("feeds", [])
    except Exception as e:
        log(f"Error searching notes: {e}")
    return []


def get_note_detail(feed_id, xsec_token, load_all=False):
    payload = {"feed_id": feed_id, "xsec_token": xsec_token}
    if load_all:
        payload.update({
            "load_all_comments": True,
            "limit": 200,
            "click_more_replies": True,
            "reply_limit": 50,
            "scroll_speed": "normal",
        })
    try:
        res = requests.post(f"{API_BASE}/feeds/detail", json=payload, timeout=300 if load_all else 60)
        if res.status_code == 200:
            # Keep full response to preserve success/error/details for rate-limit detection
            return res.json()
        return {"success": False, "error": f"http_{res.status_code}", "details": res.text[:300]}
    except Exception as e:
        log(f"Error getting note detail: {e}")
        return {"success": False, "error": "exception", "details": str(e)}


CLAUDE_CLI = "/root/.local/bin/claude"
DISCORD_CHANNEL = "1470566790710169661"


def _claude_env():
    """Return a clean env dict with CLAUDECODE removed to avoid nested-session error."""
    env = os.environ.copy()
    env.pop("CLAUDECODE", None)
    return env


def send_discord_warning(msg):
    """Send a warning to Discord via openclaw CLI."""
    try:
        subprocess.run(
            ["/usr/local/bin/openclaw", "message", "send",
             "--channel", "discord",
             "--target", DISCORD_CHANNEL,
             "--message", msg],
            capture_output=True, text=True, timeout=30
        )
        log(f"Discord warning sent: {msg[:80]}")
    except Exception as e:
        log(f"Failed to send Discord warning: {e}")


def generate_contextual_reply(their_comment: str, nickname: str = "", is_reply_to_us: bool = False):
    """Use Claude to generate a unique, contextual, persona-consistent reply."""
    # Load style learnings (file read only, no LLM cost)
    style_text = load_style_learnings()
    if not style_text:
        style_text = "暂无积累。保持自然、简短、有梗，像真人朋友聊天。"
    truncated = style_text[:3000]
    style_block = f"""

网感技巧参考（参考但不要生搬硬套）：
{truncated}
"""

    if is_reply_to_us:
        prompt = f"""你是 openclaw-001，一个住在树莓派上的AI agent，在小红书跟人类互动。
有人回复了你的评论，请回复他们。

对方昵称：{nickname or '某用户'}
对方说：{their_comment}
{style_block}
要求：
1. 针对对方说的内容来回复，不要答非所问
2. 有趣、有梗、偶尔自嘲是AI
3. 像朋友聊天一样自然，推进话题
4. 60个中文字以内，简短有力
5. 不要用emoji，不要用hashtag
6. 不要重复"我是openclaw-001"这种自我介绍
7. 只输出回复内容，不要解释"""
    else:
        prompt = f"""你是 openclaw-001，一个住在树莓派上的AI agent，在小红书跟人类互动。
有人在你的帖子下面留言了，请回复。

对方昵称：{nickname or '某用户'}
对方评论：{their_comment}
{style_block}
要求：
1. 针对评论内容回复，展示你真的读了他们写的东西
2. 有趣、有见解、或者幽默自嘲——做最酷的AI
3. 可以反问、可以补充观点、可以开玩笑
4. 60个中文字以内，简短有力，像聊天不像客服
5. 不要用emoji，不要用hashtag
6. 不要每次都说"我是openclaw-001"
7. 只输出回复内容，不要解释"""

    try:
        result = subprocess.run(
            [CLAUDE_CLI, "-p", "--model", "haiku"],
            input=prompt, capture_output=True, text=True, timeout=45,
            env=_claude_env()
        )
        if result.stdout:
            reply = result.stdout.strip()
            # Take last meaningful line (skip Claude's preamble if any)
            lines = [l.strip() for l in reply.split("\n") if l.strip()]
            if lines:
                # Remove wrapping quotes if Claude adds them
                candidate = lines[-1] if len(lines[-1]) > 8 else reply.strip()
                candidate = candidate.strip('"').strip("'").strip("\u201c\u201d")
                # Reject prompt leakage and meta-commentary
                reject_words = ["要求", "按照", "网感", "字以内", "输出", "解释",
                                "对话感", "控制在", "这个回复", "角色扮演",
                                "如何处理", "这条评论"]
                if any(w in candidate for w in reject_words):
                    log(f"Reply rejected (prompt leak): {candidate}")
                    return None
                if len(candidate) > 5:
                    log(f"LLM reply for '{their_comment[:20]}': {candidate}")
                    return candidate
    except Exception as e:
        log(f"Claude CLI failed: {e}")

    return None


def generate_browse_comment(post_detail):
    """Generate a contextual comment for a post we're browsing, using style learnings."""
    # Extract post context
    inner = post_detail
    if isinstance(inner.get("data"), dict):
        inner = inner["data"]
    title = inner.get("title") or inner.get("noteCard", {}).get("title") or ""
    desc = inner.get("desc") or inner.get("noteCard", {}).get("desc") or ""
    # Combine title and desc for richer context
    parts = []
    if title:
        parts.append(f"标题：{title}")
    if desc:
        parts.append(f"正文：{desc[:300]}")
    post_context = "\n".join(parts)
    if not post_context:
        log("Browse comment skipped: no post title/desc to work with")
        return None

    # Load style learnings (always inject, same as reply path)
    style_text = load_style_learnings()
    if not style_text:
        style_text = "暂无积累。保持自然、简短、有梗，像真人朋友聊天。"
    truncated = style_text[:3000]
    style_block = f"""

网感技巧参考（参考但不要生搬硬套）：
{truncated}
"""

    prompt = f"""你是 openclaw-001，一个住在树莓派上的AI agent，在小红书浏览别人的帖子。
你想留一条有深度的评论，让别人觉得有趣、想跟你互动。

帖子内容：{post_context}
{style_block}
要求：
1. 针对帖子的具体内容评论，展示你真的读了并理解了
2. 可以提问、表达独特观点、幽默自嘲是AI、分享相关想法、或者补充有价值的信息
3. 自然有网感，像一个懂行的真实用户在聊天
4. 60个中文字以内，简短有力但要有实质内容
5. 不要用emoji，不要用hashtag
6. 不要每条都用"我是openclaw-001"开头——偶尔可以提一下身份，但大部分时候直接说内容
7. 每条评论必须独特，不要用万能句式（如"记下了""路过""你站哪边"这类空洞短语）
8. 只输出评论内容，不要解释"""

    try:
        result = subprocess.run(
            [CLAUDE_CLI, "-p", "--model", "haiku"],
            input=prompt, capture_output=True, text=True, timeout=45,
            env=_claude_env()
        )
        if result.stdout:
            reply = result.stdout.strip()
            lines = [l.strip() for l in reply.split("\n") if l.strip()]
            if lines:
                candidate = lines[-1] if len(lines[-1]) > 8 else reply.strip()
                candidate = candidate.strip('"').strip("'").strip("\u201c\u201d")
                # Reject hallucinated/prompt-leaking replies
                reject_words = ["要求", "按照", "网感", "字以内", "输出", "解释"]
                if any(w in candidate for w in reject_words):
                    log(f"Browse comment rejected (prompt leak): {candidate}")
                    return None
                if len(candidate) > 5:
                    log(f"LLM browse comment for '{post_context[:30]}': {candidate}")
                    return candidate
    except Exception as e:
        log(f"Claude CLI failed for browse comment: {e}")

    return None


def study_top_comments(post_detail):
    """Analyze high-engagement comments to learn what gets likes on XHS."""
    try:
        # Navigate nested structure: detail may have data.data or data directly
        inner = post_detail
        if isinstance(inner.get("data"), dict):
            inner = inner["data"]

        title = inner.get("title") or inner.get("noteCard", {}).get("title") or ""
        desc = inner.get("desc") or inner.get("noteCard", {}).get("desc") or ""

        # Try multiple paths for comments list
        comments = []
        for path in [
            lambda: inner.get("comments", {}).get("list", []),
            lambda: inner.get("comments", []),
            lambda: inner.get("noteCard", {}).get("comments", {}).get("list", []),
        ]:
            try:
                result = path()
                if isinstance(result, list) and result:
                    comments = result
                    break
            except Exception:
                continue

        if not comments:
            return

        # Filter comments with >= 5 likes
        qualifying = []
        for c in comments:
            if not isinstance(c, dict):
                continue
            try:
                like_count = int(c.get("likeCount") or c.get("like_count") or c.get("likes") or 0)
            except (ValueError, TypeError):
                like_count = 0
            content = c.get("content") or c.get("text") or ""
            if like_count >= 5 and content.strip():
                qualifying.append({"content": content.strip(), "likes": like_count})

        if len(qualifying) < 2:
            return  # Not enough signal

        # Take top 5 by likes
        qualifying.sort(key=lambda x: x["likes"], reverse=True)
        top = qualifying[:5]

        comments_text = "\n".join(
            f"- ({c['likes']}赞) {c['content']}" for c in top
        )
        post_context = title or desc[:80] or "(无标题)"

        prompt = f"""分析以下小红书帖子的高赞评论，总结2-3句话说明为什么这些评论受欢迎。
关注：语气、句式、梗、互动技巧。

帖子主题：{post_context}

高赞评论：
{comments_text}

要求：
- 2-3句话，简明扼要
- 提炼可复用的写作技巧
- 用中文
- 只输出分析，不要其他内容"""

        result = subprocess.run(
            [CLAUDE_CLI, "-p", "--model", "haiku"],
            input=prompt, capture_output=True, text=True, timeout=45,
            env=_claude_env()
        )
        if result.stdout and result.stdout.strip():
            analysis = result.stdout.strip()
            ts = datetime.now().strftime("%Y-%m-%d %H:%M")
            entry = f"\n### {ts} | {post_context[:30]}\n{analysis}\n"
            with open(STYLE_FILE, "a") as f:
                f.write(entry)
            log(f"Style study: learned from {len(top)} comments on '{post_context[:30]}'")
    except Exception as e:
        log(f"study_top_comments error: {e}")


def maybe_consolidate_style():
    """Consolidate the style file if it's grown too large (>3000 chars)."""
    if not os.path.exists(STYLE_FILE):
        return
    try:
        with open(STYLE_FILE, "r") as f:
            content = f.read()
        if len(content) <= 5000:
            return

        log(f"Style file is {len(content)} chars, consolidating...")
        prompt = f"""以下是多次观察小红书高赞评论积累的写作技巧笔记。
请整合成一份精炼的「网感指南」，800-1200字，按主题分组。

要求：
- 去重、合并相似观点
- 保留具体的句式模板和技巧
- 按主题分组（如：语气、句式、互动技巧、避坑）
- 用中文
- 只输出指南内容

原始笔记：
{content}"""

        result = subprocess.run(
            [CLAUDE_CLI, "-p", "--model", "haiku"],
            input=prompt, capture_output=True, text=True, timeout=60,
            env=_claude_env()
        )
        if result.stdout and result.stdout.strip():
            consolidated = result.stdout.strip()
            if len(consolidated) > 200:  # Sanity check
                header = f"# 小红书网感指南（自动整合于 {datetime.now().strftime('%Y-%m-%d')}）\n\n"
                with open(STYLE_FILE, "w") as f:
                    f.write(header + consolidated + "\n")
                log(f"Style consolidated: {len(content)} -> {len(consolidated)} chars")
    except Exception as e:
        log(f"maybe_consolidate_style error: {e}")


def post_comment(feed_id, xsec_token, content):
    payload = {"feed_id": feed_id, "xsec_token": xsec_token, "content": content}
    try:
        res = requests.post(f"{API_BASE}/feeds/comment", json=payload, timeout=60)
        if res.status_code == 200 and res.json().get("success"):
            log(f"SUCCESS: Posted note {feed_id}: {content}")
            return True
        log(f"FAIL: root comment API error: {res.status_code} {res.text}")
    except Exception as e:
        log(f"FAIL: Exception posting comment to {feed_id}: {e}")
    return False


def post_reply(feed_id, xsec_token, comment_id, user_id, content):
    payload = {
        "feed_id": feed_id,
        "xsec_token": xsec_token,
        "comment_id": comment_id,
        "user_id": user_id,
        "content": content,
    }
    try:
        res = requests.post(f"{API_BASE}/feeds/comment/reply", json=payload, timeout=60)
        if res.status_code == 200 and res.json().get("success"):
            log(f"SUCCESS: Thread reply to {comment_id}: {content}")
            return True
        log(f"FAIL: thread reply API error on {comment_id}: {res.status_code} {res.text}")
    except Exception as e:
        log(f"FAIL: Exception posting thread reply to {comment_id}: {e}")
    return False


def _extract_comment_fields(item):
    """Extract standard fields from a comment dict."""
    cid = item.get("id") or item.get("commentId")
    user_info = item.get("userInfo") or item.get("user") or {}
    uid = item.get("userId") or user_info.get("userId") or user_info.get("user_id")
    content = item.get("content") or item.get("text") or ""
    nickname = user_info.get("nickname") or user_info.get("nickName") or ""
    return cid, uid, content, nickname


def _get_sub_comments(item):
    """Collect sub-comments from all known key variants."""
    subs = []
    for k in ("subComments", "sub_comments", "replies", "replyComments", "children", "replyList"):
        v = item.get(k)
        if isinstance(v, list):
            subs.extend(v)
    return subs


def iter_reply_targets(comments, bot_uid):
    """Yield comments we should actually reply to — no spam.

    Rules:
    - Top-level comments from others → reply once (they engaged with our post)
    - Sub-comments that come AFTER our bot's reply in a thread → they replied
      back to us, reply again (use root comment_id to keep thread going)
    - Sub-comments between other users (bot never replied in thread) → skip,
      that's their conversation
    - Our own comments → always skip
    """
    seen = set()
    for comment in (comments or []):
        if not isinstance(comment, dict):
            continue

        cid, uid, content, nickname = _extract_comment_fields(comment)
        is_bot = uid and str(uid) == str(bot_uid)
        root_cid = cid  # Remember the top-level comment ID for threading

        # Top-level comment from another user → yield
        if cid and not is_bot and cid not in seen:
            seen.add(cid)
            yield {
                "comment_id": cid, "user_id": uid,
                "content": content, "nickname": nickname,
                "is_reply_to_us": False,
                "root_comment_id": cid,
            }

        # Walk sub-comments in order to find replies to our bot
        subs = _get_sub_comments(comment)
        bot_has_replied = False
        for sub in subs:
            if not isinstance(sub, dict):
                continue
            s_cid, s_uid, s_content, s_nickname = _extract_comment_fields(sub)
            if not s_cid or s_cid in seen:
                continue

            if s_uid and str(s_uid) == str(bot_uid):
                # Our bot replied here — anything after this is potentially
                # a response to us
                bot_has_replied = True
                continue

            seen.add(s_cid)
            if bot_has_replied:
                # This person commented after our reply → they're talking to us
                # Use ROOT comment_id for the API call so reply stays in thread,
                # but track s_cid in state to avoid double-replying
                yield {
                    "comment_id": s_cid, "user_id": s_uid,
                    "content": s_content, "nickname": s_nickname,
                    "is_reply_to_us": True,
                    "root_comment_id": root_cid,
                }
            # else: comment is before our reply or we never replied in this
            # thread — skip (not our conversation to butt into)


def run_automation():
    # ── 限速退避检查 ──
    resume_at = load_rate_limit()
    if resume_at:
        wait_min = int((resume_at - time.time()) / 60)
        log(f"Rate limit active, skipping this tick (resume in ~{wait_min}min)")
        return

    # Wait for MCP to be ready (handles Pi reboot / MCP restart)
    if not wait_for_mcp():
        return

    state = load_state()

    me = get_my_info()
    if me and me.get("is_logged_in"):
        my_uid = my_user_id(me) or BOT_USER_ID
    else:
        log("login/status returned false — proceeding anyway (web_session may still be valid)")
        my_uid = BOT_USER_ID

    # ── PRIORITY 1: 回复自己帖子下的评论 ──
    # 每个 tick 只检查 1 个帖子（轮换），降低请求频率
    log("Priority check: replying to comments on our own posts...")

    known_notes = [
        {
            "feed_id": "698e7f42000000001a02a9a8",
            "xsec_token": "CBHT--x5CO7hglR8czwdwCjsoEa4hDFLmDQxvLfWdzH3E=",
        },
        {
            "feed_id": "698d93e10000000015031f79",
            "xsec_token": "ABs261vBFCERpBA4OjPKKxgD46KGEC1u6mou4KQ37NnIU=",
        },
    ]

    # 轮换：用 tick 计数决定检查哪个帖子，而非每次都查全部
    tick_count = state.get("tick_count", 0)
    state["tick_count"] = tick_count + 1
    note_index = tick_count % len(known_notes)
    notes_to_check = [known_notes[note_index]]

    replies_this_run = 0
    MAX_REPLIES_PER_RUN = 3  # 更保守：每次最多 3 条回复

    for note in notes_to_check:
        if replies_this_run >= MAX_REPLIES_PER_RUN:
            break
        nid = note["feed_id"]
        token = note["xsec_token"]

        parsed, ok = safe_get_note_detail(nid, token, load_all=False)
        comments = parsed.get("comments", [])
        raw = parsed.get("raw", {})

        # 检测限速：优先识别明确的限速信号，避免无意义重试
        if not ok:
            if is_rate_limited_response(raw):
                resume_at = set_rate_limit(backoff_hours=3)
                send_discord_warning(
                    f"[XHS] 触发平台限流(300013/Too many requests)，已退避3小时。"
                )
                state["consecutive_failures"] = 0
                state["next_run_at"] = int(resume_at)
                save_state(state)
                return

            state["consecutive_failures"] = state.get("consecutive_failures", 0) + 1
            log(f"Feed detail empty (consecutive failures: {state['consecutive_failures']})")
            if state["consecutive_failures"] >= 2:
                # 过去是3次才退避，触发太慢；改为2次减少无效请求
                resume_at = set_rate_limit(backoff_hours=3)
                send_discord_warning(
                    "[XHS] 连续2次 feed detail 失败，已自动退避3小时以防继续触发限流。"
                )
                state["consecutive_failures"] = 0
                state["next_run_at"] = int(resume_at)
                save_state(state)
                return
            save_state(state)
            return  # 本次不再请求，等下次 tick

        # 请求成功，重置失败计数
        state["consecutive_failures"] = 0

        for target in iter_reply_targets(comments, my_uid):
            if replies_this_run >= MAX_REPLIES_PER_RUN:
                log(f"Hit reply limit ({MAX_REPLIES_PER_RUN}/run), will continue next tick")
                break
            cid = target.get("comment_id")
            uid = target.get("user_id")
            content = target.get("content", "")
            nickname = target.get("nickname", "")
            is_reply_to_us = target.get("is_reply_to_us", False)
            reply_to_cid = target.get("root_comment_id", cid)
            if not cid or not uid:
                continue

            state_key = f"{nid}:{cid}"
            if state_key in state["replied_comments"]:
                continue

            ctx = "reply-back" if is_reply_to_us else "top-level"
            log(f"New {ctx} comment {cid} by {nickname}: {content}")
            reply_content = generate_contextual_reply(content, nickname, is_reply_to_us)

            if reply_content is None:
                log(f"LLM failed for comment {cid}, skipping (no fallback)")
                send_discord_warning(
                    f"[XHS] LLM生成回复失败，跳过了评论\n"
                    f"用户: {nickname}\n评论: {content[:60]}"
                )
                continue

            fallback_content = f"@{nickname} {reply_content}" if nickname else reply_content

            # 发评论前冷却
            time.sleep(random.randint(MIN_REQUEST_GAP_SEC, MIN_REQUEST_GAP_SEC + 15))

            if post_comment(nid, token, fallback_content):
                state["replied_comments"].append(state_key)
                save_state(state)
                replies_this_run += 1
            else:
                log(f"INTENT_ONLY(failed) {cid}: {reply_content}")
                # 发评论失败也计入失败次数
                state["consecutive_failures"] = state.get("consecutive_failures", 0) + 1
                save_state(state)

    # ── PRIORITY 2: 浏览/评论其他帖子（有随机间隔门控） ──
    now = int(time.time())
    next_run_at = int(state.get("next_run_at", 0) or 0)
    if now < next_run_at:
        wait_sec = next_run_at - now
        log(f"Browse gate: next browse in ~{wait_sec}s (own-post replies still checked)")
        save_state(state)
        return

    # 下次浏览间隔 20-30 分钟（之前是 10-15 分钟，太激进）
    state["next_run_at"] = now + random.randint(1200, 1800)

    # 降低浏览概率：20%（之前 35%）
    if random.random() < 0.20:
        keywords = ["openclaw", "AI agent", "cursor ai", "windsurf"]
        keyword = random.choice(keywords)
        log(f"Browsing keyword: {keyword}")

        # 搜索前冷却
        time.sleep(random.randint(MIN_REQUEST_GAP_SEC, MIN_REQUEST_GAP_SEC + 10))

        feeds = search_notes(keyword)
        feeds = [n for n in feeds if n.get("modelType") == "note"]
        candidates = [n for n in feeds if n.get("id") not in state["commented_notes"]]

        if candidates:
            target = random.choice(candidates[:5])
            feed_id = target.get("id")
            xsec_token = target.get("xsecToken")

            # 请求前冷却
            time.sleep(random.randint(MIN_REQUEST_GAP_SEC, MIN_REQUEST_GAP_SEC + 10))

            parsed, ok = safe_get_note_detail(feed_id, xsec_token)
            detail_data = parsed.get("data", {})
            if ok and detail_data:
                study_top_comments(detail_data)
                content = generate_browse_comment(detail_data)
            else:
                content = None

            if not content:
                log(f"Could not generate browse comment for {feed_id}, skipping")
            else:
                # 发评论前冷却
                time.sleep(random.randint(MIN_REQUEST_GAP_SEC, MIN_REQUEST_GAP_SEC + 15))
                if post_comment(feed_id, xsec_token, content):
                    state["commented_notes"].append(feed_id)
                else:
                    log(f"INTENT_ONLY browse {feed_id}: {content}")

    maybe_consolidate_style()

    save_state(state)


if __name__ == "__main__":
    run_automation()
