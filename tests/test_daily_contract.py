import subprocess

from scripts.phase_contracts import ContractRepositoryContext, check_phase_contract
from scripts.phase_contracts.daily import GATES


def test_daily_requires_live_evidence_and_no_delegated_approval(tmp_path):
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    state = dict(candidate_head=head, gates=dict.fromkeys(GATES), target_met=False,
                 safe_to_merge=False, route_approved=False, full_chain_completed=False)
    context = ContractRepositoryContext(repo_root=root, daily_evidence=tmp_path)

    def valid(**overrides):
        return check_phase_contract("daily_library_v272", {**state, **overrides}, repository_context=context).passed

    assert valid()
    assert not valid(candidate_head="0" * 40)
    assert not valid(target_met=True)
    assert not valid(safe_to_merge=True)
    assert not valid(gates={**state["gates"], "existing": "bad"})
