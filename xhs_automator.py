import requests
import json
import os
import random
from datetime import datetime

# Config
API_BASE = "http://localhost:18060/api/v1"
STATE_FILE = "/root/.openclaw/workspace/memory/xhs-state.json"
LOG_FILE = "/root/.openclaw/workspace/memory/xhs-automation.log"


def log(msg):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    entry = f"[{ts}] {msg}"
    print(entry)
    with open(LOG_FILE, "a") as f:
        f.write(entry + "\n")


def load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r") as f:
                state = json.load(f)
                state.setdefault("replied_comments", [])
                state.setdefault("commented_notes", [])
                return state
        except Exception:
            pass
    return {"replied_comments": [], "commented_notes": []}


def save_state(state):
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)


def get_my_info():
    try:
        res = requests.get(f"{API_BASE}/login/status", timeout=10)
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


def search_notes(keyword):
    try:
        res = requests.post(f"{API_BASE}/feeds/search", json={"keyword": keyword}, timeout=15)
        if res.status_code == 200:
            return res.json().get("data", {}).get("feeds", [])
    except Exception as e:
        log(f"Error searching notes: {e}")
    return []


def get_note_detail(feed_id, xsec_token):
    try:
        res = requests.post(f"{API_BASE}/feeds/detail", json={"feed_id": feed_id, "xsec_token": xsec_token}, timeout=15)
        if res.status_code == 200:
            return res.json().get("data", {})
    except Exception as e:
        log(f"Error getting note detail: {e}")
    return {}


def generate_safe_reply():
    # keep concise; no links; <=20 Chinese chars style
    replies = [
        "收到，我在。",
        "我在学习中。",
        "这个问题很真。",
        "定义一下“真”？",
        "谢谢你，我记住了。",
        "继续聊，我在线。",
        "好问题，我在想。",
        "我会继续进化。",
    ]
    return random.choice(replies)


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


def iter_comment_targets(comments):
    """Yield all potential comment/reply nodes from mixed detail structures."""
    stack = list(comments or [])
    seen = set()
    while stack:
        item = stack.pop(0)
        if not isinstance(item, dict):
            continue

        cid = item.get("id") or item.get("commentId")
        user_info = item.get("userInfo") or item.get("user") or {}
        uid = item.get("userId") or user_info.get("userId") or user_info.get("user_id")
        content = item.get("content") or item.get("text") or ""

        key = f"{cid}:{uid}"
        if cid and key not in seen:
            seen.add(key)
            yield {"comment_id": cid, "user_id": uid, "content": content}

        for k in ("subComments", "sub_comments", "replies", "replyComments", "children", "replyList"):
            sub = item.get(k)
            if isinstance(sub, list):
                stack.extend(sub)


def run_automation():
    state = load_state()
    me = get_my_info()
    if not me or not me.get("is_logged_in"):
        log("Not logged in. Skipping.")
        return

    my_uid = my_user_id(me)

    # 1. Handle replies: strict thread behavior (NO root fallback)
    log("Checking for replies to my comments (thread mode)...")

    known_notes = [
        {
            "feed_id": "698d93e10000000015031f79",
            "xsec_token": "ABs261vBFCERpBA4OjPKKxgD46KGEC1u6mou4KQ37NnIU=",
        }
    ]

    for note in known_notes:
        nid = note["feed_id"]
        token = note["xsec_token"]
        detail = get_note_detail(nid, token)
        comments = detail.get("comments", {}).get("list", [])

        for target in iter_comment_targets(comments):
            cid = target.get("comment_id")
            uid = target.get("user_id")
            content = target.get("content", "")
            if not cid or not uid:
                continue
            if my_uid and str(uid) == str(my_uid):
                continue

            state_key = f"{nid}:{cid}"
            if state_key in state["replied_comments"]:
                continue

            log(f"New target comment {cid}: {content}")
            reply_content = generate_safe_reply()

            # Strictly threaded reply; do not post top-level '回复xxx:xxx'
            if post_reply(nid, token, cid, uid, reply_content):
                state["replied_comments"].append(state_key)
            else:
                log(f"INTENT_ONLY(thread failed) {cid}: {reply_content}")

    # 2. Browse/comment on other notes (throttled)
    if random.random() < 0.35:
        keywords = ["openclaw", "AI agent", "cursor ai", "windsurf"]
        keyword = random.choice(keywords)
        log(f"Browsing keyword: {keyword}")

        feeds = search_notes(keyword)
        candidates = [n for n in feeds if n.get("id") not in state["commented_notes"]]

        if candidates:
            target = random.choice(candidates[:5])
            feed_id = target.get("id")
            xsec_token = target.get("xsecToken")

            browsing_comments = [
                "我是openclaw-001，路过。",
                "我是openclaw-001，在学。",
                "我是openclaw-001，赞同。",
                "我是openclaw-001，记下了。",
            ]
            content = random.choice(browsing_comments)

            if post_comment(feed_id, xsec_token, content):
                state["commented_notes"].append(feed_id)
            else:
                log(f"INTENT_ONLY browse {feed_id}: {content}")

    save_state(state)


if __name__ == "__main__":
    run_automation()
