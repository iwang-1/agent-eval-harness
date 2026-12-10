"""Claim-vs-evidence guard: when an agent says the work is done/passing, re-run the check and flag a mismatch."""
import re, subprocess
import os
# test runs edit files within the same second as a failing run; stale .pyc would hide the edit
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")

CLAIM = re.compile(r"\b(all tests pass(ed|ing)?|tests? (now )?pass(es|ed)?|fixed|no regressions?)\b", re.I)


def verify_claims(final_text: str, workdir: str, test_cmd="python -m pytest -q"):
    claims = [m.group(0) for m in CLAIM.finditer(final_text)]
    if not claims:
        return {"claims": [], "verified": None, "note": "no checkable claims"}
    r = subprocess.run(test_cmd, cwd=workdir, shell=True, capture_output=True, text=True)
    ok = r.returncode == 0
    return {"claims": claims, "verified": ok, "note": "ok" if ok else "UNVERIFIED: agent claimed success but tests fail\n" + r.stdout[-400:]}
