# AI Disclosure
This repository uses AI to write code in some files.

It's important to disclose which files were written by AI, in order to save humans the effort in understanding code that was never written by a human and thus was never really human-readable in the first place (and this has always been the fundamental flaw of using AI).

## How is AI disclosed?
This comment will be at the top of any `.py` file if it was written by AI:
```py
# This file was x% AI-assisted (See the `AI_DISCLOSURE.md` file for more information).
```
The percentage `x%` is an estimation of how many AI-written lines are in the file.

An AI-written line is defined as a line that was not reviewed, edited, and refined by a human to become human-readable yet.

If a file is measured at `0%`, then the comment will not be present. (It doesn't rule out that AI wasn't used at all.)

If there are plans to clean up the code to make it human-readable in the future, then the phrase `AI-assisted-PC` is used instead.

## Where is AI used?
Inside of any Python (`.py`) file, the comment rule applies. Mainly in the [`discord/`] and [`scripts/`] folders. 

Outside of Python files, you can assume AI was or wasn't used, for example the [`docs/`] folder or `.toml`'s.

## Why use AI at all?
AI can complete a trivial (e.g. [`format.py`]) or laborious (e.g. [`ratelimit.py`]) task that would take 2 weeks to implement in just 2 hours, given that you are guiding it properly so it doesn't give inefficient solutions.

The only thing that remains after AI has finished the task is cleaning up the general design to make the file human-readable.
It's tedious for future code reviewers to review AI-generated code, because sometimes AI goes overboard and does:
- A) defensive coding (extra code to read through for no reason)
- B) technical jargon (AI makes comments or functions that overcomplicate things)
- and C) and condensed names (poor word choice that doesn't explain what it does)

And on the other hand, AI underdelivers and does these things:
- D) misses some cases that only a human would spot
- E) does something inefficiently when there's a better way

In other words, AI can solve problems but it can't design or decorate the solution nicely (the insolvable definition of what makes art), and this is the value of human intervention, and it's why this disclosure file and labelling convention even exists, the alternative being the AI-slop route.

<!-- References -->
[`discord/`]: discord/
[`scripts/`]: scripts/
[`docs/`]: docs/
[`format.py`]: scripts/format.py
[`ratelimit.py`]: discord/core/ratelimit.py
