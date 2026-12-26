# Daily Coding Bot

A free WhatsApp Channel that teaches competitive programming to students every
day. Built for **Cosmo Hacks 2026** (theme: *Tech for Student & Community Life*).
**Live channel:** https://whatsapp.com/channel/0029Vb8GEH8LCoWuwxCMH42f

## Problem
Many students in Bangladesh want to start competitive programming but do not
know what to learn next, what to practise, or when the next contest is. Good
material is scattered, mostly in advanced English, and easy to forget about.

## Solution
Three automatic posts every day, on the app students already use (times are
Bangladesh time):

| Time | Post | Content |
|---|---|---|
| 08:00 | Lesson | One topic from the 49-lesson curriculum (listed in [`CURRICULUM`](bot.py)), with a short C++ example |
| 14:00 | Practice problem | An easy problem on the most recently posted lesson, with a C++ solution |
| 20:00 | Contest news | Upcoming contests and olympiads, with links |

Code is sent as a syntax-highlighted image so it is easy to read on a phone.

**How a problem matches a lesson.** After a lesson is posted, the bot saves its
name as `last_topic` in `history.json`. The problem prompt uses that name, so the
problem practises the last lesson that was actually posted. If a lesson post
fails, `last_topic` is not updated and the problem follows the previous lesson.

## Features
- Three scheduled posts a day, started at exact times by an external scheduler
- 49-lesson beginner curriculum; progress is saved, and the course repeats at a deeper level
- Easy practice problems linked to the latest lesson, avoiding recent repeats
- C++ code rendered as an image (sent as plain text if the image fails)
- Contest news with a link for every item, major events first, and a fair mix of platforms
- Manually added events (optional `events.json`) stay listed until they end
- Automatic fallback between language models, and error alerts to the owner's phone

## Architecture

```
cron-job.org  (daily triggers, Bangladesh time)
      |  GitHub API: workflow_dispatch + slot
      v
GitHub Actions  -->  bot.py  <-->  history.json (saved progress)
                       |
        +--------------+----------------------+
        | lesson / problem                    | contest news
        v                                     v
  Groq (text + C++ code)          Codeforces, AtCoder, LeetCode,
        |                         CLIST, events.json (optional)
        v                                     |
  g++ and style check (retry)                 v
        |                         Groq (announcement text)
        v                                     |
  Pygments (code to image)                    |
        +------------------+------------------+
                           v
                     Whapi gateway
                           v
                    WhatsApp Channel
```

## How it works
1. cron-job.org calls the GitHub API at fixed times and starts a GitHub Actions
   workflow, passing the post type (`slot`).
2. `bot.py` builds a prompt and asks a language model (Groq) for the post.
3. Every C++ solution goes through a `g++` check and a beginner-style check,
   then it is run on a sample input. The real output is added to the post. If
   any step fails, the bot asks the model to rewrite the solution. Running one
   sample does not prove that the solution is correct for every input.
4. The post is sent to the WhatsApp Channel through the Whapi gateway.
5. Progress is saved in `history.json`, so lessons, problems and contests are
   not repeated.

Contest names, dates and links come from real sources, not from the model. The
model only writes the announcement text around them.

## Technology stack
Python, GitHub Actions, Groq API, Whapi, cron-job.org, g++, Pygments,
Codeforces / AtCoder / LeetCode / CLIST data.

## Prior work disclosure
This project **existed before Cosmo Hacks**. I am entering it with the changes
below clearly separated. The full commit history is in this repository.

### Before the hackathon (existing work)
- Daily three-post workflow on GitHub Actions
- External scheduling through `workflow_dispatch`
- `webhook_server.py`, the `/explain` hint bot
- Groq integration with fallback between models
- 49-lesson curriculum with progress saved in `history.json`
- Contest sources: Codeforces, AtCoder, LeetCode, CLIST, and manual events from `events.json`
- `g++` syntax check with retries for generated code
- Code rendered as an image (Pygments) and sent to WhatsApp
- Error alerts to the owner's phone

## Hackathon contributions
Work done during the build window (from 19 December 2026, 10:00 AM CST). The
commit history shows each change.

