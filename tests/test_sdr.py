from app.models import Extraction, Judgment
import pytest
from fastapi.testclient import TestClient

from app import company, extract
from app.main import app
from app.models import Fact

client = TestClient(app)
sample = "销售：您准备下周买吗？\n客户：我们叫青松家居，在杭州做全屋定制，设计部大概15个人，出图慢，想换软件，下周准备买，能安排演示吗？预算几万可以接受，我是老板。"


@pytest.fixture(autouse=True)
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("SDR_DB", str(tmp_path / "db"))
    monkeypatch.delenv("SDR_LLM_KEY", raising=False)
    monkeypatch.delenv("SDR_SEARCH_URL", raising=False)


def analyze(text=sample, **extra):
    r = client.post("/analyze", json=dict(text=text, **extra))
    assert r.status_code == 200, r.text
    return r.json()


def seed(name="杭州青松家居有限公司"):
    assert client.post(
        "/enterprises",
        json=dict(name=name, aliases=["青松家居"], area="杭州", source="演示"),
    ).is_success


def test_high():
    seed()
    data = analyze()
    lead = data["lead"]
    assert lead["intent_level"] == "high" and lead["shejishi"] == "15"
    assert lead["company_name"] == "杭州青松家居有限公司"
    assert all(
        f["quote"] in data["turns"][f["turn"] - 1]["text"] for f in data["evidence"]
    )


def test_ambiguous():
    seed()
    seed("杭州青松家居设计有限公司")
    assert analyze()["lead"]["company_name"] is None


def test_rejected():
    seed()
    d = analyze("销售：杭州青松家居有限公司？\n客户：那就不是的嘛，我不买。")
    assert d["company"]["excluded"] and not d["company"]["candidates"]
    assert d["lead"]["intent_level"] == "low"


@pytest.mark.parametrize(
    "msg",
    [
        "0 。\n24 。",
        "销售：下周买吗？\n客户：嗯嗯。",
        "客户：我要换绑手机号，账号到期了。",
    ],
)
def test_unknown(msg):
    d = analyze(msg)
    assert d["lead"]["intent_level"] is None and d["lead"]["need_human_review"]


def test_refusal():
    assert analyze(sample + "我不买。")["lead"]["intent_level"] == "low"


def test_review():
    d = analyze()
    path = "/leads/" + d["id"]
    assert client.get(path + "/sql").status_code == 409
    payload = dict(
        version=1,
        changes=dict(company_name="青松家居有限公司"),
        reason="人工核实",
        verified_alias="青松家居",
    )
    assert client.post(path + "/review", json=payload).is_success
    assert client.post(path + "/review", json=payload).status_code == 409
    assert len(client.get(path + "/sql").json()) == 15
    assert len(client.get(path + "/history").json()) == 1
    assert not client.get("/leads?pending=true").json()
    assert analyze()["lead"]["company_name"] == "青松家居有限公司"


def test_offline():
    d = analyze(use_llm=True, use_web=True)
    assert d["mode"] == "rules" and "联网搜索不可用" in d["review_reasons"]


def test_fake_quote(monkeypatch):
    monkeypatch.setattr(
        extract,
        "llm",
        lambda _: Extraction(
            judgment=Judgment(level="unknown", reason="无", quotes=[]),
            facts=[
                Fact(
                    field="timing",
                    value="近期采购",
                    turn=1,
                    quote="今天买",
                    source="客户",
                )
            ],
        ),
    )
    d = analyze(use_llm=True)
    assert (
        all(f["quote"] != "今天买" for f in d["evidence"])
        and d["lead"]["need_human_review"]
    )


def test_search(monkeypatch):
    monkeypatch.setattr(
        company,
        "search",
        lambda q: [
            dict(
                name="青松家居有限公司", area="", industry="", aliases=[], source="test"
            )
        ],
    )
    d = analyze(use_web=True)
    assert 1 <= len(d["company"]["queries"]) <= 3 and not d["company"]["selected"]


def test_invalid():
    assert client.post("/analyze", json=dict(text=" ")).status_code == 422


def test_archive():
    d = analyze("0 。")
    url = "/leads/" + d["id"]
    assert client.post(
        url + "/archive", json=dict(version=1, reason="无效通话", changes={})
    ).is_success
    assert client.get(url + "/sql").status_code == 409
    assert client.get(url + "/history").json()[0]["reason"] == "无效通话"


def test_rollback():
    first, second = analyze(), analyze()
    payload = dict(
        versions={first["id"]: 1, second["id"]: 2},
        review=dict(version=1, changes={}, reason="测试"),
    )
    assert client.post("/reviews/batch", json=payload).status_code == 409
    assert client.get("/leads/" + first["id"]).json()["version"] == 1
    assert not client.get("/leads/" + first["id"] + "/history").json()
