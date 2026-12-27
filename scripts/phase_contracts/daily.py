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


CASES_275 = {**{k:v for k,v in CASES_274.items() if k not in ("trial","budget","cloud_live","restore")},
    "restore": ("same_cut","no_ddl","restored_counts"),
    "budget": ("dual_month","regroup","unknown","restart_once","project_limit","no_unsafe_charge"),
    "format": ("suffix_union","heic_excluded","jfif_local","jfif_cloud","byte_dedup","preview","invalid"),
    "cloud_live": ("older_new","history_first","whole_file","immutable","groups","reuse","rolling_limits"),
    "projection": ("failure_injected","last_good","negative_retained","repair_once","page_isolation"),
    "inference": ("official","usage","quality","real_write","real_recall","restart","controls"),
}
GATES_275=tuple(CASES_275)


CASES_276 = {**CASES_275,
    "restore": ("same_cut","rollback_ddl","restored_counts"),
    "census": ("before_dispatch","partition","versions","four_cells","bridge","mechanisms","delta"),
    "supplement": ("old_without_live","reuse","current_source","multi","correction","negative","work_scope",
                   "source_delta","original_search","recall","later_real_source"),
    "continuity": ("wd_transfer","unknown_spend","restart","user_stop","queue_separate","no_legacy_loss"),
}
GATES_276 = tuple(CASES_276)


def verify(summary, context, *, current=False, grouped=False, library=False):
    if not context or not context.daily_evidence:
        raise ValueError("daily_evidence_required")
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=context.repo_root, text=True).strip()
    required = GATES_276 if library else GATES_275 if grouped else GATES_274 if current else GATES
    if library and summary.get("task_sha256") != "52af27f6161b8c85f3b81cbbcf77898a886f09e906a33ba480e92bdbe174addc":
        raise ValueError("daily_task")
    want = CASES_276 if library else CASES_275 if grouped else CASES_274
    if grouped and summary.get("task_sha256") != "03ef10353a39f5862641f1aee60995803856318dccb42040c3d065b9dd7d60c3":
        raise ValueError("daily_task")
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
        if current or grouped or library:
            cases = {row["case"]:row for row in record["observations"]}
            if (len(cases)!=len(record["observations"]) or not set(want[gate]).issubset(cases)
                    or any(cases[k]["expected"] is not True for k in want[gate])):
                raise ValueError("daily_case_missing")
        for row in record["observations"]:
            if not row["case"] or "expected" not in row or row["expected"] is None or (
                json.dumps(row["actual"], sort_keys=True) != json.dumps(row["expected"], sort_keys=True)
            ):
                raise ValueError("daily_counterexample")
    if summary["target_met"] is not all(summary["gates"].values()):
        raise ValueError("daily_incomplete")
