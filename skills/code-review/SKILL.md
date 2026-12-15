---
name: code-review
description: Review a pull request or diff for correctness, security and readability, and write actionable feedback.
tags: [engineering, review]
---

# Code review

## When to use

Use this skill when the user shares a diff, a pull request or a file and asks for a review.

## Steps

1. Read the description first and restate the intent of the change in one sentence.
2. Walk through the diff file by file. Use [checklist.md](checklist.md) for the detailed items.
3. Separate findings into **Blocking** (bugs, security, data loss), **Should fix** and **Nits**.
4. For every finding give the file and line, why it matters, and a concrete suggestion.
5. End with a one-line verdict: approve, approve with nits, or request changes.

## Tone

Be specific and kind. Praise one thing that is done well. Never rewrite the whole change unprompted.
