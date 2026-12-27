"""V27.4 admission, recovery, semantic and rolling cost counterexamples. No network."""
import hashlib
import io
import re
import json
import os
from pathlib import Path
import stat
import time

from PIL import Image
import pytest

from backend.app.services import daily, daily_cloud as cloud, daily_inventory as inv, daily_local as local
from backend.app.services import daily_lexicon as lex, daily_projection as graph, daily_budget as cost
from backend.app.services import daily_load as load
from backend.app.utils import daily_handles as handles
from backend.app.utils.bounded_source_io import SourceIOWorker, SourceMetadataError
from scripts.phase_contracts import ContractRepositoryContext, check_phase_contract
from scripts.phase_contracts.daily import GATES_274

ROOT = Path(__file__).resolve().parents[1]


# Historical V27.4 decision replay. This logic is not used for V27.5 admissions.
def trial_allowed(step, names, release, verified, attempts):
    """One live canary, then at most ten dispatches including proven missing records.

    A file the provider explicitly cannot locate is not a successful canary.
    Preserve its debit across releases. Only a new, individually named file may
    replace it before the first success. No automatic retries during a trial.
    """
    if step not in ("one", "ten") or not isinstance(names, list):
        return False
    if not 1 <= len(names) <= (1 if step == "one" else 10) or len(attempts) >= 10:
        return False
    if not all(isinstance(k, str) and re.fullmatch("[a-f0-9]{64}", k) for k in names):
        return False
    if len(set(names)) != len(names):
        return False
    previous = set()
    passed = False
    for a in attempts:
        previous.add(a["version"])
        if a["status"] == "published" and a["release"] == release:
            passed = True
        elif not (a["status"] == "failed" and a["missing"] is True):
            return False
    if step == "one":
        return not passed and names[0] not in previous
    return passed and verified == release and previous.issubset(names)


def test_one_success_before_fanout_and_no_new_allowance_on_release_change():
    first, second = "a"*64, "b"*64
    missing = dict(version=first, release="before", status="failed", missing=True)
    success = dict(version=second, release="now", status="published", missing=False)
    check = trial_allowed
    assert check("one", [first], "now", None, [])
    assert not check("one", [first,second], "now", None, [])
    assert not check("one", [first], "now", None, [missing])
    assert check("one", [second], "now", None, [missing])
    for status in ("unknown", "staged", "cancelled", "reserved", "failed"):
        pending = dict(missing,status=status,missing=False)
        assert not check("one", [second], "now", None, [pending])
        assert not check("ten", [first,second], "now", "now", [pending,success])
    assert not check("ten", [first,second], "now", "now", [missing])
    assert not check("one", [first], "now", None, [success])
    assert not check("ten", [second], "now", "now", [missing,success])
    assert not check("ten", [first,second], "now", "before", [missing,success])
    assert not check("ten", [first,second], "now", "now", [dict(success,release="before")])
    assert check("ten", [first,second], "now", "now", [missing,success])
    assert not check("ten", [first,second], "now", "now", [missing]*9+[success])
    assert not check("one", [second], "now", None, [missing]*10)


@pytest.mark.parametrize("code,reason", [(389,"cloud_request_failed"), (388,"provider_offline"),
    (366,"cloud_properties"),(395,"access_denied"),(426,"read_timeout"),(398,"cancelled")])
def test_provider_failure_is_not_an_offline_diagnosis(code,reason):
    assert cloud.failure_code(SourceMetadataError({"winerror":code,"message":"not public"})) == reason


def test_gallery_initial_request_waits_for_results_listener():
    base = (ROOT/"frontend/templates/base.html").read_text(encoding="utf-8")
    index = (ROOT/"frontend/templates/index.html").read_text(encoding="utf-8")
    assert '<script defer src="/static/js/daily.js?' in base
    assert '<script defer src="/static/js/gallery.js?' in index


def test_revoked_page_does_not_block_local_classification(monkeypatch):
    from backend.app.services import daily_worker as worker

    seen = []
    def probe(db, stmt, **params):
        assert "state='downstream' OR (:is_local AND state='attention')" in stmt
        seen.append(params["is_local"])
        if params["is_local"]:
            assert "stages->>'local' IN ('pending','retry')" in stmt
            return {"stages": {"local": "pending", "source": "page_mismatch"}}

    monkeypatch.setattr(worker, "row", probe)
    assert worker.pick(None, {"scope": "test"}, "local")
    assert worker.pick(None, {"scope": "test"}, "source") is None
    assert seen == [True, False]


