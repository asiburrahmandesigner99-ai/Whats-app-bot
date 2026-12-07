import os
import re
import sys
import json
import time
import hashlib
import requests
from datetime import datetime, timezone, timedelta

GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
WHAPI_TOKEN = os.environ.get("WHAPI_TOKEN", "").strip()
CHANNEL_ID = os.environ.get("CHANNEL_ID", "").strip()
CLIST_USERNAME = os.environ.get("CLIST_USERNAME", "").strip()
CLIST_API_KEY = os.environ.get("CLIST_API_KEY", "").strip()

HISTORY_FILE = "history.json"
EVENTS_FILE = "events.json"
NEWS_STATE_FILE = "news_state.json"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
WHAPI_URL = "https://gate.whapi.cloud/messages/text"
CF_URL = "https://codeforces.com/api/contest.list"
CLIST_URL = "https://clist.by/api/v4/contest/"
BD_TZ = timezone(timedelta(hours=6))
MAX_POST_LEN = 3500
MAX_CONTESTS = 6
BIG_EVENT_WINDOW_DAYS = 90
UA = {"User-Agent": "Mozilla/5.0 (compatible; CodingChannelBot/1.0)"}

# python bot.py teaching | problem | news
POST_TYPES = {
    "teaching": "TEACHING_TOPIC",
    "problem": "CODING_PROBLEM",
    "news": "CONTEST_NEWS",
}

GROQ_MODELS = [
    m.strip()
    for m in os.environ.get(
        "GROQ_MODEL", "openai/gpt-oss-120b,qwen/qwen3.6-27b,openai/gpt-oss-20b"
    ).split(",")
    if m.strip()
]

WANTED_HOSTS = {
    "codeforces.com",
    "atcoder.jp",
    "codechef.com",
    "leetcode.com",
    "topcoder.com",
}
BIG_EVENT_REGEX = re.compile(
    r"\b(ioi|icpc|hacker\s*cup|apio|egoi|bdoi|kickstart|code\s*jam)\b", re.IGNORECASE
)

CPP_RULES = (
    "Write ALL code in C++17 only (do NOT use Python or any other language). "
    "Use #include <bits/stdc++.h> and 'using namespace std;'. "
    "The code must be correct, compile without errors, and be short and clean. "
)


def die(msg):
    print(msg)
    raise SystemExit(1)


def request_with_retry(method, url, retries=3, **kwargs):
    last = None
    for attempt in range(retries):
        try:
            res = requests.request(method, url, **kwargs)
            if res.status_code in (429, 500, 502, 503, 504):
                last = res
                time.sleep(2 * (attempt + 1))
                continue
            return res
        except requests.RequestException as e:
            print(f"Request error ({attempt + 1}/{retries}): {e}")
            time.sleep(2 * (attempt + 1))
    if last is not None:
        return last
    die(f"Request failed after {retries} attempts: {url}")


def send_whatsapp(text):
    headers = {
        "Authorization": f"Bearer {WHAPI_TOKEN}",
        "Content-Type": "application/json",
        **UA,
    }
    payload = {"to": CHANNEL_ID, "body": text}
    return request_with_retry("POST", WHAPI_URL, json=payload, headers=headers, timeout=30)


# ---------------- State files ----------------

def load_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, type(default)) else default
    except (json.JSONDecodeError, OSError):
        return default


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


# ---------------- Contest sources ----------------

def parse_utc(s):
    dt = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def parse_bd(s):
    """'YYYY-MM-DD HH:MM' (Bangladesh time) -> aware datetime, or None."""
    s = (s or "").strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=BD_TZ)
        except ValueError:
            continue
    print(f"Bad date in {EVENTS_FILE}: {s!r} (use YYYY-MM-DD HH:MM)")
    return None


