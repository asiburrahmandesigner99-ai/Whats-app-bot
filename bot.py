import os
import re
import json
import time
import shutil
import base64
import tempfile
import subprocess
import requests
from datetime import datetime, timezone, timedelta
from bs4 import BeautifulSoup
from pygments import highlight
from pygments.lexers import CppLexer
from pygments.formatters import ImageFormatter

GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
WHAPI_TOKEN = os.environ.get("WHAPI_TOKEN", "").strip()
CHANNEL_ID = os.environ.get("CHANNEL_ID", "").strip()
BOT_PHONE = os.environ.get("BOT_PHONE", "").strip().lstrip("+")
CLIST_USERNAME = os.environ.get("CLIST_USERNAME", "").strip()
CLIST_API_KEY = os.environ.get("CLIST_API_KEY", "").strip()
FORCE_SLOT = os.environ.get("SLOT", "").strip().upper()

HISTORY_FILE = "history.json"
EVENTS_FILE = "events.json"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
WHAPI_TEXT_URL = "https://gate.whapi.cloud/messages/text"
WHAPI_IMAGE_URL = "https://gate.whapi.cloud/messages/image"
CF_URL = "https://codeforces.com/api/contest.list"
ATCODER_URL = "https://atcoder.jp/contests/?lang=en"
LEETCODE_URL = "https://leetcode.com/graphql"
CLIST_URL = "https://clist.by/api/v4/contest/"

BD_TZ = timezone(timedelta(hours=6))
MAX_POST_LEN = 3500
MAX_CONTESTS = 8
BIG_EVENT_WINDOW_DAYS = 90
MAX_CODE_ATTEMPTS = 3
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

NO_CONTEST_MSG = (
    "📢 *Contest Update*\n\n"
    "আজ নতুন কোনো কনটেস্ট নেই। পরের আপডেটের জন্য সাথে থাকুন! 🚀"
)

GROQ_MODELS = [
    m.strip()
    for m in os.environ.get(
        "GROQ_MODEL", "openai/gpt-oss-120b,llama-3.3-70b-versatile,qwen/qwen3-32b"
    ).split(",")
    if m.strip()
]

CURRICULUM = [
    ("Arrays & Strings", ["Prefix Sum", "Two Pointers", "Sliding Window", "Difference Array", "Kadane's Algorithm", "String Hashing", "Frequency Array & Counting"]),
    ("Binary Search", ["Standard Binary Search", "Lower & Upper Bound", "Binary Search on Answer", "Monotonic Predicate", "Ternary Search", "2D Binary Search", "Interactive Binary Search"]),
    ("STL", ["Vector & Pair", "Set & Multiset", "Map & Unordered Map", "Stack & Queue", "Priority Queue (Heap)", "Deque & Monotonic Queue", "Custom Comparators"]),
    ("Recursion", ["Base Case & Recurrence", "Backtracking Basics", "Subset Generation", "Permutation Generation", "N-Queens & Grid Paths", "Divide and Conquer", "Memoization Intro"]),
    ("DP", ["1D DP Basics", "Knapsack (0/1 & Unbounded)", "Longest Increasing Subsequence", "Longest Common Subsequence", "Grid Path DP", "Coin Change", "Bitmask DP Intro"]),
    ("Graphs", ["Graph Representation", "BFS Shortest Path", "DFS & Connected Components", "Cycle Detection", "Topological Sort", "Dijkstra's Algorithm", "Disjoint Set Union (DSU)"]),
    ("Math", ["GCD, LCM & Euclidean", "Sieve of Eratosthenes", "Prime Factorization", "Modular Arithmetic", "Binary Exponentiation", "nCr & Combinatorics", "Basic Number Theory Tricks"])
]

WANTED_HOSTS = {
    "codeforces.com", "atcoder.jp", "codechef.com", "leetcode.com", "topcoder.com",
    "toph.co", "hackerrank.com", "hackerearth.com",
}
BIG_EVENT_REGEX = re.compile(
    r"\b(ioi|icpc|hacker\s*cup|apio|egoi|bdoi|inoi|ceoi|balkan|olympiad|kickstart|code\s*jam|nac|ncpc)\b",
    re.IGNORECASE,
)