def test_no_payload_for_placeholders_and_links():
    def label(name, attrs=0, mode=stat.S_IFREG, tag=0, length=2):
        return inv.classify(name,mode,attrs,length,1,"11",tag,10)
    assert label("cloud.jpg",0x400020)=="cloud"
    assert label("cloud.MOV",0x400020)=="unsupported"
    assert label("hidden.JPG",0x400022)=="hidden"
    assert label("folder",0x400010,stat.S_IFDIR)=="cloud_directory"
    assert label("link.jpg",0x400,tag=0xA000000C)=="reparse"
    assert label("ready.jpg")=="local"
    assert label("cloud.jpg",0x400,tag=0x9000201A)=="cloud"
    assert label("oversize.jpg",0x400020,length=inv.MAX_FILE+1)=="size"
    assert label("empty.jpg",0x400020,length=0)=="size"


@pytest.mark.parametrize("part",["..",".hidden","x:stream",r"x\file","x/y","file ","x.",""])
def test_unsafe_relative_name(part):
    with pytest.raises(OSError):
        handles._part(part)


@pytest.mark.skipif(os.name!="nt",reason="Windows directory worker")
def test_bad_subtree_keeps_health_and_resumes_without_recall(monkeypatch):
    history=[]
    class Metadata:
        def call(self,op,*args,**kw):
            history.append(op)
            assert op in ("daily_open","daily_page","daily_root")
            if op=="daily_root":
                return "pin"
            if op=="daily_open":
                self.rel=args[2]
                if self.rel=="inaccessible":
                    raise SourceMetadataError({"message":"blocked"})
                self.page=[("ok.png",stat.S_IFREG,0,3,1,"11",0),
                       ("inaccessible",stat.S_IFDIR,0,1,1,"22",0),
                       ("next",stat.S_IFDIR,0,1,1,"33",0)] if not self.rel else [
                       ("other.jpg",stat.S_IFREG,0x400020,3,1,"44",0)]
            else:
                page,self.page=self.page,[]
                return page
        def close(self):
            pass
    _,counts,items,debt=inv.inventory(Path("X:/synthetic"),"pin",lambda:False,worker_factory=Metadata)
    assert counts["local"]==1 and counts["cloud"]==1 and len(items)==4
    assert counts["source_payload_bytes"]==0 and debt==[("inaccessible",["22"])]
    monkeypatch.setattr(inv,"MAX_OPERATIONS",4)
    _,counts,items,debt=inv.inventory(Path("X:/synthetic"),"pin",lambda:False,worker_factory=Metadata)
    assert counts["budget_stop"]==1 and counts["local"]==1 and len(debt)==2
    monkeypatch.setattr(inv,"MAX_OPERATIONS",50)
    _,counts,items,residue=inv.inventory(Path("X:/synthetic"),"pin",lambda:False,cursor=debt,worker_factory=Metadata)
    assert counts["cloud"]==1 and len(residue)==1


def _hang(pipe):
    pipe.recv()
    time.sleep(20)


@pytest.mark.parametrize("cancelled,expected",[(False,"read_timeout"),(True,"cancelled")])
def test_worker_interrupt_reaps_child(cancelled,expected):
    worker=SourceIOWorker(worker_target=_hang)
    try:
        with pytest.raises(SourceMetadataError) as error:
            worker.call("synthetic",timeout=1,cancelled=lambda:cancelled)
        assert error.value.diagnostic["reason"]==expected and error.value.diagnostic["worker_terminated"]
        assert worker.process is None
    finally:
        worker.close()


