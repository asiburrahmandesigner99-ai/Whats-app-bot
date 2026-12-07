import os
import json
import requests
from datetime import datetime, timezone, timedelta

# ১. সিক্রেট কী লোড করা
GROQ_API_KEY = os.environ["GROQ_API_KEY"]
WHAPI_TOKEN = os.environ["WHAPI_TOKEN"]
CHANNEL_ID = os.environ["CHANNEL_ID"]

# ২. আগের পোস্টের ইতিহাস পড়া
history_file = "history.json"
if os.path.exists(history_file):
    with open(history_file, "r", encoding="utf-8") as f:
        past_topics = json.load(f)
else:
    past_topics = []

# ৩. পোস্টের ক্যাটাগরি রোটেশন
categories = ["CODING_PROBLEM", "TEACHING_TOPIC", "CONTEST_NEWS"]
current_category = categories[len(past_topics) % len(categories)]

# ৪. Codeforces থেকে আসন্ন লাইভ কনটেস্টের আসল তথ্য আনা
def get_upcoming_contests():
    try:
        cf_api = "".join(["https://", "codeforces.com", "/api/contest.list"])
        res = requests.get(cf_api, timeout=10)
        data = res.json()
        if data["status"] == "OK":
            upcoming = []
            bd_tz = timezone(timedelta(hours=6))
            for c in data["result"]:
                if c["phase"] == "BEFORE":
                    start_dt = datetime.fromtimestamp(c["startTimeSeconds"], tz=bd_tz)
                    formatted_time = start_dt.strftime("%d %b %Y, %I:%M %p (BD Time)")
                    duration_hrs = round(c["durationSeconds"] / 3600, 1)
                    upcoming.append(f"- {c['name']} | Time: {formatted_time} | Duration: {duration_hrs} hrs")
            return "\n".join(reversed(upcoming[-3:]))
    except Exception as e:
        print("Contest fetch error:", e)
    return ""

# ৫. ক্যাটাগরি অনুযায়ী AI প্রম্পট তৈরি করা
if current_category == "CONTEST_NEWS":
    contest_data = get_upcoming_contests()
    if contest_data:
        cf_link = "".join(["https://", "codeforces.com", "/contests"])
        prompt = f"""
You are a Competitive Programming mentor managing a WhatsApp Channel.
Here is the real-time data of upcoming Codeforces contests:
{contest_data}

Write an exciting, clean WhatsApp announcement post about these upcoming contests so students don't miss them.
Include:
1. Eye-catching Headline with 🏆/🚀 emojis
2. List of the contests with their exact Bangladesh Time & Duration
3. A short 1-line motivation/preparation tip for competitive programmers
4. Direct link: {cf_link}

Format cleanly for WhatsApp (use *bold* for headings, no markdown # headers).
At the very end, on a new line, write ONLY: TOPIC_NAME: Contest Update {datetime.now().strftime('%Y-%m-%d')}
"""
    else:
        current_category = "TEACHING_TOPIC"

if current_category == "CODING_PROBLEM":
    prompt = f"""
You are a coding mentor for a WhatsApp Channel (audience: students & competitive programmers).
Generate 1 unique, engaging coding/algorithmic problem (C++, Python, or logic-based).
Do NOT repeat any of these previous topics: {', '.join(past_topics[-30:])}

Format cleanly for WhatsApp (use *bold* for headings, ``` for code blocks, and relevant emojis). Do NOT use # for headings.
Include:
1. 🧩 *Problem Title & Difficulty* (Easy/Medium)
2. 📝 *Problem Statement* (Short, clear, and fun)
3. 💡 *Example Input & Output*
4. 🔍 *Hint* (1 line)
5. ✅ *Clean Solution* (in Python or C++, concise)

At the very end, on a new line, write ONLY: TOPIC_NAME: <short problem name>
"""

elif current_category == "TEACHING_TOPIC":
    prompt = f"""
You are a programming teacher for a WhatsApp Channel. Teach 1 useful programming concept, data structure, algorithm trick, or coding best practice (e.g., Two Pointers, Prefix Sum, Time Complexity, Git tricks, Bit Manipulation, Python/C++ STL shortcuts).
Do NOT repeat any of these previous topics: {', '.join(past_topics[-30:])}

Format cleanly for WhatsApp (use *bold* for headings, ``` for code snippets, and emojis). Keep it easy to understand, concise (under 250 words), and practical. Do NOT use # for headings.
Include:
1. 📚 *Today's Coding Concept: <Topic Name>*
2. 🤔 *What is it & Why use it?* (Simple explanation)
3. 💻 *Quick Code Example*
4. ⚡ *Pro Tip*

At the very end, on a new line, write ONLY: TOPIC_NAME: <short concept name>
"""

# ৬. Groq AI দিয়ে পোস্ট জেনারেট করা
groq_url = "".join(["https://", "https://groq.com", "/openai/v1/chat/completions"])
groq_headers = {
    "Authorization": f"Bearer {GROQ_API_KEY}",
    "Content-Type": "application/json"
}
groq_payload = {
    "model": "llama-3.3-70b-versatile",
    "messages": [{"role": "user", "content": prompt}],
    "temperature": 0.7
}

ai_res = requests.post(groq_url, json=groq_payload, headers=groq_headers)
if ai_res.status_code != 200:
    print("Groq API Error:", ai_res.text)
    exit(1)

full_text = ai_res.json()["choices"][0]["message"]["content"].strip()

# টপিকের নাম আলাদা করা
lines = full_text.split("\n")
topic_name = f"{current_category}_{len(past_topics)+1}"
if lines[-1].startswith("TOPIC_NAME:"):
    topic_name = lines[-1].replace("TOPIC_NAME:", "").strip()
    post_content = "\n".join(lines[:-1]).strip()
else:
    post_content = full_text

# ৭. WhatsApp Channel-এ পোস্ট পাঠানো
whapi_url = "".join(["https://", "gate.whapi.cloud", "/messages/text"])
whapi_headers = {
    "Authorization": f"Bearer {WHAPI_TOKEN}",
    "Content-Type": "application/json"
}
whapi_payload = {
    "to": CHANNEL_ID,
    "body": post_content
}

res = requests.post(whapi_url, json=whapi_payload, headers=whapi_headers)

if res.status_code == 200 or res.status_code == 201:
    print(f"Successfully posted [{current_category}] to WhatsApp Channel!")
    past_topics.append(topic_name)
    with open(history_file, "w", encoding="utf-8") as f:
        json.dump(past_topics, f, indent=2)
else:
    print("Failed to post:", res.text)
    exit(1)