- **Contest news:** Toph, HackerRank and HackerEarth added to the CLIST platform filter (they appear only when CLIST credentials are set), more olympiad names, fair mixing between platforms, a link for every item, up to 8 items, and a notice when nothing new is available (it used to post a lesson instead)
- **Running events:** manually added events that have already started stay listed until they end
- **Beginner-friendly content:** new easy-level prompts for lessons and problems
- **Beginner-style check:** code with certain advanced competitive-programming patterns is rejected and the model is asked to rewrite it
- **Real sample output:** each solution is run on a sample input and the program's own output is added to the post
- **Answer quality:** lower randomness in generated code
- **Documentation:** workflow comments, architecture diagram, this README, AI disclosure and license

## AI assistance
I used Claude as a development assistant, and the bot uses a language model to
write post content. Both are described in [AI_ASSISTANCE.md](AI_ASSISTANCE.md).
AI-written posts are published automatically, without a human reading each one first.

## Known limitations
- The output shown comes from running the code, but the explanation text and the solution logic can still be wrong.
- The beginner-style check is skipped on the final attempt, so a post is not blocked if the model keeps using a banned pattern.
- Contest availability and event end times depend on the information provided by third-party sources. Missing or outdated data may affect announcements.
- Toph, HackerRank, HackerEarth, CodeChef and TopCoder contests come through CLIST and need `CLIST_USERNAME` and `CLIST_API_KEY`.

## Roadmap
- Explanations in Bangla
- Student feedback and polls

## Setup

### 1. Fork the repository
Fork it, then open the **Actions** tab of your fork and enable workflows.

### 2. Connect WhatsApp through Whapi
The bot sends posts with [Whapi.Cloud](https://whapi.cloud), a third-party
WhatsApp gateway (not an official WhatsApp API).

1. Create a WhatsApp Channel. The number you connect must be an admin of it.
2. Sign up at whapi.cloud and connect that number by scanning the QR code
   (WhatsApp, **Linked devices**).
3. Copy the API token. This is `WHAPI_TOKEN`.
4. Find the channel ID (it ends with `@newsletter`). This is `CHANNEL_ID`.

```
curl -H "Authorization: Bearer YOUR_WHAPI_TOKEN" \
  "https://gate.whapi.cloud/newsletters?count=100"
```

### 3. Get a Groq API key
Create a key at [console.groq.com](https://console.groq.com). This is `GROQ_API_KEY`.

### 4. Add the secrets
In **Settings → Secrets and variables → Actions**:

| Secret | Required | Use |
|---|---|---|
| `GROQ_API_KEY` | yes | writes the posts |
| `WHAPI_TOKEN` | yes | sends to WhatsApp |
| `CHANNEL_ID` | yes | target channel |
| `CLIST_USERNAME`, `CLIST_API_KEY` | no | more contest sources (clist.by) |
| `BOT_PHONE` | no | error alerts to your number |

### 5. Test
Run **Actions → Daily Coding Posts → Run workflow** and pick a slot.
This sends a real post to the channel.

### 6. Schedule with cron-job.org
Create a GitHub fine-grained personal access token for this repository only,
with **Actions: Read and write**. Then create three jobs on
[cron-job.org](https://cron-job.org) with timezone **Asia/Dhaka**:

| Time | Slot |
|---|---|
| 08:00 | `TEACHING_TOPIC` |
| 14:00 | `CODING_PROBLEM` |
| 20:00 | `CONTEST_NEWS` |

Each job sends:

- **URL:** `https://api.github.com/repos/YOUR_USERNAME/Whats-app-bot/actions/workflows/main.yml/dispatches`
- **Method:** `POST`
- **Headers:** `Authorization: Bearer YOUR_GITHUB_TOKEN` and `Accept: application/vnd.github+json`
- **Body:** `{"ref":"main","inputs":{"slot":"TEACHING_TOPIC"}}` (change the slot for each job)

A successful call returns status `204`. Keep all tokens private and never
commit them to the repository.

To add an event by hand, create `events.json` (times in Bangladesh time):

```json
[
  {"name": "Event name", "start": "2027-01-15 09:00", "end": "2027-01-15 14:00", "url": "https://example.com", "source": "official"}
]
```

## License
Released under the [MIT License](LICENSE).