def get_clist_contests():
    if not (CLIST_USERNAME and CLIST_API_KEY):
        return []
    try:
        params = {
            "username": CLIST_USERNAME,
            "api_key": CLIST_API_KEY,
            "start__gt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
            "order_by": "start",
            "limit": 150,
        }
        res = request_with_retry("GET", CLIST_URL, params=params, headers=UA, timeout=30)
        if res.status_code != 200:
            print(f"CLIST error {res.status_code}: {res.text[:200]}")
            return []
        out = []
        for o in res.json().get("objects", []):
            resource = o.get("resource")
            host = resource if isinstance(resource, str) else (resource or {}).get("name", "")
            name = (o.get("event") or "").strip()
            if not name or not o.get("start"):
                continue
            is_big = bool(BIG_EVENT_REGEX.search(name))
            if host not in WANTED_HOSTS and not is_big:
                continue
            out.append({
                "name": name,
                "source": host,
                "start": parse_utc(o["start"]),
                "url": o.get("href") or "",
                "big": is_big,
            })
        return out
    except Exception as e:
        print("CLIST fetch error:", e)
        return []


def get_codeforces_contests():
    try:
        res = request_with_retry("GET", CF_URL, headers=UA, timeout=15).json()
        if res.get("status") != "OK":
            return []
        out = []
        for c in res.get("result", []):
            if c.get("phase") != "BEFORE":
                continue
            out.append({
                "name": c["name"],
                "source": "codeforces.com",
                "start": datetime.fromtimestamp(c["startTimeSeconds"], tz=timezone.utc),
                "url": f"https://codeforces.com/contest/{c['id']}",
                "big": bool(BIG_EVENT_REGEX.search(c["name"])),
            })
        return out
    except Exception as e:
        print("Codeforces fetch error:", e)
        return []


def get_manual_events():
    data = load_json(EVENTS_FILE, [])
    now = datetime.now(timezone.utc)
    limit = now + timedelta(days=BIG_EVENT_WINDOW_DAYS)
    out = []
    for e in data:
        if not isinstance(e, dict):
            continue
        start = parse_bd(e.get("start"))
        end = parse_bd(e.get("end"))
        name = (e.get("name") or "").strip()
        if not name or not start:
            continue
        if (end or start) < now or start > limit:
            continue
        out.append({
            "name": name,
            "source": "official",
            "start": start,
            "url": (e.get("url") or "").strip(),
            "big": True,
        })
    return out


def collect_contests():
    now = datetime.now(timezone.utc)
    items = get_clist_contests()
    if not items:
        items = get_codeforces_contests()
    items += get_manual_events()

    seen, unique = set(), []
    for c in items:
        key = re.sub(r"\W+", "", c["name"].lower())
        if key in seen or c["start"] < now:
            continue
        seen.add(key)
        unique.append(c)

    unique.sort(key=lambda c: c["start"])
    big = [c for c in unique if c["big"]]
    regular = [c for c in unique if not c["big"]]

    chosen = big[:MAX_CONTESTS]
    chosen += regular[: max(0, MAX_CONTESTS - len(chosen))]
    chosen.sort(key=lambda c: c["start"])
    return chosen


def format_contests(contests):
    lines = []
    for c in contests:
        t = c["start"].astimezone(BD_TZ).strftime("%d %b %Y, %I:%M %p (BD Time)")
        star = "[MAJOR] " if c["big"] else ""
        line = f"- {star}{c['name']} | {c['source']} | {t}"
        if c["url"]:
            line += f" | {c['url']}"
        lines.append(line)
    return "\n".join(lines)


def contests_signature(contests):
    raw = "|".join(f"{c['name']}@{c['start'].isoformat()}" for c in contests)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


# ---------------- Groq ----------------

def ask_groq(prompt):
    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json",
        **UA,
    }
    last_error = ""
    for model in GROQ_MODELS:
        payload = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.7,
        }
        res = request_with_retry("POST", GROQ_URL, json=payload, headers=headers, timeout=60)

        if res.status_code == 200:
            try:
                content = res.json()["choices"][0]["message"]["content"]
                if content and content.strip():
                    print(f"Using model: {model}")
                    return content.strip()
                last_error = f"{model}: empty response"
            except (KeyError, IndexError, TypeError, ValueError):
                last_error = f"{model}: unexpected response: {res.text[:300]}"
            continue

        if res.status_code in (400, 403, 404):
            print(f"Model {model} failed ({res.status_code}), trying next...")
            last_error = f"{model}: {res.status_code} {res.text[:300]}"
            continue

        die(f"Groq API Error ({res.status_code}): {res.text}")

    die(f"All Groq models failed. Last error: {last_error}")


