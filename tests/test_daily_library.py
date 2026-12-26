"""Daily regression cases. No production files, network, credentials or active model."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.app.services import daily, daily_budget as money, daily_gallery as provider
from backend.app.services import daily_projection as graph, daily_worker as worker, daily_local as local
from backend.app.utils import daily_io


@pytest.mark.parametrize("name,want", [
    ("93000128_p3__w_deadbeefdeadbeef__v_abc0000000000000.jpg", ("pending", "93000128", 3)),
    ("93000128_p0.jpg", ("pending", "93000128", 0)),
    ("lovely.png", ("not_applicable", None, None)),
    ("93000128_p1_93000129_p1.jpg", ("conflict", None, None)),
])
def test_prior_does_not_turn_a_bridge_hash_into_a_lookup(name,want):
    assert daily.prior_for_version(name)[:3] == want


def test_lost_source_lease_never_follows_an_alias(tmp_path):
    import os
    import time
    folder = tmp_path / "material"
    folder.mkdir()
    f = folder/"one.jpg"
    f.write_bytes(b"test")
    os.utime(f,(time.time()-90,)*2)
    proof = dict(root=folder,relative=f.name,fingerprint=daily_io.root_identity(folder),
                 size=4,mtime_ns=f.stat().st_mtime_ns)
    assert daily_io.local_digest(proof) == "098f6bcd4621d373cade4e832627b4f6"
    for override in ({"size":3},{"fingerprint":"wrong"},{"relative":"../one.jpg"},{"relative":"one.jpg:meta"}):
        with pytest.raises(OSError):
            daily_io.local_digest({**proof,**override})
    f.write_bytes(b"edit")
    with pytest.raises(OSError):
        daily_io.local_digest(proof)


def test_public_tags_cannot_override_a_negative_or_a_revision(monkeypatch):
    monkeypatch.setattr(graph, "existing_neighbours", lambda db,p:{})
    p=dict(work_id="970012340",page_index=0,tags=["snow","field"],creator_id="7",
           creator_name="same",title="scene")
    decision=dict(disposition="must_link",policy=daily.POLICY,revision="r1",role="character",
                  context="field",identity="A",accepted=True,aliases=["old"])
    def aliases(v,d):
        entries,_=graph.projection(None,p,v,decisions={"snow":d})
        return {k for node,role,k in entries if role=="approved_alias"}
    assert aliases("r1",decision)=={"old"}
    assert not aliases("r2",decision)
    assert not aliases("r1",{**decision,"manual_negative":True})
    assert not aliases("r1",{**decision,"disposition":"cannot_link"})
    assert not aliases("r1",{**decision,"context":"sea"})


def test_unapproved_same_name_does_not_merge(monkeypatch):
    monkeypatch.setattr(graph, "existing_neighbours", lambda db,p:{"alice":{(3,"character","abc"),(4,"character","abc")}})
    def extract(uid):
        p=dict(work_id="970012340",page_index=0,tags=["alice","abc"],creator_id=uid,
               creator_name="same",title="scene")
        entries,counts=graph.projection(None,p,"r1")
        assert counts["pending"]==1
        assert not any(node.startswith("established:") for node,_,_ in entries)
        return {node for node,role,_ in entries if role=="artist"}
    assert extract("88").isdisjoint(extract("89"))


def test_scope_cannot_reuse_another_actor_or_volume():
    binding=dict(database={"oid":1},root_id=1,root_hash="x",root="a",storage_id="b",actor="worker")
    for key in binding:
        assert worker.scope(binding)!=worker.scope({**binding,key:"drift"})


def test_no_external_provider_without_owner_attestation():
    with pytest.raises(provider.ChannelError,match="provider_identity"):
        provider.Gallery({"owner_existing_token":True,"rotation":True})


@pytest.mark.parametrize("bad", [
    "https://127.0.0.1:443", "http://127.0.0.1:99999", "http://127.0.0.1:7897/",
    "http://127.0.0.1:7897@other.invalid", "http://localhost:7897", "", False])
def test_unregistered_provider_routes_fail_closed(bad):
    with pytest.raises(provider.ChannelError, match="provider_identity"):
        provider.checked_proxy(bad)


def test_pinned_route_refuses_system_drift_and_rechecks_pause(monkeypatch):
    import sys
    from contextlib import nullcontext
    system = {"ProxyEnable": 1, "ProxyServer": "127.0.0.1:7897", "AutoConfigURL": ""}
    reg = SimpleNamespace(HKEY_CURRENT_USER=0, OpenKey=lambda *_: nullcontext(),
                          QueryValueEx=lambda _, k: (system[k], 0))
    monkeypatch.setitem(sys.modules, "winreg", reg)
    route = provider.checked_proxy("http://127.0.0.1:7897")
    channel = object.__new__(provider.Gallery)
    channel.proxy, channel.calls, channel.last = route, [], 0
    channel.allowed = lambda: False
    with pytest.raises(provider.ChannelError, match="paused"):
        channel._request("https://oauth.secure.pixiv.net/auth/token", method="POST")
    assert not channel.calls
    system["ProxyServer"] = "127.0.0.1:5678"
    with pytest.raises(provider.ChannelError, match="provider_identity"):
        provider.checked_proxy(route)


def test_first_batch_pins_both_revision_and_length(monkeypatch):
    versions = [{"path_hash":"a"*64,"size_bytes":11,"mtime_ns":t} for t in (32,33)]
    monkeypatch.setattr(worker.sync.core,"manual_sync_execute_max_files_cap",lambda:20)
    monkeypatch.setattr(worker,"trial_count",lambda *a:0)
    monkeypatch.setattr(worker,"sql",lambda *a,**k:SimpleNamespace(
        mappings=lambda:SimpleNamespace(all=lambda:versions)))
    opts=dict(trial={"a"*64:[11,32]})
    assert worker.next_import(None,{"scope":"s"},{"options":opts},0)==versions[:1]
    for bad in ({"a":[11,32]},{str(i).zfill(64):[11,32] for i in range(11)}):
        with pytest.raises(ValueError,match="bad_trial"):
            worker.next_import(None,{"scope":"s"},{"options":{"trial":bad}},0)


@pytest.mark.parametrize("label",["x.jpg",r"C:\private","a@b","https://other","sk-1","12345678","a\nb","../key","X"+"y"*120])
def test_protected_values_blocked_before_reserving(label):
    with pytest.raises(money.BillingBlocked):
        money.request("word",[dict(label=label)])


@pytest.mark.parametrize("kind",money.ROUTE)
def test_official_body_and_cost_ceiling(kind):
    entry=dict(label="purple hair",context="庭院",other="紫发",key="keep-local",file="hidden.jpg")
    body=money.request(kind,[entry])
    assert all(x not in str(body) for x in ("hidden.jpg","keep-local"))
    assert body["tools"]==[] and not body["store"] and body["max_output_tokens"]==money.OUT
    assert body["service_tier"]=="default"
    usage=dict(input_tokens=money.IN,output_tokens=money.OUT,total_tokens=money.IN+money.OUT,
               input_tokens_details=dict(cached_tokens=0,cache_write_12h_tokens=money.IN),
               output_tokens_details=dict(reasoning_tokens=money.OUT))
    model=money.ROUTE[kind]
    assert 0<money.cost(model,usage)<=money.ceiling(model)
    with pytest.raises(money.BillingBlocked):
        money.cost(model,{**usage,"total_tokens":0})


def test_ceil_to_microdollar_and_no_double_charge():
    usage=dict(input_tokens=1,output_tokens=1,total_tokens=2,
               input_tokens_details=dict(cached_tokens=0),output_tokens_details=dict(reasoning_tokens=1))
    assert money.cost("gpt-6-luna",usage)==1
    assert money.cost("gpt-6.2-sol",usage)==12
    assert money.cost("gpt-6.3-astra",usage)==48


def test_cross_month_and_missing_statement():
    at=datetime(2026,12,31,16,0,tzinfo=timezone.utc)
    windows=money.windows(at)
    assert windows["beijing"].month==1 and windows["utc"].month==12
    with pytest.raises(money.BillingBlocked,match="reconciliation_required"):
        money.check_book(None,at)
    for hour in (15,23):
        before=at.replace(hour=hour,minute=59)
        book={k:True for k in ("exclusive","gross","deduplicated","official","balance_confirmed",
              "includes_other_tasks","no_tools","short_context","cache_bounded")}
        book.update(asof=before.isoformat(),valid_until=(before+timedelta(hours=1)).isoformat(),
                    tier="default",project="test",watermark="test",balance=10,limit=money.LIMIT,
                    policy=daily.POLICY,rate_digest=daily.digest(money.RATES))
        for k,start in money.windows(before).items():
            book[k]={"month":start.isoformat(),"already_gross":0}
        with pytest.raises(money.BillingBlocked,match="month_boundary"):
            money.check_book(book,before)


def test_no_completion_credit_for_refusal_truncation_or_untranslated():
    def answer(value):
        return dict(status="completed",output=[dict(type="message",content=[{"type":"output_text","text":
            json.dumps({"items":[dict(index=0,display=value,answer="translation")]})}])])
    assert money.parse_output(answer("冰雪"),1)[0]["display"]=="冰雪"
    for data in (answer("not translated"),dict(status="incomplete"),dict(status="completed",
               output=[dict(type="message",content=[{"type":"refusal"}])])):
        with pytest.raises(money.BillingBlocked):
            money.parse_output(data,1)


@pytest.mark.parametrize("status,review,blocked,alias", [
    ("rejected", True, True, False), ("translated", True, False, False),
    ("translated", False, False, False), ("reviewed", False, False, True),
])
def test_pending_translation_does_not_revoke_context(monkeypatch, status, review, blocked, alias):
    tr = SimpleNamespace(canonical_name="fixture_alice", category="character", source="llm",
                         display_name="样例角色", status=status, needs_review=review)
    db = SimpleNamespace(query=lambda _: SimpleNamespace(filter=lambda *args: [tr]))
    monkeypatch.setattr(local, "_load_static_dict", lambda: {})
    missing = []
    monkeypatch.setattr(local, "queue_terms", lambda db, entries: missing.extend(entries) or {})
    prior = {"fixture_alice": {(8, "character", "fixture_sky")}}
    monkeypatch.setattr(graph, "existing_neighbours", lambda db, page: prior)
    labels, decisions, _ = local.lookup(db, ["fixture_alice"], neighbours=prior)
    assert bool(labels) == alias
    assert bool(decisions) == blocked
    assert any(row[0]=="name" for row in missing) == (not blocked and not alias)
    page = dict(work_id="970012333", page_index=0, tags=["fixture_sky","fixture_alice"])
    results, _ = graph.projection(db, page, "r1", labels, decisions)
    assert any(node=="established:8" for node, _, _ in results) == (not blocked)


def test_wd_inheritance_never_recaptures_other_modifications(monkeypatch):
    stamp = datetime(2026,12,15,tzinfo=timezone.utc)
    owner = {"live":False,"facts":{"own_tags":[{"tag":i,"stamp":stamp.isoformat()} for i in (1,2,3)]}}
    received = []
    monkeypatch.setattr(local, "row", lambda *args,**kwargs:owner)
    monkeypatch.setattr(local, "sql", lambda *args,**kwargs:SimpleNamespace(
        all=lambda:[(2,stamp),(3,stamp+timedelta(seconds=1))]))
    monkeypatch.setattr(local, "change", lambda *args,facts: received.append(facts))
    v = dict(media_id=42, scope="test", content_hash="abc", facts={}, version="later")
    local.inherit_tag_ownership(None,v)
    assert received[0]["own_tags"] == [owner["facts"]["own_tags"][1]]
    owner["live"]=True
    local.inherit_tag_ownership(None,v)
    assert len(received)==1


def test_pending_tasks_are_filtered_by_consumer_before_pagination(monkeypatch):
    reads = []
    def execute(db, query, **params):
        reads.append((query,params))
        return SimpleNamespace(mappings=lambda:SimpleNamespace(all=lambda:[]))
    monkeypatch.setattr(local, "sql", execute)
    local.active_terms(None, "test")
    local.active_terms(None, "test", routes={"relation":"test"})
    local.active_terms(None, "test", ready=True)
    for query, _ in reads:
        assert query.index("ANY(:routes)") < query.index("LIMIT 256")
        assert query.index("{context,other}") < query.index("LIMIT 256")
    assert reads[0][1]["routes"] == ["word","name"]
    assert reads[1][1]["routes"] == ["relation"]
    assert reads[2][1]["resolved"] and reads[2][1]["states"] == ["ready"]


def test_only_additive_install():
    ddl=(Path(__file__).resolve().parents[1]/"backend/app/daily.sql").read_text().upper()
    assert ddl.count("CREATE TABLE PUBLIC.VIOLET_DAILY_")==6
    assert all(word not in ddl for word in ("DROP ", "DELETE ","ALTER TABLE","TRUNCATE "))
    assert "LOCK_TIMEOUT = '1200MS'" in ddl