CPP_RULES = (
    "Write ALL code in C++17 only (do NOT use Python or any other language). "
    "Use #include <bits/stdc++.h> and 'using namespace std;'. "
    "The code must be correct, compile without errors, and be short and clean. "
)

BEGINNER_RULES = (
    "AUDIENCE: complete beginners who only know basic C++ (variables, if/else, loops, arrays, vector). "
    "Use very simple English with short sentences. Never use advanced words without explaining them. "
    "CODE STYLE: the C++ code must be SHORT (at most 20 lines inside main and helpers), "
    "with simple, meaningful variable names (like 'n', 'sum', 'count', 'arr'). "
    "Do NOT use #define, typedef, templates, lambdas, 'ios::sync_with_stdio', bit tricks, "
    "or any advanced STL beyond vector, sort, and simple loops unless the topic itself is that STL tool. "
    "Add a very short comment (// ...) on every important line so a beginner can follow it. "
    "NUMBERS: keep constraints SMALL and easy (for example N <= 100 or N <= 1000) and sample values tiny. "
    "STRICTLY FORBIDDEN: ios::sync_with_stdio, cin.tie, 'if(!(cin>>n))', #define, typedef, "
    "and assignments inside return statements. Write ONE statement per line, leave blank lines "
    "between parts, use plain arrays instead of tricks like filling with -1, and read input with plain 'cin >> n;'. "
)

# এই লেখাগুলো কোডে থাকলে বট নিজেই ধরে সহজ করে আবার লিখতে বলে
BANNED_STYLE = ["sync_with_stdio", "cin.tie", "#define", "typedef", "!(cin"]

CODE_RE = re.compile(r"```(?:cpp|c\+\+|cc)?[ \t]*\n(.*?)```", re.DOTALL | re.IGNORECASE)
NON_WORD_RE = re.compile(r"\W+")

SAMPLE_RE = re.compile(r"^[ \t*_]*SAMPLE_INPUT[ \t*_:]*\n(.*?)^[ \t*_]*END_INPUT[ \t*_]*$", re.DOTALL | re.MULTILINE)
MAX_OUTPUT_LINES = 15

SAMPLE_RULES = (
    "Do NOT write any sample output or result list anywhere in the post, not even in the steps: "
    "the program is run automatically and its real output is added for the reader. "
    "Do not write notes about checking your own answer. "
    "Give one tiny sample input ONLY in this exact form, outside any code block:\n"
    "SAMPLE_INPUT:\n<the exact text typed into the program>\nEND_INPUT\n"
)


# ---------------- Helpers ----------------

def die(msg):
    print(msg)
    notify_owner(f"Bot error: {msg}"[:500])
    raise SystemExit(1)


def request_with_retry(method, url, retries=3, **kwargs):
    """সব চেষ্টা ব্যর্থ হলে RuntimeError দেয় (die নয়), যাতে caller fallback করতে পারে।"""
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
    raise RuntimeError(f"Request failed after {retries} attempts: {url}")


# ---------------- State / History ----------------

def load_state():
    default = {
        "module_idx": 0,
        "lesson_idx": 0,
        "round": 1,
        "last_topic": "Arrays & Strings: Prefix Sum",
        "past_topics": [],
        "past_problems": [],
        "posted_contests": []
    }
    if not os.path.exists(HISTORY_FILE):
        return default
    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            default["past_topics"] = data
            return default
        if isinstance(data, dict):
            default.update(data)
            return default
    except Exception:
        pass
    return default


def save_state(state):
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)


def advance_curriculum(state):
    state["lesson_idx"] += 1
    if state["lesson_idx"] >= len(CURRICULUM[state["module_idx"]][1]):
        state["lesson_idx"] = 0
        state["module_idx"] += 1
    if state["module_idx"] >= len(CURRICULUM):
        state["module_idx"] = 0
        state["round"] += 1


# ---------------- Time Slot ----------------

def pick_category():
    # SLOT (main.yml / cron-job.org থেকে আসে) থাকলে সেটাই আগে মানা হয়।
    if FORCE_SLOT in ("TEACHING_TOPIC", "CODING_PROBLEM", "CONTEST_NEWS"):
        return FORCE_SLOT
    hour = datetime.now(BD_TZ).hour
    if 5 <= hour < 11:
        return "TEACHING_TOPIC"
    if 11 <= hour < 17:
        return "CODING_PROBLEM"
    return "CONTEST_NEWS"


