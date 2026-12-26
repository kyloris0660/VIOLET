"""Independent delivery projection. No application or database imports."""
import hashlib
import json
import subprocess
from pathlib import Path


GATES = ("restore", "rollback", "existing", "delta", "restart", "refresh", "recovery",
         "budget", "desktop", "narrow", "managed", "real_chinese", "real_source", "foreground")


def verify(summary, context):
    if not context or not context.daily_evidence:
        raise ValueError("daily_evidence_required")
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=context.repo_root, text=True).strip()
    if summary["candidate_head"] != head or set(summary["gates"]) != set(GATES):
        raise ValueError("daily_identity")
    if any(summary.get(k) is not False for k in ("safe_to_merge", "route_approved", "full_chain_completed")):
        raise ValueError("daily_unapproved_claim")
    for gate, digest in summary["gates"].items():
        if digest is None:
            continue
        data = (Path(context.daily_evidence) / (gate + ".json")).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("daily_digest")
        record = json.loads(data)
        if record["candidate_head"] != head or record["gate"] != gate or not record["observations"]:
            raise ValueError("daily_record")
        for row in record["observations"]:
            if not row["case"] or "expected" not in row or row["expected"] is None or (
                json.dumps(row["actual"], sort_keys=True) != json.dumps(row["expected"], sort_keys=True)
            ):
                raise ValueError("daily_counterexample")
    if summary["target_met"] is not all(summary["gates"].values()):
        raise ValueError("daily_incomplete")
