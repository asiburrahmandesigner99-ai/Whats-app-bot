import os
import json
import requests
from datetime import datetime, timezone, timedelta

GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
WHAPI_TOKEN = os.environ.get("WHAPI_TOKEN", "").strip()
CHANNEL_ID = os.environ.get("CHANNEL_ID", "").strip()

def send_whatsapp(text):
    url = "https://" + "gate.whapi.cloud" + "/messages/text"
    headers = {
        "Authorization": "Bearer " + WHAPI_TOKEN,
        "Content-Type": "application/json"
    }
    payload = {"to": CHANNEL_ID, "body": text}
    return requests.post(url, json=payload, headers=headers)

# ইতিহাস পড়া
history_file = "history.json"
past_topics = []
if os.path.exists(history_file):
    with open(history_file, "r", encoding="utf-8") as f:
        past_topics = json.load(f)

categories = ["CODING_PROBLEM", "TEACHING_TOPIC", "CONTEST_NEWS"]
current_category = categories[len(past_topics) % len(categories)]

if current_category == "CONTEST_NEWS":
    try:
        cf_url = "https://" + "codeforces.com" + "/api/contest.list"
        res = requests.get(cf_url, timeout=10).json()
        upcoming = []
        bd_tz = timezone(timedelta(hours=6))
        for c in res.get("result", []):
            if c.get("phase") == "BEFORE":
                dt = datetime.fromtimestamp(c["startTimeSeconds"], tz=bd_tz)
                t_str = dt.strftime("%d %b %Y, %I:%M %p (BD Time)")
                upcoming.append(f"- {c['name']} ({t_str})")
        contest_data = "\n".join(reversed(upcoming[-3:]))
    except Exception:
        contest_data = ""
    if not contest_data:
        current_category = "TEACHING_TOPIC"

if current_category == "CONTEST_NEWS":
    prompt = f"Write a short exciting WhatsApp post with emojis about these upcoming Codeforces contests:\n{contest_data}\nEnd with a new line: TOPIC_NAME: Contest_{datetime.now().strftime('%Y-%m-%d')}"
elif current_category == "CODING_PROBLEM":
    prompt = f"Generate 1 short, fun coding problem (Python/C++) with input/output example and concise solution for a WhatsApp Channel. Format with *bold* and ```code```. Avoid: {', '.join(past_topics[-20:])}. End with a new line: TOPIC_NAME: <short name>"
else:
    prompt = f"Teach 1 useful programming concept or trick (e.g. Two Pointers, Prefix Sum, STL) in under 200 words with a short code snippet for WhatsApp. Format with *bold* and ```code```. Avoid: {', '.join(past_topics[-20:])}. End with a new line: TOPIC_NAME: <short name>"

# Groq AI কল করা
groq_url = "https://" + "https://groq.com" + "/openai/v1/chat/completions"
groq_headers = {
    "Authorization": "Bearer " + GROQ_API_KEY,
    "Content-Type": "application/json"
}
groq_payload = {
    "model": "llama-3.3-70b-versatile",
    "messages": [{"role": "user", "content": prompt}],
    "temperature": 0.7
}

ai_res = requests.post(groq_url, json=groq_payload, headers=groq_headers)

if ai_res.status_code != 200:
    # এরর হলে সেটি হোয়াটসঅ্যাপে পাঠাবে যাতে আপনি দেখতে পান
    send_whatsapp(f"⚠️ Groq API Error ({ai_res.status_code}):\n{ai_res.text}")
    exit(1)

data = ai_res.json()
full_text = data["choices"][0]["message"]["content"].strip()

lines = full_text.split("\n")
topic_name = f"{current_category}_{len(past_topics)+1}"
if lines[-1].startswith("TOPIC_NAME:"):
    topic_name = lines[-1].replace("TOPIC_NAME:", "").strip()
    post_content = "\n".join(lines[:-1]).strip()
else:
    post_content = full_text

wa_res = send_whatsapp(post_content)
if wa_res.status_code in (200, 201):
    print("Success!")
    past_topics.append(topic_name)
    with open(history_file, "w", encoding="utf-8") as f:
        json.dump(past_topics, f, indent=2)
else:
    print("WhatsApp Error:", wa_res.text)
    exit(1)