# ---------------- Contest Sources ----------------

def parse_utc(s):
    dt = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def parse_bd(s):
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


def get_codeforces_contests():
    try:
        res = request_with_retry("GET", CF_URL, headers=UA, timeout=15).json()
        if res.get("status") != "OK":
            return []
        out = []
        for c in res.get("result", []):
            if c.get("phase") != "BEFORE" or not c.get("startTimeSeconds"):
                continue
            out.append({
                "id": f"cf_{c['id']}",
                "name": c["name"],
                "source": "codeforces.com",
                "start": datetime.fromtimestamp(c["startTimeSeconds"], tz=timezone.utc),
                "url": f"https://codeforces.com/contest/{c['id']}",
                "big": bool(BIG_EVENT_REGEX.search(c["name"])),
            })
        print(f"get_codeforces_contests: {len(out)} contests")
        return out
    except Exception as e:
        print("Codeforces fetch error:", e)
        return []


def get_atcoder_contests():
    try:
        res = request_with_retry("GET", ATCODER_URL, headers=UA, timeout=15)
        soup = BeautifulSoup(res.text, "html.parser")
        table = soup.find("div", id="contest-table-upcoming")
        out = []
        if table:
            for row in table.select("tbody tr"):
                cols = row.find_all("td")
                if len(cols) < 2:
                    continue
                time_str = cols[0].get_text(strip=True)
                link = cols[1].find("a")
                if not link:
                    continue
                name = link.get_text(strip=True)
                href = "https://atcoder.jp" + link.get("href", "")
                dt = datetime.strptime(time_str, "%Y-%m-%d %H:%M:%S%z").astimezone(timezone.utc)
                out.append({
                    "id": f"ac_{href.rstrip('/').split('/')[-1]}",
                    "name": name,
                    "source": "atcoder.jp",
                    "start": dt,
                    "url": href,
                    "big": bool(BIG_EVENT_REGEX.search(name)),
                })
        print(f"get_atcoder_contests: {len(out)} contests")
        return out
    except Exception as e:
        print("AtCoder fetch error:", e)
        print("get_atcoder_contests: 0 contests")
        return []


def get_leetcode_contests():
    try:
        query = {"query": "{ allContests { title titleSlug startTime } }"}
        headers = dict(UA)
        headers["Referer"] = "https://leetcode.com/contest/"
        headers["Content-Type"] = "application/json"
        res = request_with_retry("POST", LEETCODE_URL, json=query, headers=headers, timeout=15).json()
        now_ts = time.time()
        out = []
        for c in (res.get("data") or {}).get("allContests") or []:
            if c.get("startTime", 0) > now_ts:
                out.append({
                    "id": f"lc_{c['titleSlug']}",
                    "name": c["title"],
                    "source": "leetcode.com",
                    "start": datetime.fromtimestamp(c["startTime"], tz=timezone.utc),
                    "url": f"https://leetcode.com/contest/{c['titleSlug']}",
                    "big": False,
                })
        print(f"get_leetcode_contests: {len(out)} contests")
        return out
    except Exception as e:
        print("LeetCode fetch error:", e)
        return []


def get_clist_contests():
    if not (CLIST_USERNAME and CLIST_API_KEY):
        print("CLIST skipped: CLIST_USERNAME / CLIST_API_KEY not set")
        return []
    try:
        params = {
            "username": CLIST_USERNAME,
            "api_key": CLIST_API_KEY,
            "start__gt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
            "order_by": "start",
            "limit": 100,
        }
        res = request_with_retry("GET", CLIST_URL, params=params, headers=UA, timeout=25)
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
                "id": f"clist_{o.get('id', name[:15])}",
                "name": name,
                "source": host,
                "start": parse_utc(o["start"]),
                "url": o.get("href") or "",
                "big": is_big,
            })
        print(f"get_clist_contests: {len(out)} contests")
        return out
    except Exception as e:
        print("CLIST fetch error:", e)
        return []


