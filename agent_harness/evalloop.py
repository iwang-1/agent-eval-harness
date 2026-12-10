"""Replay real bug-fix commits from a repo's history against different agent configs. Task = parent of a fix commit, with the tests the fix added/changed applied."""
import subprocess, tempfile, shutil, os
import os
# test runs edit files within the same second as a failing run; stale .pyc would hide the edit
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
from dataclasses import dataclass


def sh(cmd, cwd, check=True):
    return subprocess.run(cmd, cwd=cwd, shell=True, capture_output=True, text=True, check=check)


@dataclass
class Task:
    fix: str
    base: str
    test_files: list


def build_tasks(repo, fix_commits, test_prefix="test_"):
    out = []
    for c in fix_commits:
        files = sh(f"git show --name-only --format= {c}", repo).stdout.split()
        tests = [f for f in files if os.path.basename(f).startswith(test_prefix)]
        if tests:
            out.append(Task(c, sh(f"git rev-parse {c}^", repo).stdout.strip(), tests))
    return out


def run_task(repo, task, agent, test_cmd="python -m pytest -q -x"):
    work = tempfile.mkdtemp()
    try:
        sh(f"git worktree add --detach {work}/w {task.base}", repo)
        w = f"{work}/w"
        for t in task.test_files:                       # bring in the fix commit's tests, not its code
            sh(f"git checkout {task.fix} -- {t}", w)
        before = sh(test_cmd, w, check=False)
        if before.returncode == 0:
            return {"valid": False, "passed": None}      # not a real regression test; exclude it from scoring
        agent(w, before.stdout + before.stderr)
        after = sh(test_cmd, w, check=False)
        return {"valid": True, "passed": after.returncode == 0}
    finally:
        sh(f"git worktree remove --force {work}/w", repo, check=False)
        shutil.rmtree(work, ignore_errors=True)


def evaluate(repo, tasks, configs):
    table = {name: [run_task(repo, t, a) for t in tasks] for name, a in configs.items()}
    return {name: {"solved": sum(r["passed"] is True for r in rs), "valid": sum(r["valid"] for r in rs)} for name, rs in table.items()}
