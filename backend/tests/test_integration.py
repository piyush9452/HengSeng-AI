"""End-to-end: run the demo pipeline for HKEX on a temp DB, then exercise the API."""
import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from app.agents.orchestrator import Orchestrator
    from app.main import app

    with TestClient(app) as c:  # lifespan: create tables + seed universe
        result = Orchestrator().run(exchanges=["HKEX"])
        assert result["status"] == "success", result
        yield c


def test_health(client):
    assert client.get("/api/health").json()["status"] == "ok"


def test_overview_is_labelled_demo(client):
    body = client.get("/api/dashboard/overview?exchange=HKEX&range=10d").json()
    assert body["meta"]["dataset"] == "demo" and body["meta"]["is_sample_data"] is True
    k = body["data"]["kpis"]
    assert k["assets_monitored"] == 5 and k["social_mentions"] > 0


def test_asset_detail_and_predictions(client):
    d = client.get("/api/assets/0700.HK").json()["data"]
    assert d["price"] > 0 and d["prediction"]["model"] in {"baseline", "random_forest", "xgboost"}
    for lv in d["signals"].get("support", []):
        assert lv["evidence"] and all(e["quote"] for e in lv["evidence"])
    p = client.get("/api/assets/0700.HK/predictions").json()["data"]
    assert {m["model"] for m in p["models"]} >= {"baseline", "random_forest"}
    sel = next(m for m in p["models"] if m["selected"])
    # Test window strictly follows validation, which follows training.
    assert sel["split"]["train"][1] < sel["split"]["validation"][0] <= sel["split"]["validation"][1] \
        < sel["split"]["test"][0]
    assert all(r["actual_close"] is not None for r in p["backtest"])


def test_lists_and_pagination(client):
    r = client.get("/api/social/posts?exchange=HKEX&page=2&page_size=5").json()
    assert r["page"] == 2 and len(r["data"]) == 5 and r["total"] > 10
    assert client.get("/api/news?exchange=HKEX").json()["total"] > 0
    assert client.get("/api/assets?exchange=HKEX&sort=overall_sentiment&order=asc").json()["total"] == 5


def test_reports_and_exports(client):
    rep = client.get("/api/reports/HKEX").json()["data"]
    assert rep["insights"] and len(rep["rankings"]["mention_volume"]) == 5
    csv = client.get("/api/reports/HKEX/export.csv")
    assert csv.status_code == 200 and "SAMPLE DATA" in csv.text
    pdf = client.get("/api/reports/HKEX/export.pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"


def test_errors_are_standardized(client):
    r = client.get("/api/assets/NOPE.HK")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    r = client.get("/api/assets?range=1y")
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"


def test_live_mode_without_keys_never_fabricates(monkeypatch):
    """In live mode with no credentials, social/news report not-configured and store nothing."""
    from app.agents.base import AgentContext
    from app.agents.news_agent import NewsInput, NewsResearchAgent
    from app.agents.social_agent import SocialCollectionAgent, SocialInput
    from app.core.config import Settings

    s = Settings(data_mode="live", apify_token=None, exa_api_key=None)
    ctx = AgentContext(run_id="t-live", settings=s, dataset="live")
    social = SocialCollectionAgent().run(ctx, SocialInput(exchanges=["HKEX"]))
    assert social.status == "skipped" and social.items == 0
    assert all(x.status == "not_configured" for x in social.sources)
    news = NewsResearchAgent().run(ctx, NewsInput(exchanges=["HKEX"]))
    assert news.status == "skipped" and news.items == 0