def get_manual_events():
    if not os.path.exists(EVENTS_FILE):
        return []
    try:
        with open(EVENTS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        print(f"{EVENTS_FILE} read error:", e)
        return []
    if not isinstance(data, list):
        return []

    now = datetime.now(timezone.utc)
    limit = now + timedelta(days=BIG_EVENT_WINDOW_DAYS)
    out = []
    for e in data:
        if not isinstance(e, dict):
            continue
        name = (e.get("name") or "").strip()
        start = parse_bd(e.get("start"))
        end = parse_bd(e.get("end"))
        if not name or not start:
            continue
        if (end or start) < now or start > limit:
            continue
        slug = NON_WORD_RE.sub("", name.lower())[:30]
        out.append({
            "id": f"manual_{slug}_{start:%Y%m%d}",
            "name": name,
            "source": (e.get("source") or "official").strip(),
            "start": start.astimezone(timezone.utc),
            "url": (e.get("url") or "").strip(),
            "end": (end or start).astimezone(timezone.utc),
            "big": True,
        })
    print(f"get_manual_events: {len(out)} events")
    return out


def collect_contests(posted_ids):
    now = datetime.now(timezone.utc)
    limit = now + timedelta(days=BIG_EVENT_WINDOW_DAYS)

    items = []
    items += get_clist_contests()
    items += get_codeforces_contests()
    items += get_atcoder_contests()
    items += get_leetcode_contests()
    items += get_manual_events()

    posted = set(posted_ids or [])
    seen, unique = set(), []
    for c in items:
        key = NON_WORD_RE.sub("", c["name"].lower())
        if key in seen or c["id"] in posted or (c.get("end") or c["start"]) < now or c["start"] > limit:
            continue
        seen.add(key)
        unique.append(c)

    unique.sort(key=lambda c: c["start"])
    big = [c for c in unique if c["big"]]
    regular = [c for c in unique if not c["big"]]

    # বড় ইভেন্ট আগে, তারপর প্ল্যাটফর্ম ভাগ করে পালা করে একটি করে
    chosen = big[:MAX_CONTESTS]
    by_src = {}
    for c in regular:
        by_src.setdefault(c["source"], []).append(c)
    while len(chosen) < MAX_CONTESTS and any(by_src.values()):
        for src in list(by_src):
            if by_src[src] and len(chosen) < MAX_CONTESTS:
                chosen.append(by_src[src].pop(0))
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

def clean_model_output(text):
    return re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE).strip()


def ask_groq(prompt, temperature=0.7):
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
            "temperature": temperature,
        }
        try:
            res = request_with_retry("POST", GROQ_URL, json=payload, headers=headers, timeout=90)
        except RuntimeError as e:
            last_error = f"{model}: {e}"
            print(f"Model {model} network failure, trying next...")
            continue

        if res.status_code == 200:
            try:
                content = clean_model_output(res.json()["choices"][0]["message"]["content"] or "")
                if content:
                    print(f"Using model: {model}")
                    return content
                last_error = f"{model}: empty response"
            except (KeyError, IndexError, TypeError, ValueError):
                last_error = f"{model}: unexpected response: {res.text[:300]}"
            continue

        if res.status_code in (400, 403, 404, 429, 500, 502, 503, 504):
            print(f"Model {model} failed ({res.status_code}), trying next...")
            last_error = f"{model}: {res.status_code} {res.text[:300]}"
            continue

        die(f"Groq API Error ({res.status_code}): {res.text[:300]}")

    die(f"All Groq models failed. Last error: {last_error}")


# ---------------- Text / code processing ----------------

def to_whatsapp_format(text):
    """Markdown -> WhatsApp format (code block এর ভেতরে হাত দেয় না)।"""
    parts = text.split("```")
    for i in range(0, len(parts), 2):
        seg = parts[i]
        seg = re.sub(r"\*\*(.+?)\*\*", r"*\1*", seg)
        seg = re.sub(r"^#{1,6}\s+(.+)$", r"*\1*", seg, flags=re.MULTILINE)
        parts[i] = seg
    for i in range(1, len(parts), 2):
        parts[i] = re.sub(r"^(?:cpp|c\+\+|cc|c|python|py|text)[ \t]*\n", "\n", parts[i], count=1)
    return "```".join(parts).strip()


