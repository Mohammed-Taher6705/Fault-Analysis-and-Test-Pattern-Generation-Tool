# Working on FaTA-G

We both commit directly to `main`. To keep that painless:

## Every time you start working
    git pull --rebase

## Before every commit
    ruff format .
    ruff check .
    pytest
All three must pass. Never push code that breaks the tests.

## Committing
- Small commits that do one thing, with a clear message
  (e.g. "Add .bench parser for NAND/NOR gates").
- Stay in your own modules (see README). If you need to change the other
  person's file, tell them first.

## Pushing
    git pull --rebase
    git push
If the pull shows a conflict, fix the marked files, then
`git add <file>` and `git rebase --continue`. If you're unsure, stop and ask.

## Setup
Python 3.11+. See README for the venv and `pip install -e ".[dev]"`.