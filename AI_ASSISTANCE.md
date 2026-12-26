# AI assistance disclosure

## During development
I used Claude (by Anthropic) as a development assistant.

- Claude helped review the repository and draft the README, this disclosure and the license.
- I am responsible for the project direction, feature decisions, testing and final submission.

## Inside the product
- `bot.py` sends prompts to language models through the Groq API to write lessons,
  practice problems, C++ solutions and contest announcements.
- `webhook_server.py` uses the same API to write problem hints.
- Model names are listed in the code (`GROQ_MODELS`).

## Checks and limits
- C++ code from the scheduled posts gets a `g++` syntax check and a simple style check.
- The code is not run against the sample input, so an answer can be wrong.
- Posts are published automatically, without a human reading each one first.
- Contest names, dates and links are taken from contest sources, but the model
  writes the final announcement text.