def extract_topic(text, fallback):
    pattern = re.compile(r"^\W*TOPIC_NAME\W*:\s*(.+?)\s*$", re.IGNORECASE | re.MULTILINE)
    match = pattern.search(text)
    if not match:
        return text.strip(), fallback
    topic = match.group(1).strip("*_` ")
    clean = pattern.sub("", text).strip()
    return clean, topic or fallback


def split_code(text):
    """পোস্টের C++ solution block টা আলাদা করে। (text_without_code, code | None)"""
    for m in CODE_RE.finditer(text):
        code = m.group(1).strip("\n")
        if "main" in code:
            new_text = text[:m.start()] + "👇 *C++ code is in the image below*" + text[m.end():]
            return new_text.strip(), code
    return text.strip(), None


def compile_check(code):
    gpp = shutil.which("g++")
    if not gpp:
        return True, "g++ not found, compile check skipped"
    try:
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "sol.cpp")
            with open(path, "w", encoding="utf-8") as f:
                f.write(code)
            r = subprocess.run(
                [gpp, "-std=c++17", "-fsyntax-only", path],
                capture_output=True, text=True, timeout=60,
            )
        return r.returncode == 0, (r.stderr or "")[:600]
    except Exception as e:
        return True, f"compile check skipped: {e}"


def extract_sample(text):
    """SAMPLE_INPUT ব্লকটা আলাদা করে। (text_without_block, input | None)"""
    m = SAMPLE_RE.search(text)
    if not m:
        return text, None
    sample = m.group(1).strip().strip("`").strip()
    return (text[:m.start()] + text[m.end():]).strip(), sample


def run_code(code, sample):
    """কোড compile করে sample input দিয়ে চালায়। (ok, output বা error)"""
    gpp = shutil.which("g++")
    if not gpp:
        return False, "g++ not found"
    try:
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "sol.cpp")
            exe = os.path.join(d, "sol")
            with open(src, "w", encoding="utf-8") as f:
                f.write(code)
            build = subprocess.run(
                [gpp, "-std=c++17", src, "-o", exe],
                capture_output=True, text=True, timeout=60,
            )
            if build.returncode != 0:
                return False, build.stderr[:600]
            # secret গুলো যেন চালানো কোডে না যায়, তাই খালি environment
            run = subprocess.run(
                [exe], input=sample + "\n", env={}, cwd=d,
                capture_output=True, text=True, timeout=5,
            )
    except Exception as e:
        return False, f"run failed: {e}"
    if run.returncode != 0:
        return False, f"program exited with code {run.returncode}"
    output = "\n".join(line.rstrip() for line in run.stdout.strip().splitlines())
    if not output:
        return False, "program printed nothing"
    if len(output.splitlines()) > MAX_OUTPUT_LINES:
        return False, "output is too long, use a smaller sample input"
    return True, output


def render_code_image(code):
    try:
        fmt = ImageFormatter(font_size=20, style="monokai", line_numbers=True, image_pad=24, line_pad=4)
        return highlight(code, CppLexer(), fmt)
    except Exception as e:
        print("Code image error (Pillow/font missing?):", e)
        return None


def generate_post_with_code(prompt, fallback_topic, temperature=0.3):
    """Groq থেকে post + C++ code নেয়, g++ দিয়ে compile check করে, দরকারে আবার চেষ্টা করে।"""
    err = ""
    for attempt in range(1, MAX_CODE_ATTEMPTS + 1):
        p = prompt
        if err:
            p += f"\n\nYour previous code failed with this problem, fix it:\n{err}"
        full = ask_groq(p, temperature=temperature)
        text, topic = extract_topic(full, fallback_topic)
        text, sample = extract_sample(text)
        text, code = split_code(text)
        if not code:
            err = "No C++ ``` code block containing main() was found."
            print(f"Attempt {attempt}: {err}")
            continue
        ok, msg = compile_check(code)
        if ok:
            bad = [b for b in BANNED_STYLE if b in code]
            if bad and attempt < MAX_CODE_ATTEMPTS:
                err = "Rewrite in a very simple beginner style. Do NOT use: " + ", ".join(bad)
                print(f"Attempt {attempt}: too advanced style: {bad}")
                continue
            if sample is None:
                err = "The SAMPLE_INPUT ... END_INPUT block is missing."
                print(f"Attempt {attempt}: {err}")
                continue
            ran, output = run_code(code, sample)
            if not ran:
                err = output
                print(f"Attempt {attempt}: run failed: {err}")
                continue
            print(f"Attempt {attempt}: code OK (compiled and ran)")
            text += f"\n\n*Sample input:*\n```\n{sample}\n```\n*Output:*\n```\n{output}\n```"
            return text, code, topic
        err = msg
        print(f"Attempt {attempt}: compile failed:\n{msg}")
    die("Could not generate compilable C++ code after several attempts.")


