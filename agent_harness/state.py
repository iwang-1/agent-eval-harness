"""Checkpointed agent loop. Every step is recorded in SQLite *before* the next model call, so a crashed run resumes
from its last completed step and never re-executes a tool whose result is already recorded."""
import json, sqlite3


class RunStore:
    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS steps(run_id TEXT, idx INT, action TEXT, result TEXT, PRIMARY KEY(run_id, idx))")

    def get(self, run_id, idx):
        r = self.db.execute("SELECT action, result FROM steps WHERE run_id=? AND idx=?", (run_id, idx)).fetchone()
        return (json.loads(r[0]), json.loads(r[1])) if r else None

    def put(self, run_id, idx, action, result):
        self.db.execute("INSERT INTO steps VALUES (?,?,?,?)", (run_id, idx, json.dumps(action), json.dumps(result)))
        self.db.commit()

    def history(self, run_id):
        return [(json.loads(a), json.loads(r)) for a, r in
                self.db.execute("SELECT action, result FROM steps WHERE run_id=? ORDER BY idx", (run_id,))]


def run_agent(model, tools, task, run_id, store: RunStore, max_steps=50):
    """model(task, history) -> {"tool": name, "args": {...}} | {"final": text}. Deterministic replay of recorded steps."""
    for idx in range(max_steps):
        rec = store.get(run_id, idx)
        if rec:                      # already done in a previous attempt: trust the record, don't re-run the tool
            action, _ = rec
        else:
            action = model(task, store.history(run_id))
            if "final" in action:
                store.put(run_id, idx, action, None)
                return action["final"]
            result = tools[action["tool"]](**action["args"])
            store.put(run_id, idx, action, result)
            continue
        if "final" in action:
            return action["final"]
    raise RuntimeError("max_steps exceeded")
