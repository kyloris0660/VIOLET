"""Site 14 counterexamples. No external requests or real images."""
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import stat
import subprocess

from PIL import Image
import pytest

from backend.app.services import daily_cloud as cloud, daily_inventory as inv, daily_budget as cost
from backend.app.utils.daily_io import verify_jfif
from scripts.phase_contracts import ContractRepositoryContext, check_phase_contract
from scripts.phase_contracts.daily import GATES_275


def test_reading_uses_only_linked_review_results():
    from backend.app.services import daily_projection as projection
    held = {"status":"awaiting_budget", "relation":"cannot_link"}
    readings = {"Blue Sky":dict(held), "雲":dict(held), "別":dict(held),
                "空":{"status":"translated","display":"天空","origin":"manual"}}
    linked = [("word", "blue_sky", "needs_review"), ("name","雲","needs_review"),
              ("relation","別","needs_review"), ("name","空","needs_review")]
    current = projection._current_readings(readings, linked)
    assert current["Blue Sky"] == current["雲"] == dict(held, status="needs_review")
    assert current["別"] == held and current["空"] == readings["空"]
    assert readings["Blue Sky"] == held
    assert projection._current_readings(readings, []) == readings


def test_review_is_not_waiting_for_a_request():
    from backend.app.routes.daily import _progress_item
    x = dict(stages={"source_translation":"awaiting_budget","translation":"awaiting_budget"},
             source_pending=["u","v"], local_pending=["w"])
    result = _progress_item(x, {"u":"needs_review","v":"needs_context","w":"needs_review"})
    assert result == {"stages":{"source_translation":"needs_review","translation":"needs_review"}}
    assert _progress_item(x, {"u":"needs_review","v":"awaiting_budget"})["stages"] == x["stages"]
    assert _progress_item(x, {"u":"needs_review"})["stages"] == x["stages"]
    assert _progress_item(x, {"u":"needs_context","v":"needs_context"})["stages"]["source_translation"] == "needs_context"
    retry = dict(x, stages={"source_translation":"retry"})
    assert _progress_item(retry, {"u":"needs_review","v":"needs_review"})["stages"] == retry["stages"]


def test_explicit_daily_work_is_not_a_bare_name():
    from backend.app.services import source_assertion_search_service as search
    for value in ("薄雪（夜空）", "薄雪_(夜空)", "薄雪 (夜空)"):
        keys = search._daily_filter_keys({value}, {"薄雪", "薄雪(庭院)"})
        assert "薄雪(夜空)" in keys
        assert not {"薄雪", "薄雪(庭院)"} & keys
    assert search._daily_filter_keys({"薄雪"}, {"薄雪", "薄雪别称"}) == {"薄雪", "薄雪别称"}


def test_model_repetition_is_not_a_translation(monkeypatch):
    from types import SimpleNamespace
    from backend.app.services import daily_local as local
    monkeypatch.setattr(local, "dictionary", lambda db, words: ({}, set()))
    monkeypatch.setattr(local, "is_display_alias_manually_revoked", lambda label: False)
    same = SimpleNamespace(kind="word", original="浅葱色", status="ready",
                           result={"display":"浅葱色","origin":"model"})
    monkeypatch.setattr(local, "queue_terms", lambda db, entries: {"key": same})
    report = {}
    known, _, pending = local.lookup(None, ["浅葱色"], work="12345", readings=report)
    assert not known and not pending
    assert report["浅葱色"]["status"] == "needs_review"
    assert "display" not in report["浅葱色"]


def test_public_work_names_do_not_merge_homonyms():
    from backend.app.services import daily_lexicon as lex
    assert lex.reading("ステラソラ", None, None, [], set())[0] == "星塔旅人"
    assert lex.reading("ミスティ(ステラソラ)", "ミスティ", "ステラソラ", [], set())[0] == "雾语（星塔旅人）"
    assert lex.reading("ミスティ(別作)", "ミスティ", "別作", [], set())[0] is None
    assert lex.reading("NevernessToEverness", None, None, [], set())[0] == "异环"


def test_responses_usage_cache_lifetimes_must_reconcile():
    usage = dict(input_tokens=252, output_tokens=125, total_tokens=377,
                 input_tokens_details=dict(cached_tokens=0, cache_write_tokens=0,
                     cache_write_tokens_details=dict(ttl_30m_tokens=0, ttl_12h_tokens=0)),
                 output_tokens_details=dict(reasoning_tokens=0))
    assert cost.cost("gpt-6-luna", usage) == 88
    details = dict(cached_tokens=4000, cache_write_tokens=7000,
                   cache_write_tokens_details=dict(ttl_30m_tokens=3000, ttl_12h_tokens=4000))
    usage.update(input_tokens=12000, output_tokens=0, total_tokens=12000, input_tokens_details=details)
    assert cost.cost("gpt-6-luna", usage) == 1515
    for bad in (dict(cache_write_tokens=0), dict(cache_write_30m_tokens=3000),
                dict(cache_write_tokens_details={"ttl_30m_tokens": 7000}),
                dict(cache_write_tokens_details={"ttl_30m_tokens": False, "ttl_12h_tokens": 7000}),
                dict(cached_tokens=5001), dict(extra_fee=1)):
        with pytest.raises(cost.BillingBlocked):
            cost.cost("gpt-6-luna", dict(usage, input_tokens_details={**details, **bad}))