# ---------------- WhatsApp ----------------

def whapi_post(url, payload):
    headers = {
        "Authorization": f"Bearer {WHAPI_TOKEN}",
        "Content-Type": "application/json",
        **UA,
    }
    return request_with_retry("POST", url, json=payload, headers=headers, timeout=60)


def send_text(text, to=None):
    return whapi_post(WHAPI_TEXT_URL, {"to": to or CHANNEL_ID, "body": text})


def send_image(png_bytes, caption=""):
    b64 = base64.b64encode(png_bytes).decode()
    payload = {"to": CHANNEL_ID, "media": f"data:image/png;base64,{b64}", "caption": caption}
    return whapi_post(WHAPI_IMAGE_URL, payload)


def notify_owner(msg):
    """BOT_PHONE দেওয়া থাকলে error হলে নিজের নম্বরে জানায় (best effort)।"""
    if not (BOT_PHONE and WHAPI_TOKEN):
        return
    try:
        send_text(msg, to=f"{BOT_PHONE}@s.whatsapp.net")
    except Exception as e:
        print("notify_owner failed:", e)


def finalize_text(text):
    text = to_whatsapp_format(text)
    if not text:
        die("Empty post generated, aborting.")
    if len(text) > MAX_POST_LEN:
        text = text[:MAX_POST_LEN].rstrip() + "..."
        if text.count("```") % 2 == 1:
            text += "\n```"
    return text


def is_ok(res):
    return res.status_code in (200, 201)


# ---------------- Prompts ----------------

def build_teaching_prompt(module, lesson, round_no):
    level = (
        "Make it very easy and gentle."
        if round_no == 1
        else f"This is round {round_no} of the course: use a different example, "
             "but still keep it simple and add just one small extra tip."
    )
    return (
        f"Write a WhatsApp Channel post that teaches ONE competitive-programming topic: "
        f"'{lesson}' (module: {module}). {level} Structure it exactly like this:\n"
        "1) Start with a tiny, relatable everyday problem (2-3 lines).\n"
        "2) Show a slower way in one line, ONLY if it is really different from your solution; "
        "otherwise skip this step.\n"
        "3) Teach the idea in 3 or 4 tiny steps, using the same small example numbers to show what happens "
        "at each step.\n"
        "4) Solve the starting problem with ONE short C++ snippet inside a single ```cpp code block "
        "(a complete program with main()).\n"
        "5) Finish with one line on when to use it.\n"
        "Keep the text under 200 words in total (code excluded). "
        "Do not use any other code blocks. "
        + SAMPLE_RULES
        + BEGINNER_RULES
        + CPP_RULES
        + "Use WhatsApp formatting: *bold* (single asterisks), not Markdown headings."
    )


def build_problem_prompt(last_topic, avoid_list):
    return (
        "Generate 1 EASY practice problem for a WhatsApp Channel, like a Codeforces 800-rated "
        "or school-level problem. "
        f"It must practise only this topic the learners studied recently: '{last_topic}', "
        "and must need just ONE simple idea. "
        "The problem MUST be well-defined, unambiguous, and have exactly one correct answer. "
        "Include: a short problem statement (3-4 lines) with the input and output format, "
        "and small constraints. "
        + SAMPLE_RULES +
        "Then give a concise C++ solution inside ONE ```cpp code block (a complete program with main()), "
        "followed by 2 or 3 short lines explaining the idea step by step. "
        "Do not use any other code blocks. "
        + BEGINNER_RULES
        + CPP_RULES
        + "Use WhatsApp formatting: *bold* (single asterisks), not Markdown headings. "
        f"Avoid these problems: {avoid_list}. "
        "End with a new line exactly like: TOPIC_NAME: <short problem name>"
    )


