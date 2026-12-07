import os
import re
import json
import time
import requests
from datetime import datetime, timezone, timedelta

GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
WHAPI_TOKEN = os.environ.get("WHAPI_TOKEN", "").strip()
CHANNEL_ID = os.environ.get("CHANNEL_ID", "").strip()
CLIST_USERNAME = os.environ.get("CLIST_USERNAME", "").strip()
CLIST_API_KEY = os.environ.get("CLIST_API_KEY", "").strip()
# ঐচ্ছিক: হাতে চালিয়ে টেস্ট করতে চাইলে SLOT=TEACHING_TOPIC / CODING_PROBLEM / CONTEST_NEWS
FORCE_SLOT = os.environ.get("SLOT", "").strip().upper()

HISTORY_FILE = "history.json"
EVENTS_FILE = "events.json"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
WHAPI_URL = "https://gate.whapi.cloud/messages/text"
CF_URL = "https://codeforces.com/api/contest.list"
CLIST_URL = "https://clist.by/api/v4/contest/"
BD_TZ = timezone(timedelta(hours=6))
MAX_POST_LEN = 3500
MAX_CONTESTS = 6
BIG_EVENT_WINDOW_DAYS = 90
UA = {"User-Agent": "Mozilla/5.0 (compatible; CodingChannelBot/1.0)"}

GROQ_MODELS = [
    m.strip()
    for m in os.environ.get(
        "GROQ_MODEL", "openai/gpt-oss-120b,qwen/qwen3.6-27b,openai/gpt-oss-20b"
    ).split(",")
    if m.strip()
]

# CLIST থেকে এই platform গুলোর contest নেওয়া হবে
WANTED_HOSTS = {
    "codeforces.com",
    "atcoder.jp",
    "codechef.com",
    "leetcode.com",
    "topcoder.com",
}
# যেকোনো platform এ এই নামের contest পেলে সেটাও নেওয়া হবে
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


def load_history():
    if not os.path.exists(HISTORY_FILE):
        return []
    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def save_history(topics):
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(topics, f, indent=2, ensure_ascii=False)


# ---------------- Time slot ----------------

def pick_category():
    """BD সময় অনুযায়ী post এর ধরন ঠিক করে।
    সকাল (৮টা)  -> TEACHING_TOPIC
    দুপুর (২টা) -> CODING_PROBLEM
    রাত (৮টা)   -> CONTEST_NEWS
    GitHub Actions কয়েক মিনিট/ঘণ্টা দেরি করতে পারে, তাই সময়ের range ধরা হয়েছে।
    """
    if FORCE_SLOT in ("TEACHING_TOPIC", "CODING_PROBLEM", "CONTEST_NEWS"):
        return FORCE_SLOT
    hour = datetime.now(BD_TZ).hour
    if 5 <= hour < 11:
        return "TEACHING_TOPIC"
    if 11 <= hour < 17:
        return "CODING_PROBLEM"
    return "CONTEST_NEWS"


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
    if not os.path.exists(EVENTS_FILE):
        return []
    try:
        with open(EVENTS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        print(f"{EVENTS_FILE} read error:", e)
        return []

    now = datetime.now(timezone.utc)
    limit = now + timedelta(days=BIG_EVENT_WINDOW_DAYS)
    out = []
    for e in data if isinstance(data, list) else []:
        start = parse_bd(e.get("start"))
        end = parse_bd(e.get("end"))
        name = (e.get("name") or "").strip()
        if not name or not start:
            continue  # তারিখ না থাকলে বাদ
        if (end or start) < now or start > limit:
            continue  # শেষ হয়ে গেছে, বা অনেক দূরে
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

    # duplicate বাদ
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


def build_teaching_prompt(avoid_list):
    return (
        "Write a WhatsApp Channel post that teaches 1 useful competitive-programming "
        "concept or trick (e.g. Two Pointers, Prefix Sum, STL, Binary Search, Bit "
        "Manipulation, Sorting tricks, Greedy). Structure it exactly like this:\n"
        "1) Start with a tiny, relatable problem (2-3 lines) with a small input/output "
        "example, so the reader feels WHY the concept is needed.\n"
        "2) Show the naive approach in one line and why it is slow.\n"
        "3) Teach the concept/trick step by step in simple words.\n"
        "4) Solve the starting problem with a short C++ snippet.\n"
        "5) Finish with the time complexity and one line on when to use it.\n"
        "Keep it under 250 words in total. "
        + CPP_RULES
        + "Use WhatsApp formatting: *bold* (single asterisks) and ``` code blocks. "
        f"Avoid these topics: {avoid_list}. "
        "End with a new line exactly like: TOPIC_NAME: <short name>"
    )


def build_problem_prompt(avoid_list):
    return (
        "Generate 1 short, fun competitive-programming style problem for a WhatsApp Channel. "
        "Include: problem statement, constraints, input/output example, and a concise C++ "
        "solution with a one-line explanation of the idea and its time complexity. "
        + CPP_RULES
        + "Use WhatsApp formatting: *bold* (single asterisks) and ``` code blocks. "
        f"Avoid these topics: {avoid_list}. "
        "End with a new line exactly like: TOPIC_NAME: <short name>"
    )


def main():
    if not (GROQ_API_KEY and WHAPI_TOKEN and CHANNEL_ID):
        die("Missing env vars: GROQ_API_KEY / WHAPI_TOKEN / CHANNEL_ID")

    if not CHANNEL_ID.endswith("@newsletter"):
        print("Warning: CHANNEL_ID usually ends with '@newsletter' for WhatsApp Channels.")

    past_topics = load_history()
    category = pick_category()
    print(f"Slot: {category} (BD time {datetime.now(BD_TZ).strftime('%Y-%m-%d %H:%M')})")

    # Contest_ নামগুলো avoid list এ দরকার নেই
    topic_history = [t for t in past_topics if not str(t).startswith("Contest_")]
    avoid_list = ", ".join(topic_history[-20:]) or "none"

    contest_data = ""
    if category == "CONTEST_NEWS":
        contest_data = format_contests(collect_contests())
        print("Contests found:\n" + (contest_data or "(none)"))
        if not contest_data:
            # রাতে কোনো contest না থাকলে একটা teaching post দেওয়া হবে
            category = "TEACHING_TOPIC"

    if category == "CONTEST_NEWS":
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
        prompt = build_problem_prompt(avoid_list)
        fallback_topic = f"{category}_{len(past_topics) + 1}"
    else:
        prompt = build_teaching_prompt(avoid_list)
        fallback_topic = f"{category}_{len(past_topics) + 1}"

    full_text = ask_groq(prompt)

    post_content, topic_name = extract_topic(full_text, fallback_topic)
    if category == "CONTEST_NEWS":
        topic_name = fallback_topic

    post_content = to_whatsapp_format(post_content)
    if not post_content:
        die("Empty post generated, aborting.")
    if len(post_content) > MAX_POST_LEN:
        post_content = post_content[:MAX_POST_LEN].rstrip() + "..."

    wa_res = send_whatsapp(post_content)
    if wa_res.status_code in (200, 201):
        print("Success!")
        past_topics.append(topic_name)
        save_history(past_topics)
    else:
        die(f"WhatsApp Error ({wa_res.status_code}): {wa_res.text}")


if __name__ == "__main__":
    main()
