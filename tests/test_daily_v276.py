"""R17 source ownership and provider boundaries. No network or media."""
import pytest
from backend.app.services import daily_library as lib, daily_evidence as evidence, daily_lexicon as zh
from backend.app.services.daily import digest
from scripts.phase_contracts.daily import CASES_276

@pytest.mark.parametrize("stem,expected",[
    ("12345678_p2",("12345678",2)),("illust_12345678",("12345678",-1)),
    ("pixiv12345678",("12345678",-1)),("123456_p0",("123456",0)),
    ("12345678",None),("12345678 (1)",None),
    ("12345678_p2-20261115-123456-abcdefabcdef",("12345678",2)),
    ("12345678-20261115-123456-abcdefabcdef",None),
    ("12345678_p2__w_abcdefabcdefabcd__v_bcdefabcdefabcde",("12345678",2)),
    ("12345678__w_abcdefabcdefabcd__v_bcdefabcdefabcde",None),
    ("IMG_20261227",None),("20261227",None),("12345678_p2_23456789_p0",None),
    ("IMG_0001",None),("20261227_p3",("20261227",3)),
    ("12345678_p2_1688888888.234533_1",("12345678",2)),
    ("12345678_p1_12345678_p2",None),("12345678_p2-20261345-123456-abcdefabcdef",None),
    ("pixiv12345678_p9 (2)",("12345678",9)),("12345678_p1_333333333",None),
    ("pixiv12345678-20261113-114511",("12345678",-1)),
])
def test_exact_marker(stem,expected):
    guess=evidence.filename(stem+".jFiF")
    assert (guess[1:3] if guess[1] else None)==expected
    assert (evidence.prior_for_version(stem+".jpeg")[0]=="pending")==bool(expected and expected[1]>=0)

def media(**kw):
    fields=dict(id=5,hash="test",filename="picture.jpg",path="",source="",file_size=40,
                records=[],daily=[],dynamic=[])
    return {**fields,**kw}

def alias(name,content="test"):
    return dict(relative_path=name,content_hash=content,file_size=40)

def test_history_has_no_live_requirement_and_no_borrowed_pages():
    w="12345678"
    link="https://www.pixiv.net/artworks/"+w
    assert set(lib.claims(media(path="sub/12345678_p2.jpg"),{})[1])=={(w,2)}
    assert set(lib.claims(media(source=link),{})[1])=={(w,-1)}
    assert not lib.claims(media(source=link.replace(".net/",".net.example/")),{} )[1]
    record=dict(work=w,page=1,status="observed",bound=True,source_url=link)
    assert lib.claims(media(records=[record]),{})==("existing",{})
    m=media(records=[record],dynamic=[alias("12345678_p2.jpg"),alias("21234567_p4.jpg"),
                                      alias("12345555_p1.jpg","wrong")])
    assert set(lib.claims(m,{})[1])=={(w,2),("21234567",4)}
    assert lib.claims(m,{})[1][w,2]["state"]=="pending"
    record["bound"]=False
    assert lib.claims(media(filename=w+"_p1.jpg",records=[record]),{})[1][w,1]["state"]=="pending"
    assert lib.claims(media(source=link,filename="22345678_p1.png"),{})[1][w,-1]["state"]=="conflict"

def test_denials_and_old_failure_outrank_cache():
    for status,expected in [("terminal_remote_unavailable","old_unavailable"),("rejected","denied")]:
        record=dict(work="12345678",page=1,status=status)
        m=media(filename="12345678_p1.jpg",records=[record])
        proof=lib.claims(m,{"cache":{"12345678":{"1":{}}}})[1]["12345678",1]
        assert proof["state"]==expected
    assert not lib.claims(media(filename="12345678_p1.HEIC"),{})[1]
    assert not lib.claims(media(),{"bridge":{"5":[dict(name="12345678_p2.jpg",size=40,
                                      hash="bad",receipt=True)]}})[1]

def test_grant_and_switches():
    g=dict(actor="violet-daily",storage="volume",scope="scope",root="folder",root_id=3,generation=9,
           release="release",site_version=17,authority=lib.daily_cloud.AUTH)
    a=dict(g,mode="incremental_pixiv",input=digest({}),attempts=digest({}))
    b=dict(g,library=a,hydration=g,storage_id=g["storage"],isolated=True)
    c=dict(enabled=True,paused=False,scope=g["scope"],release=g["release"],generation=9,
           options=dict(source=True,library_mode="running",library_grant=digest(a)))
    assert lib.authorized(b) and lib.admitted(b,c)
    assert not lib.admitted(b,dict(c,paused=True))
    assert not lib.admitted(b,dict(c,generation=8))
    assert not lib.admitted(b,dict(c,options=dict(c["options"],source=False)))
    assert not lib.authorized(dict(b,history={"12345678":1}))
    assert not lib.authorized(dict(b,library=dict(a,site_version=14)))
    assert not lib.authorized(dict(b,library=dict(a,root_id=4)))
    assert "history_first" in CASES_276["cloud_live"]

def test_source_reading_preserves_context():
    assert zh.reading("VTuber",None,None,[],[])[0]=="虚拟主播"
    assert zh.reading("Herta",None,None,[],[])[0] is None
    assert zh.reading("Ganyu",None,None,["原神"],[])[0]=="甘雨"
    assert zh.reading("Ganyu",None,None,["原神","蓝天","蔚蓝档案"],[])[0] is None
