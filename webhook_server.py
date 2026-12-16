import os
import re
import time
import threading
import requests
from flask import Flask, request, jsonify

WHAPI_TOKEN = os.environ.get("WHAPI_TOKEN", "").strip()
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "").strip()
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
WHAPI_URL = "https://gate.whapi.cloud/messages/text"
CF_PROBLEMS_URL = "https://codeforces.com/api/problemset.problems"
UA = {"User-Agent": "Mozilla/5.0 (compatible; CodingChannelBot/1.0)"}

GROQ_MODELS = [
    m.strip()
    for m in os.environ.get(
        "GROQ_MODEL", "openai/gpt-oss-120b,qwen/qwen3.6-27b,openai/gpt-oss-20b"
    ).split(",")
    if m.strip()
]

app = Flask(__name__)

# /explain 1920A   বা   /explain 1920/A   (এর নিচে চাইলে problem statement paste করা যায়)
COMMAND_RE = re.compile(r"^/explain\s+(\d{1,5})\s*[/ ]?\s*([A-Za-z]\d?)\b(.*)$", re.S)

HELP_TEXT = (
    "👋 *Coding Bot*\n\n"
    "• `/explain 1920A` : Codeforces problem এর নাম, tag, rating দেখে approach এর hint\n"
    "• সঠিক ব্যাখ্যা + C++ hint চাইলে command এর নিচের লাইনে problem statement paste করুন:\n"
    "`/explain 1920A`\n`<statement>`\n\n"
    "আমি full solution দিই না, শুধু hint আর ধাপে ধাপে ব্যাখ্যা।"
)

_cache = {"t": 0.0, "problems": {}}
_last_call = {}      # sender -> সর্বশেষ request এর সময়
_daily = {}          # (sender, date) -> count
DAILY_LIMIT = 20
COOLDOWN = 15


def get_problem(contest_id, index):
    now = time.time()
    if now - _cache["t"] > 6 * 3600 or not _cache["problems"]:
        try:
            r = requests.get(CF_PROBLEMS_URL, headers=UA, timeout=40)
            data = r.json()
            if data.get("status") == "OK":
                _cache["problems"] = {
                    f"{p['contestId']}{p['index']}": p
                    for p in data["result"]["problems"] if "contestId" in p
                }
                _cache["t"] = now
        except Exception as e:
            print("Codeforces problemset error:", e)
    return _cache["problems"].get(f"{contest_id}{index}")


def ask_groq(prompt):
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}
    for model in GROQ_MODELS:
        try:
            r = requests.post(
                GROQ_URL, headers=headers, timeout=60,
                json={"model": model, "temperature": 0.4,
                      "messages": [{"role": "user", "content": prompt}]},
            )
        except requests.RequestException as e:
            print("Groq error:", e)
            continue
        if r.status_code == 200:
            try:
                text = r.json()["choices"][0]["message"]["content"].strip()
                if text:
                    return text
            except (KeyError, IndexError, ValueError):
                pass
        elif r.status_code not in (400, 403, 404):
            print("Groq status", r.status_code, r.text[:200])
            break
    return None


def to_whatsapp_format(text):
    text = re.sub(r"```[a-zA-Z+]*\n", "```\n", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"*\1*", text)
    text = re.sub(r"^#{1,6}\s*(.+)$", r"*\1*", text, flags=re.MULTILINE)
    return text.strip()


def reply(chat_id, text):
    try:
        requests.post(
            WHAPI_URL, timeout=30,
            headers={"Authorization": f"Bearer {WHAPI_TOKEN}", "Content-Type": "application/json"},
            json={"to": chat_id, "body": text[:3500]},
        )
    except requests.RequestException as e:
        print("Whapi reply error:", e)


def build_prompt(contest_id, index, problem, statement):
    name = problem["name"] if problem else "(unknown)"
    tags = ", ".join(problem.get("tags", [])) if problem else "unknown"
    rating = problem.get("rating", "unknown") if problem else "unknown"
    base = (
        f"Codeforces problem {contest_id}{index}: {name}. Rating: {rating}. Tags: {tags}.\n"
    )
    rules = (
        "Reply in simple Bangla mixed with English technical terms, for a WhatsApp chat. "
        "Use WhatsApp formatting (*bold*, ``` for code), under 220 words. "
        "Do NOT give a complete solution; give hints and a small C++ snippet of only the key trick. "
    )
    if statement:
        return (
            base + f"Problem statement written by the user:\n{statement}\n\n" + rules
            + "Structure: 1) what the problem asks in simple words, 2) key observation hint, "
            "3) approach outline with complexity, 4) a short C++ hint snippet."
        )
    return (
        base + "You do NOT have the problem statement, so do not pretend to know it and do not "
        "describe specific input/output. Using only the name, rating and tags, explain what "
        "kind of approach usually works for such problems, with 2-3 progressive hints. "
        "End by telling the user to paste the statement under the command for an exact explanation.\n"
        + rules
    )


def handle(chat_id, sender, body):
    if body.lower() in ("/help", "/start", "help", "hi", "hello"):
        reply(chat_id, HELP_TEXT)
        return
    m = COMMAND_RE.match(body)
    if not m:
        reply(chat_id, HELP_TEXT)
        return

    now = time.time()
    if now - _last_call.get(sender, 0) < COOLDOWN:
        reply(chat_id, "⏳ একটু অপেক্ষা করে আবার চেষ্টা করুন।")
        return
    day_key = (sender, time.strftime("%Y-%m-%d"))
    if _daily.get(day_key, 0) >= DAILY_LIMIT:
        reply(chat_id, "আজকের limit শেষ। কাল আবার চেষ্টা করুন।")
        return
    _last_call[sender] = now
    _daily[day_key] = _daily.get(day_key, 0) + 1

    contest_id, index, rest = m.group(1), m.group(2).upper(), m.group(3).strip()
    statement = rest if len(rest) >= 60 else ""
    problem = get_problem(contest_id, index)
    if not problem and not statement:
        reply(chat_id, f"{contest_id}{index} নামে problem পাইনি। ID ঠিক আছে কিনা দেখুন, "
                       "অথবা command এর নিচে statement paste করুন।")
        return

    answer = ask_groq(build_prompt(contest_id, index, problem, statement))
    if not answer:
        reply(chat_id, "এখন উত্তর বানাতে পারছি না, একটু পরে আবার চেষ্টা করুন।")
        return
    reply(chat_id, to_whatsapp_format(answer))


@app.get("/")
def health():
    return "ok"


@app.post("/webhook/<secret>")
def webhook(secret):
    if not WEBHOOK_SECRET:
        return "WEBHOOK_SECRET not configured", 503
    if secret != WEBHOOK_SECRET:
        return "forbidden", 403
    data = request.get_json(silent=True) or {}
    for m in data.get("messages", []):
        if m.get("from_me") or m.get("type") != "text":
            continue
        chat_id = m.get("chat_id") or ""
        if not chat_id.endswith("@s.whatsapp.net"):   # শুধু ব্যক্তিগত chat, group/channel না
            continue
        body = ((m.get("text") or {}).get("body") or "").strip()
        if not body:
            continue
        sender = m.get("from") or chat_id
        threading.Thread(target=handle, args=(chat_id, sender, body), daemon=True).start()
    return jsonify(ok=True)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