def test_currency_gate_uses_project_windows_only():
    t=datetime(2026,12,5,12,tzinfo=timezone.utc)
    book=dict(project="VIOLET",limit=cost.LIMIT,unit="micro-USD",rate_digest=cost.digest(cost.RATES),
              policy=cost.POLICY,schema=cost.digest(cost.SCHEMA),other_pending=0,
              other={"utc":{"2026-12":6_100_000},"beijing":{}})
    cost.check_book(book,t)
    for bad in (dict(other_pending=-1),dict(limit=cost.LIMIT+1),dict(schema="x")):
        with pytest.raises(cost.BillingBlocked):
            cost.check_book({**book,**bad},t)


def test_rebatch_or_route_cannot_recharge_or_spend_private_identifiers():
    items=[dict(label="unicorn",key="private",language="en")]
    assert len({cost.semantic_key("word",items[0],m,m) for m in cost.RATES})==1
    assert "private" not in json.dumps(cost.request("word",items))
    with pytest.raises(cost.BillingBlocked):
        cost.request("word",[dict(label="file:///tmp/private")])
    data=dict(status="completed",output=[dict(type="message",content=[dict(type="output_text",
        text=json.dumps(dict(items=[dict(index=i,answer="translation",display=n)
                    for i,n in enumerate(["独角兽","bad"])])))])])
    assert cost.parse_output(data,2,partial=True)[1] is None
    assert cost.parse_output(data,2,partial=True)[0]["display"]=="独角兽"


def test_jfif_past_extension_and_heic_before_metadata():
    for extension in (".jfif",".JFiF"):
        assert inv.classify("x"+extension,stat.S_IFREG,0,32,1,"1",0,10)=="local"
    for attrs in (0, inv.RECALL):
        assert inv.classify("x.HEIC",stat.S_IFREG,attrs,0,0,None,0,10)=="heic_excluded"
    assert ".jfif" not in inv.SUPPORTED_EXTENSIONS
    data=io.BytesIO()
    Image.new("RGB",(32,32)).save(data,format="JPEG")
    verify_jfif(data,len(data.getvalue()))
    for raw in (b"JFIF"+b"x"*100,data.getvalue()[:-16]):
        with pytest.raises(OSError):
            verify_jfif(io.BytesIO(raw),len(raw))


def test_independent_groups_not_legacy_attempt_counter():
    opts=dict(cloud_turn=1024,cloud_step="running",cloud_groups=["older"],cloud_probes=["a"*64],
              hydration=True,released=True,validated_release="head",**{"import":True})
    c=dict(enabled=True,paused=False,options=opts)
    assert cloud.admitted(c,"head")==(["older"],["a"*64])
    assert cloud.admitted(c,"other")==([],[])
    assert cloud.admitted({**c,"paused":True},"head")==([],[])
    opts["cloud_groups"].append("unproven")
    assert cloud.admitted(c,"head")==([],[])
    assert cloud.group("historical_gap",dict(rel="i.jpg",ns=1),1,2)=="history"
    assert cloud.group("new",dict(rel="i.jFif",ns=1),0,2)=="jfif"


def test_task_specific_delivery_cannot_claim_missing_controls(tmp_path):
    root=Path(__file__).resolve().parents[1]
    head=subprocess.check_output(["git","rev-parse","HEAD"],cwd=root,text=True).strip()
    context=ContractRepositoryContext(repo_root=root,daily_evidence=tmp_path)
    summary=dict(candidate_head=head,safe_to_merge=False,full_chain_completed=False,route_approved=False,
                 target_met=False,task_sha256=cloud.PREVIOUS_AUTH,gates=dict.fromkeys(GATES_275))
    def valid(**options):
        return check_phase_contract("daily_library_v275",{**summary,**options},repository_context=context).passed
    assert valid() and not valid(target_met=True) and not valid(route_approved=True)
    assert not valid(task_sha256="0"*64) and not valid(gates={})


def test_sqlalchemy_does_not_interpret_literal_json_as_parameters():
    import ast
    from sqlalchemy import text
    for path in Path(cloud.__file__).parent.glob("daily*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node,ast.Constant) and isinstance(node.value,str) and "::jsonb" in node.value:
                assert not {"true","false","null"}.intersection(text(node.value).compile().params), path.name
