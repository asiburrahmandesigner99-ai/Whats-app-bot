# Daily Coding Bot

A free WhatsApp Channel that teaches competitive programming to students every
day. Built for **Cosmo Hacks 2026** (theme: *Tech for Student & Community Life*).

**Live channel:** _TODO: add your WhatsApp Channel invite link here._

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
- Events that are already running stay listed until they end
- Automatic fallback between language models, and error alerts to the owner's phone

## Architecture

Hide Code
Download diagram SVG
ASCII
+-------------------------------------------------------------------+

|                           cron-job.org                            |
|               Daily triggers (Bangladesh Time)                    |
+-------------------------------------------------------------------+
                                  |
                                  | GitHub API: workflow_dispatch + slot
                                  v
+-------------------------------------------------------------------+

|                          GitHub Actions                           |
|                           Starts bot.py                           |
+-------------------------------------------------------------------+
                                  |
                                  v
+-------------------------------------------------------------------+

|                              bot.py                               |
|             Reads history.json & selects post type                |
+-------------------------------------------------------------------+

         |                        |                        |
         | (lesson / problem)     | (saves progress)       | (contest news)
         v                        v                        v
+------------------+     +-----------------+     +------------------+

|     Groq API     |     |  history.json   |     | Contest Sources  |
|  Generates text  |     | (State Storage) |     | CF, AtCoder, LC, |
|   & C++ code     |     +-----------------+     | CLIST,events.json|
+------------------+                             +------------------+

         |                                                 |
         v                                                 v
+------------------+                             +------------------+

|  g++ & Style     |                             |     Groq API     |
|  Check (Retry)   |                             | Writes post text |
+------------------+                             +------------------+

         |                                                 |
         v                                                 |
+------------------+                                       |

|     Pygments     |                                       |
| Code -> PNG Image|                                       |
+------------------+                                       |

         |                                                 |
         +------------------------+------------------------+
                                  |
                                  v
+-------------------------------------------------------------------+

|                           Whapi Gateway                           |
+-------------------------------------------------------------------+
                                  |
                                  v
+-------------------------------------------------------------------+

|                         WhatsApp Channel                          |
+-------------------------------------------------------------------+
Use code with caution.
## How it works
1. cron-job.org calls the GitHub API at fixed times and starts a GitHub Actions
   workflow, passing the post type (`slot`).
2. `bot.py` builds a prompt and asks a language model (Groq) for the post.
3. Every C++ solution goes through a `g++` syntax check and a beginner-style
   check. If compilation fails or the code contains certain banned coding
   patterns, the bot asks the model to rewrite it. These checks do not prove
   that the solution is logically correct or that it produces the expected
   sample output.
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
- Groq integration with fallback between models
- 49-lesson curriculum with progress saved in `history.json`
- Contest sources: Codeforces, AtCoder, LeetCode, CLIST, and manual events from `events.json`
- `g++` syntax check with retries for generated code
- Code rendered as an image (Pygments) and sent to WhatsApp
- Error alerts to the owner's phone

### Development timeline and transparency
The original working version of Daily Coding Bot was developed before
Cosmo Hacks 2026. I have not presented that earlier work as a new
hackathon contribution.

The hackathon additions are listed separately below. Their development
can be checked against the Git commit history.

I am responsible for the project direction, feature decisions,
integration, testing and final submission. AI assistance is disclosed
in `AI_ASSISTANCE.md`.

## Hackathon contributions
> Confirm every line against your commit dates before submitting (the build
> window began on 19 December 2026, 10:00 AM CST, which is 22:00 in Bangladesh),
> and delete any line that is not true.

- **Reliable scheduling:** triggering moved to an external scheduler, and the duplicate trigger was removed, so each post is sent once at the right time
- **Contest news:** Toph, HackerRank and HackerEarth added to the CLIST platform filter (they appear only when CLIST credentials are set), more olympiad names, fair mixing between platforms, a link for every item, up to 8 items, and a notice when nothing new is available (it used to post a lesson instead)
- **Running events:** events that have already started stay listed until they end
- **Beginner-friendly content:** new easy-level prompts for lessons and problems
- **Beginner-style check:** code with certain advanced competitive-programming patterns is rejected and the model is asked to rewrite it
- **Answer quality:** lower randomness, and the model is told to hand-check its example output
- **Documentation:** English comments and docstrings, architecture diagram, this README and the AI disclosure

## AI assistance
I used Claude as a development assistant, and the bot uses a language model to
write post content. Both are described in [AI_ASSISTANCE.md](AI_ASSISTANCE.md).
AI-written posts are published automatically, without a human reading each one first.

## Known limitations
- The bot checks that code compiles but does **not yet run it on the sample input**, so an example answer can still be wrong.
- The beginner-style check is skipped on the final attempt, so a post is not blocked if the model keeps using a banned pattern.
- Contest availability and event end times depend on the information provided by third-party sources. Missing or outdated data may affect announcements.
- Toph, HackerRank, HackerEarth, CodeChef and TopCoder contests come through CLIST and need `CLIST_USERNAME` and `CLIST_API_KEY`.

## Roadmap
- Run each solution on the sample input and compare the output
- Explanations in Bangla
- Student feedback and polls

## Setup
1. Fork this repository.
2. Add these secrets in **Settings → Secrets and variables → Actions**:
   `GROQ_API_KEY`, `WHAPI_TOKEN`, `CHANNEL_ID`, and optionally
   `CLIST_USERNAME`, `CLIST_API_KEY`, `BOT_PHONE`.
3. Run **Actions → Daily Coding Posts → Run workflow** once to test.
4. For exact timing, call the workflow from cron-job.org using the GitHub
   `workflow_dispatch` API with `{"ref":"main","inputs":{"slot":"TEACHING_TOPIC"}}`
   (also `CODING_PROBLEM` and `CONTEST_NEWS`).

To add an event by hand, edit `events.json` (times in Bangladesh time).

## License
Released under the [MIT License](LICENSE).
