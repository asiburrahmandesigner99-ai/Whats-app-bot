# AI assistance disclosure

## During development
I used Claude (by Anthropic) as a development assistant.

- Claude helped review the repository and draft the README, this disclosure and the license.
- Claude wrote the code that runs each solution on a sample input and adds the
  output to the post.
- I am responsible for the project direction, feature decisions, testing and final submission.

## Inside the product
- `bot.py` sends prompts to language models through the Groq API to write lessons,
  practice problems, C++ solutions and contest announcements.
- `webhook_server.py` uses the same API to write problem hints.
- Model names are listed in the code (`GROQ_MODELS`).

## Checks and limits
- C++ code from the scheduled posts gets a `g++` check and a simple style check,
  and is run on one sample input.
- One sample does not prove correctness, and the explanation text can be wrong.
- Posts are published automatically, without a human reading each one first.
- Contest names, dates and links are taken from contest sources, but the model
  writes the final announcement text.