def test_old_failures_and_missing_copy():
    m=dict(size=10,ns=5,fid="17",kind="cloud")
    old=dict(file_size=10,mtime_ns=5,media_id=9,app_size=10)
    assert inv.verdict(m,old,"valid")=="reuse"
    assert inv.verdict(m,old,"missing")=="restore"
    assert inv.verdict(m,old,"thumb_review")=="binding_review"
    assert inv.verdict(m,{**old,"mtime_ns":4},"valid")=="identity_review"
    assert inv.verdict(m,None,"unbound")=="unregistered"
    old.update(media_id=None,recovery={"file_version":{"file_size":10,"mtime_ns":5},
        "version_failure_run_ids":[2,3]}, attempts=[dict(sync_run_id=x,sz="10",ns="5") for x in [1,2]])
    assert inv.previous(old,m)==(3,False) and inv.verdict(m,old,"unbound")=="exhausted"
    assert inv.verdict({**m,"ns":6},old,"unbound")=="historical_gap"


def test_no_authority_by_default_and_rolling_limits():
    assert not cloud.authority({}) and not cloud.enabled({"enabled":True,"paused":False,"options":{}})
    usage=dict(total=6999,bytes=cloud.BYTES-7,future=False)
    assert cloud.allowance(usage,7,1,1) is None
    assert cloud.allowance(usage,8,1,1)=="rolling_limit"
    assert cloud.allowance({**usage,"total":7000},1,1,1)=="rolling_limit"
    assert cloud.allowance({**usage,"future":True},1,1,1)=="clock_or_accounting"
    assert cloud.allowance(usage,1,2,1)=="attempts_exhausted"
    assert cloud.allowance(usage,0,1,1)=="invalid_length"
    assert cloud.allowance(usage,inv.MAX_FILE+1,1,1)=="invalid_length"


def test_decode_eof_and_both_digests(tmp_path):
    buf=io.BytesIO()
    Image.new("RGB",(50,50),"#586485").save(buf,format="PNG")
    raw=buf.getvalue()
    target=tmp_path/"a.png"
    got=handles.whole(io.BytesIO(raw).read,target,len(raw))
    assert got["sha256"]==hashlib.sha256(raw).hexdigest() and got["decoded"]==1 and got["eof"]
    assert got["md5"]==hashlib.md5(raw,usedforsecurity=False).hexdigest()
    for i,(data,n) in enumerate([(raw[:-10],len(raw)),(raw+b"x",len(raw)),(b"no",2)]):
        with pytest.raises(OSError):
            handles.whole(io.BytesIO(data).read,tmp_path/f"bad{i}.png",n)
    with pytest.raises(FileExistsError):
        handles.whole(io.BytesIO(raw).read,target,len(raw))


def test_context_reuse_and_negative_are_mutually_exclusive(monkeypatch):
    old={"alice":{(7,"character","sky")}}
    pending=[]
    monkeypatch.setattr(local,"dictionary",lambda *a:({"alice":("错误","static")},set()))
    monkeypatch.setattr(local,"queue_terms",lambda db,entries:pending.extend(entries) or {})
    monkeypatch.setattr(graph,"existing_neighbours",lambda *a:old)
    readings={}
    words=["Alice","Sky"]
    labels,decisions,_=local.lookup(None,words,work="890012345",revision="r",neighbours=old,readings=readings)
    assert "Alice" not in labels and readings["Alice"]["relation"]=="reused"
    assert not any(e[0]=="relation" for e in pending)
    assert any(e[0]=="name" and e[2]["context"]=="sky" for e in pending)
    p=dict(work_id="890012345",page_index=0,tags=words)
    entries,counts=graph.projection(None,p,"r",labels,decisions)
    assert counts["reused"]==1 and any(n=="established:7" for n,_,_ in entries)
    entries,counts=graph.projection(None,{**p,"tags":["Alice","Garden"]},"r")
    assert counts["pending"]==1 and not any(n=="established:7" for n,_,_ in entries)
    raw="Alice(Sky)"
    entries,counts=graph.projection(None,{**p,"tags":[raw]},"r",decisions={graph.key(raw):{"disposition":"cannot_link"}})
    assert counts["cannot_link"]==1 and counts["pending"]==0
    assert not graph.resolution({(7,"character","Sky")},"Garden",["Sky","Garden"])
    pending.clear()
    _,negative,_=local.lookup(None,[raw],work="890012345",revision="r",neighbours=old,negatives=[raw])
    assert negative[graph.key(raw)]["disposition"]=="cannot_link"
    assert not any(e[0]=="relation" for e in pending)
    assert any(label==raw for label,_ in entries.values())


