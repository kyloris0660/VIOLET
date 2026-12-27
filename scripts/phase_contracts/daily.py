"""Independent delivery projection. No application or database imports."""
import hashlib
import json
import subprocess
from pathlib import Path


GATES = ("restore", "rollback", "existing", "delta", "restart", "refresh", "recovery",
         "budget", "desktop", "narrow", "managed", "real_chinese", "real_source", "foreground")


CASES_274 = {
    "restore": ("same_cut","rollback_ddl","restored_counts"),
    "rollback": ("old_entry","query_after_delta","config_preserved"),
    "existing": ("protected","existing_search"),
    "delta": ("distinct_media","exact_origin","thumbnail","classification","wd_if_applicable"),
    "restart": ("paused","watermark","resumed"),
    "refresh": ("during_fetch","transport","limited","page_return","replacement","invalidation"),
    "recovery": ("subtree_debt","dead_reader","healthy_item","version_change","ownership"),
    "budget": ("dual_month","regroup","unknown","restart_once","trial_cap","no_unsafe_charge"),
    "desktop": ("positive","exclusion","return","pause"),
    "narrow": ("positive","exclusion","return","pause"),
    "managed": ("head","launcher","health","normal_entry"),
    "real_chinese": ("expected_image","excluded_image","without_wd"),
    "real_source": ("work","creator","combination","metadata"),
    "foreground": ("same_release","idle","busy","sets","render","tail"),
    "inventory": ("one_root","no_recall","union","partitions","unseen","reuse"),
    "cloud_faults": ("offline","partial","identity","exhaustion","pause","cancel","restart","alias"),
    "cloud_live": ("historical","whole_file","immutable","one","ten","reuse","rolling_limits"),
    "semantics": ("fixed_3077","context","negative","mixed","correction","no_comparison","support_delta"),
    "trial": ("official","accounting","quality","usage","route_allowed"),
}
GATES_274=tuple(CASES_274)


def verify(summary, context, *, current=False):
    if not context or not context.daily_evidence:
        raise ValueError("daily_evidence_required")
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=context.repo_root, text=True).strip()
    required = GATES_274 if current else GATES
    if current and (summary.get("task_sha256") != "e21eeeaeba103bc18db8f4857de2d8d43d001cd37b9b1c03c643d2bba3d2bb8c"
                    or summary.get("gates") is None):
        raise ValueError("daily_task")
    if summary["candidate_head"] != head or set(summary["gates"]) != set(required):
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
        if current:
            cases = {row["case"]:row for row in record["observations"]}
            if (len(cases)!=len(record["observations"]) or not set(CASES_274[gate]).issubset(cases)
                    or any(cases[k]["expected"] is not True for k in CASES_274[gate])):
                raise ValueError("daily_case_missing")
        for row in record["observations"]:
            if not row["case"] or "expected" not in row or row["expected"] is None or (
                json.dumps(row["actual"], sort_keys=True) != json.dumps(row["expected"], sort_keys=True)
            ):
                raise ValueError("daily_counterexample")
    if summary["target_met"] is not all(summary["gates"].values()):
        raise ValueError("daily_incomplete")