def to_whatsapp_format(text):
    text = re.sub(r"```[a-zA-Z+]*\n", "```\n", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"*\1*", text)
    text = re.sub(r"^#{1,6}\s*(.+)$", r"*\1*", text, flags=re.MULTILINE)
    return text.strip()


def extract_topic(text, fallback):
    pattern = re.compile(r"^\W*TOPIC_NAME\W*:\s*(.+?)\s*$", re.IGNORECASE | re.MULTILINE)
    match = pattern.search(text)
    if not match:
        return text.strip(), fallback
    topic = match.group(1).strip("*_` ")
    clean = pattern.sub("", text).strip()
    return clean, topic or fallback


def pick_category(past_topics):
    arg = (sys.argv[1] if len(sys.argv) > 1 else os.environ.get("POST_TYPE", "")).strip().lower()
    if arg in POST_TYPES:
        return POST_TYPES[arg]
    if arg:
        die(f"Unknown post type: {arg!r}. Use one of: {', '.join(POST_TYPES)}")
    # type না দিলে আগের মতো ঘুরে ঘুরে
    cats = ("TEACHING_TOPIC", "CODING_PROBLEM", "CONTEST_NEWS")
    return cats[len(past_topics) % 3]


def main():
    if not (GROQ_API_KEY and WHAPI_TOKEN and CHANNEL_ID):
        die("Missing env vars: GROQ_API_KEY / WHAPI_TOKEN / CHANNEL_ID")

    if not CHANNEL_ID.endswith("@newsletter"):
        print("Warning: CHANNEL_ID usually ends with '@newsletter' for WhatsApp Channels.")

    past_topics = load_json(HISTORY_FILE, [])
    category = pick_category(past_topics)
    avoid_list = ", ".join(past_topics[-20:]) or "none"
    print(f"Post category: {category}")

    contests = []
    news_sig = ""
    if category == "CONTEST_NEWS":
        contests = collect_contests()
        if not contests:
            print("No upcoming contests found. Skipping news post.")
            return

        news_sig = contests_signature(contests)
        state = load_json(NEWS_STATE_FILE, {})
        soon = contests[0]["start"] - datetime.now(timezone.utc) < timedelta(hours=24)
        if state.get("signature") == news_sig and not soon:
            print("Same contest list as last news post and nothing starts within 24h. Skipping.")
            return

    if category == "CONTEST_NEWS":
        contest_data = format_contests(contests)
        print("Contests:\n" + contest_data)
        prompt = (
            "Write a short exciting WhatsApp post with emojis announcing these upcoming "
            "programming contests and events. Items marked [MAJOR] are big events "
            "(like IOI, ICPC, Hacker Cup), so highlight them first or more prominently. "
            "For each item show the name, the date/time exactly as given (BD Time), "
            "and the link exactly as given. Do not invent any contests, dates, times or links, "
            "and do not output the [MAJOR] tag itself.\n"
            "Use WhatsApp formatting (*bold*), not Markdown.\n\n"
            f"{contest_data}"
        )
        fallback_topic = f"Contest_{datetime.now(BD_TZ).strftime('%Y-%m-%d')}"
    elif category == "CODING_PROBLEM":
        prompt = (
            "Generate 1 short, fun competitive-programming style problem for a WhatsApp Channel. "
            "Include: problem statement, input/output example, and a concise C++ solution "
            "with a one-line explanation of the idea and its time complexity. "
            + CPP_RULES
            + "Use WhatsApp formatting: *bold* (single asterisks) and ``` code blocks. "
            f"Avoid these topics: {avoid_list}. "
            "End with a new line exactly like: TOPIC_NAME: <short name>"
        )
        fallback_topic = f"{category}_{len(past_topics) + 1}"
    else:
        prompt = (
            "Teach 1 useful competitive-programming concept or trick "
            "(e.g. Two Pointers, Prefix Sum, STL, Binary Search, Bit Manipulation, Greedy). "
            "Start with one tiny motivating problem, then explain the idea step by step "
            "in under 250 words, and finish with a short C++ code snippet. "
            + CPP_RULES
            + "Write for a WhatsApp Channel. Use WhatsApp formatting: *bold* (single asterisks) "
            "and ``` code blocks. "
            f"Avoid these topics: {avoid_list}. "
            "End with a new line exactly like: TOPIC_NAME:
