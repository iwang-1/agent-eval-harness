import os, subprocess, textwrap, pytest
from agent_harness.state import RunStore, run_agent
from agent_harness import evalloop, diffsplit, verify


def sh(c, cwd): return subprocess.run(c, cwd=cwd, shell=True, capture_output=True, text=True, check=True).stdout


# ---- checkpoint / resume -------------------------------------------------
def test_resume_does_not_repeat_completed_tools(tmp_path):
    db = str(tmp_path / "runs.db")
    calls = []
    def tool(x): calls.append(x); return x * 2
    plan = [{"tool": "t", "args": {"x": 1}}, {"tool": "t", "args": {"x": 2}}, {"tool": "t", "args": {"x": 3}}, {"final": "done"}]
    model = lambda task, hist: plan[len(hist)]
    def crashy(x):
        if x == 3: raise RuntimeError("worker died")
        return tool(x)
    with pytest.raises(RuntimeError):
        run_agent(model, {"t": crashy}, "job", "r1", RunStore(db))
    assert calls == [1, 2]
    assert run_agent(model, {"t": tool}, "job", "r1", RunStore(db)) == "done"   # fresh process, same db
    assert calls == [1, 2, 3]                                                   # 1 and 2 were NOT re-executed


# ---- eval loop over real git history -------------------------------------
@pytest.fixture
def repo(tmp_path):
    r = str(tmp_path / "repo"); os.makedirs(r)
    sh("git init -q -b main && git config user.email a@b.c && git config user.name t", r)
    open(f"{r}/calc.py", "w").write("def add(a, b):\n    return a - b\n\ndef mul(a, b):\n    return a + b\n")
    sh("git add -A && git commit -qm init", r)
    open(f"{r}/calc.py", "w").write("def add(a, b):\n    return a + b\n\ndef mul(a, b):\n    return a + b\n")
    open(f"{r}/test_add.py", "w").write("from calc import add\ndef test_add(): assert add(2, 3) == 5\n")
    sh("git add -A && git commit -qm 'fix add'", r)
    open(f"{r}/calc.py", "w").write("def add(a, b):\n    return a + b\n\ndef mul(a, b):\n    return a * b\n")
    open(f"{r}/test_mul.py", "w").write("from calc import mul\ndef test_mul(): assert mul(4, 5) == 20\n")
    sh("git add -A && git commit -qm 'fix mul'", r)
    return r


def repair_agent(work, test_output):
    """Uses the failing output: finds the function from the traceback and searches operator swaps until tests pass."""
    import re
    fn = re.search(r"(\w+)\(\d, \d\)", test_output)
    src = open(f"{work}/calc.py").read()
    blocks = src.split("\n\n")
    for i, b in enumerate(blocks):
        if fn and f"def {fn.group(1)}(" in b:
            for old, new in [("+", "-"), ("-", "+"), ("+", "*"), ("*", "+"), ("-", "*")]:
                cand = list(blocks); cand[i] = b.replace(f"a {old} b", f"a {new} b")
                open(f"{work}/calc.py", "w").write("\n\n".join(cand))
                if subprocess.run("python -m pytest -q -x", cwd=work, shell=True, capture_output=True).returncode == 0:
                    return
            open(f"{work}/calc.py", "w").write(src)


def blind_agent(work, test_output):          # no feedback: one fixed guess in the first function
    p = f"{work}/calc.py"; open(p, "w").write(open(p).read().replace("a - b", "a + b", 1))


def test_eval_loop_scores_configs_on_historical_fixes(repo):
    fixes = sh("git log --format=%H --grep=fix", repo).split()
    tasks = evalloop.build_tasks(repo, fixes)
    assert len(tasks) == 2
    res = evalloop.evaluate(repo, tasks, {"repair-with-feedback": repair_agent, "blind": blind_agent})
    assert res["repair-with-feedback"] == {"solved": 2, "valid": 2}
    assert res["blind"]["solved"] < 2


def test_task_whose_test_already_passes_is_excluded(repo):
    sh("git commit --allow-empty -qm 'fix nothing'", repo)
    sh("git commit --allow-empty -qm 'fix nothing 2'", repo)
    empty = evalloop.Task(fix=sh("git rev-parse HEAD", repo).strip(), base=sh("git rev-parse HEAD~1", repo).strip(), test_files=["test_add.py"])
    assert evalloop.run_task(repo, empty, blind_agent) == {"valid": False, "passed": None}


# ---- diff splitting -------------------------------------------------------
def test_split_pieces_cover_every_hunk_and_apply_in_order(tmp_path):
    r = str(tmp_path / "r"); os.makedirs(r)
    sh("git init -q -b main && git config user.email a@b.c && git config user.name t", r)
    body = "\n".join(f"line{i}" for i in range(1, 201)) + "\n"
    open(f"{r}/a.txt", "w").write(body); open(f"{r}/b.txt", "w").write(body)
    sh("git add -A && git commit -qm base", r)
    for f in ("a.txt", "b.txt"):
        lines = open(f"{r}/{f}").read().splitlines()
        for i in (5, 60, 120, 190): lines[i] = lines[i] + " CHANGED"
        lines.insert(30, "inserted"); open(f"{r}/{f}", "w").write("\n".join(lines) + "\n")
    full = sh("git diff", r)
    expected = {f: open(f"{r}/{f}").read() for f in ("a.txt", "b.txt")}
    sh("git checkout -q .", r)
    pieces = diffsplit.split(full, max_changed=6, gap=8)
    assert len(pieces) > 2
    total = sum(1 for l in "".join(pieces).splitlines() if l.startswith("@@"))
    assert total == sum(1 for l in full.splitlines() if l.startswith("@@"))          # nothing dropped or duplicated
    for i, p in enumerate(pieces):
        open(f"{r}/p{i}.patch", "w").write(p)
        sh(f"git apply p{i}.patch", r)                                                # each applies cleanly after the previous ones
    assert {f: open(f"{r}/{f}").read() for f in expected} == expected                 # same final tree as the full diff


# ---- claim verification ---------------------------------------------------
def test_confident_wrong_claim_is_flagged(repo):
    work = repo
    sh("git checkout -q HEAD~1", work)                       # state where test_mul fails once its test is present
    sh("git checkout -q main -- test_mul.py", work)
    r = verify.verify_claims("I fixed it, all tests pass.", work)
    assert r["verified"] is False and r["note"].startswith("UNVERIFIED")
    assert verify.verify_claims("Refactored a helper.", work)["verified"] is None
