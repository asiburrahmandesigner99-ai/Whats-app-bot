import os
import re
import json
import time
import requests
from datetime import datetime, timezone, timedelta

GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
WHAPI_TOKEN = os.environ.get("WHAPI_TOKEN", "").strip()
CHANNEL_ID = os.environ.get("CHANNEL_ID", "").strip()

HISTORY_FILE = "history.json"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
WHAPI_URL = "https://gate.whapi.cloud/messages/text"
CF_URL = "https://codeforces.com/api/contest.list"
BD_TZ = timezone(timedelta(hours=6))
MAX_POST_LEN = 3500
UA = {"User-Agent": "Mozilla/5.0 (compatible; CodingChannelBot/1.0)"}

# একাধিক model comma দিয়ে দেওয়া যায়; একটা fail করলে পরেরটা চেষ্টা করবে
GROQ_MODELS = [
    m.strip()
    for m in os.environ.get(
        "GROQ_MODEL", "openai/gpt-oss-120b,qwen/qwen3.6-27b,openai/gpt-oss-20b"
    ).split(",")
    if m.strip()
]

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


def get_upcoming_contests(limit=3):
    try:
        res = request_with_retry("GET", CF_URL, headers=UA, timeout=15).json()
        if res.get("status") != "OK":
            return ""
        upcoming = [c for c in res.get("result", []) if c.get("phase") == "BEFORE"]
        upcoming.sort(key=lambda c: c["startTimeSeconds"])
        lines = []
        for c in upcoming[:limit]:
            dt = datetime.fromtimestamp(c["startTimeSeconds"], tz=BD_TZ)
            t_str = dt.strftime("%d %b %Y, %I:%M %p (BD Time)")
            lines.append(f"- {c['name']} ({t_str})")
        return "\n".join(lines)
    except Exception as e:
        print("Codeforces fetch error:", e)
        return ""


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

        # model নেই / access নেই হলে পরের model চেষ্টা করবে
        if res.status_code in (400, 403, 404):
            print(f"Model {model} failed ({res.status_code}), trying next...")
            last_error = f"{model}: {res.status_code} {res.text[:300]}"
            continue

        die(f"Groq API Error ({res.status_code}): {res.text}")

    die(f"All Groq models failed. Last error: {last_error}")


def to_whatsapp_format(text):
    # ```cpp -> ``` (WhatsApp language tag support করে না)
    text = re.sub(r"```[a-zA-Z+]*\n", "```\n", text)
    # Markdown **bold** -> WhatsApp *bold*
    text = re.sub(r"\*\*(.+?)\*\*", r"*\1*", text)
    # Markdown headings (# Title) -> *Title*
    text = re.sub(r"^#{1,6}\s*(.+)$", r"*\1*", text, flags=re.MULTILINE)
    return text.strip()


def extract_topic(text, fallback):
    """Returns (clean_post, topic_name)."""
    pattern = re.compile(r"^\W*TOPIC_NAME\W*:\s*(.+?)\s*$", re.IGNORECASE | re.MULTILINE)
    match = pattern.search(text)
    if not match:
        return text.strip(), fallback
    topic = match.group(1).strip("*_` ")
    clean = pattern.sub("", text).strip()
    return clean, topic or fallback


def main():
    if not (GROQ_API_KEY and WHAPI_TOKEN and CHANNEL_ID):
        die("Missing env vars: GROQ_API_KEY / WHAPI_TOKEN / CHANNEL_ID")

    if not CHANNEL_ID.endswith("@newsletter"):
        print("Warning: CHANNEL_ID usually ends with '@newsletter' for WhatsApp Channels.")

    past_topics = load_history()
    categories = ("CODING_PROBLEM", "TEACHING_TOPIC", "CONTEST_NEWS")
    category = categories[len(past_topics) % 3]
    avoid_list = ", ".join(past_topics[-20:]) or "none"

    contest_data = ""
    if category == "CONTEST_NEWS":
        contest_data = get_upcoming_contests()
        if not contest_data:
            category = "TEACHING_TOPIC"

    if category == "CONTEST_NEWS":
        prompt = (
            "Write a short exciting WhatsApp post with emojis about these upcoming "
            f"Codeforces contests:\n{contest_data}\n"
            "Use WhatsApp formatting (*bold*), not Markdown. Do not invent any contests or times."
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
            "(e.g. Two Pointers, Prefix Sum, STL, Binary Search, Bit Manipulation) "
            "in under 200 words with a short C++ code snippet for WhatsApp. "
            + CPP_RULES
            + "Use WhatsApp formatting: *bold* (single asterisks) and ``` code blocks. "
            f"Avoid these topics: {avoid_list}. "
            "End with a new line exactly like: TOPIC_NAME: <short name>"
        )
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