def build_contest_prompt(contest_data):
    return (
        "Write a short exciting WhatsApp post with emojis announcing these upcoming "
        "programming contests and events. Items marked [MAJOR] are big events "
        "(like IOI, ICPC, Hacker Cup, olympiads), so highlight them first or more prominently. "
        "For each item show the name, the platform, the date/time exactly as given (BD Time), "
        "and the link exactly as given on its own line. Every item MUST include its link. "
        "Do not invent any contests, dates, times or links, "
        "and do not output the [MAJOR] tag itself.\n"
        "Use WhatsApp formatting (*bold*), not Markdown.\n\n"
        f"{contest_data}"
    )


# ---------------- Main ----------------

def post_with_code(text, code, caption):
    """আগে text, তারপর code এর ছবি। ছবি না হলে code text হিসেবে পাঠায়।"""
    res = send_text(finalize_text(text))
    if not is_ok(res):
        die(f"WhatsApp Error ({res.status_code}): {res.text[:300]}")

    png = render_code_image(code)
    sent_image = False
    if png:
        try:
            ires = send_image(png, caption)
            sent_image = is_ok(ires)
            if not sent_image:
                print(f"Image send failed ({ires.status_code}): {ires.text[:300]}")
        except RuntimeError as e:
            print("Image send failed:", e)
    if not sent_image:
        send_text(f"```\n{code}\n```")


def main():
    if not (GROQ_API_KEY and WHAPI_TOKEN and CHANNEL_ID):
        print("Missing env vars: GROQ_API_KEY / WHAPI_TOKEN / CHANNEL_ID")
        raise SystemExit(1)

    if not CHANNEL_ID.endswith("@newsletter"):
        print("Warning: CHANNEL_ID usually ends with '@newsletter' for WhatsApp Channels.")

    state = load_state()
    state["module_idx"] %= len(CURRICULUM)
    category = pick_category()
    print(f"Slot: {category} (BD time {datetime.now(BD_TZ).strftime('%Y-%m-%d %H:%M')})")

    chosen = []
    contest_data = ""
    try:
        if category == "CONTEST_NEWS":
            chosen = collect_contests(state["posted_contests"])
            contest_data = format_contests(chosen)
            print("Contests found:\n" + (contest_data or "(none)"))

            if not chosen:
                # নতুন contest না থাকলে ছোট একটি বার্তা পাঠায়, teaching post নয়
                res = send_text(NO_CONTEST_MSG)
                if not is_ok(res):
                    die(f"WhatsApp Error ({res.status_code}): {res.text[:300]}")
                save_state(state)
                print("No new contests, notice sent.")
                return

            full = ask_groq(build_contest_prompt(contest_data), temperature=0.4)
            res = send_text(finalize_text(full))
            if not is_ok(res):
                die(f"WhatsApp Error ({res.status_code}): {res.text[:300]}")
            state["posted_contests"] = (state["posted_contests"] + [c["id"] for c in chosen])[-300:]

        elif category == "CODING_PROBLEM":
            avoid = ", ".join(str(p) for p in state["past_problems"][-30:]) or "none"
            fallback = f"Problem_{len(state['past_problems']) + 1}"
            text, code, topic = generate_post_with_code(
                build_problem_prompt(state["last_topic"], avoid), fallback
            )
            post_with_code(text, code, "💻 C++ Solution")
            state["past_problems"].append(topic)

        else:  # TEACHING_TOPIC
            module, lessons = CURRICULUM[state["module_idx"]]
            lesson = lessons[state["lesson_idx"] % len(lessons)]
            label = f"{module}: {lesson}"
            text, code, _ = generate_post_with_code(
                build_teaching_prompt(module, lesson, state["round"]), label
            )
            post_with_code(text, code, f"💻 {lesson} - C++")
            state["past_topics"].append(label)
            state["last_topic"] = label
            advance_curriculum(state)

    except RuntimeError as e:
        die(f"Network failure: {e}")

    save_state(state)
    print("Success!")


if __name__ == "__main__":
    main()
