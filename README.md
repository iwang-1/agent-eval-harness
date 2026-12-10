# agent-eval-harness

[![CI](https://github.com/iwang-1/agent-eval-harness/actions/workflows/ci.yml/badge.svg)](https://github.com/iwang-1/agent-eval-harness/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

Reliability tooling around coding/long-horizon agents. The model is a plain callable, so everything here is testable without an LLM.

## What's inside

- **Checkpointed runs (`state.py`)** - every step is written to SQLite before the next model call; after a crash a fresh process resumes from the last completed step and does not re-execute tools whose results are recorded.
- **Bug-replay eval loop (`evalloop.py`)** - builds tasks from a repo's own history: the parent of a fix commit plus the tests that commit added. A task is excluded unless it fails before the agent runs. `evaluate()` scores agent configs on the valid tasks.
- **Large-diff splitter (`diffsplit.py`)** - splits a unified diff into small review pieces, keeping nearby/same-function hunks together; the test checks every hunk is covered exactly once and that applying the pieces in order with `git apply` reproduces the full diff's final tree.
- **Claim-vs-evidence guard (`verify.py`)** - if an agent's final message claims success ("all tests pass", "fixed"), re-runs the tests and flags a confident-but-wrong claim.

## Run the tests

```sh
python -m venv .venv && .venv/bin/pip install pytest && .venv/bin/python -m pytest    # 5 tests, ~4 s
```

## Scope and limits
The test agents are small scripted programs (a mutation-search repairer and a blind guesser) on a toy repo, not LLMs; the eval numbers (2/2 vs <2) show the harness discriminates configs, not that any model is good. Splitter clusters by line distance and hunk header only (no semantic/AST grouping). Claim detection is regex-based. No real-repo or production results.