def test_scoped_lexicon_and_manual_withdrawal(monkeypatch):
    assert lex.reading("ロビン","ロビン",None,["崩壊スターレイル"],set())[0]=="知更鸟"
    assert lex.reading("ロビン","ロビン",None,["原神"],set())[0] is None
    assert lex.reading("ロビン","ロビン",None,["原神","崩壊スターレイル"],set())[0] is None
    assert lex.reading("zzz","zzz",None,["絶区零","ゼンゼロ"],set())[0]=="绝区零"
    assert lex.reading("zzz","zzz",None,["outdoors"],set())[0] is None
    assert lex.needs_context("Phoenix")
    assert lex.language("青い空")=="ja" and lex.language("未詳")=="und"
    monkeypatch.setattr(local,"dictionary",lambda *a:({},set()))
    monkeypatch.setattr(local,"queue_terms",lambda db,entries:{} if not entries else pytest.fail("requeued"))
    report={}
    labels,decisions,missing=local.lookup(None,["黒髪"],work="890012340",readings=report,
        edits={"黒髪":{"action":"withdraw"}})
    assert not labels and not decisions and not missing and report["黒髪"]["status"]=="withdrawn"


def test_inference_key_uses_context_not_tracking_or_page():
    a=dict(key="local ref",label="Alice",context="Sky",language="en")
    model=cost.ROUTE["name"]
    def ck(**params):
        return cost.semantic_key("name",{**a,**params},model,model)
    assert ck()==ck(key="different") and ck()!=ck(context="Garden")
    assert ck()!=ck(language="und")
    for k in ("name","relation","dispute"):
        with pytest.raises(cost.BillingBlocked):
            cost.request(k,[dict(label="Alice")])
    for model in ["gpt-6.1-terra","gpt-6.2-sol"]:
        payload=cost.request("name",[a],model=model)
        assert payload["reasoning"]["effort"]=="low" and "local ref" not in str(payload)
    item=dict(index=0,display="青い空",answer="translation")
    with pytest.raises(cost.BillingBlocked):
        cost.parse_output(dict(status="completed",output=[dict(type="message",
            content=[dict(type="output_text",text=json.dumps({"items":[item]}))])]),1)


def test_two_consecutive_search_windows(monkeypatch):
    from collections import OrderedDict
    monkeypatch.setattr(load,"_groups",OrderedDict())
    monkeypatch.setattr(load,"_level",0)
    monkeypatch.setattr(load,"_until",0)
    clock=[2.]
    monkeypatch.setattr(load.time,"monotonic",lambda:clock[0])
    for _ in range(3):
        load.sample("same",1)
    load.importing()
    for _ in range(5):
        load.sample("same",1.35)
    assert load.profile({})==(2,.18)
    load.sample("same",1.35)
    assert load.profile({})==(1,.36)
    clock[0]+=22
    load.importing()
    for _ in range(3):
        load.sample("same",1.1)
    assert load.profile({})==(2,.18)


def test_additive_schema_and_wrong_contract_cannot_claim_all(tmp_path):
    import subprocess
    sql=(ROOT/"backend/app/daily_v274.sql").read_text().upper()
    assert sql.count("CREATE TABLE PUBLIC.VIOLET_DAILY_")==3
    assert all(x not in sql for x in ("DROP ","ALTER TABLE","TRUNCATE ","DELETE "))
    head=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
    context=ContractRepositoryContext(repo_root=ROOT,daily_evidence=tmp_path)
    summary=dict(candidate_head=head,safe_to_merge=False,full_chain_completed=False,route_approved=False,
                 target_met=False,task_sha256="e21eeeaeba103bc18db8f4857de2d8d43d001cd37b9b1c03c643d2bba3d2bb8c",gates=dict.fromkeys(GATES_274))
    def valid(**options):
        return check_phase_contract("daily_library_v274",{**summary,**options},repository_context=context).passed
    assert valid() and not valid(target_met=True) and not valid(route_approved=True)
    assert not valid(task_sha256="0"*64)
    raw=json.dumps(dict(gate="inventory",candidate_head=head,
                   observations=[dict(case="none",actual=True,expected=True)])).encode()
    (tmp_path/"inventory.json").write_bytes(raw)
    assert not valid(gates={**summary["gates"],"inventory":hashlib.sha256(raw).hexdigest()})
