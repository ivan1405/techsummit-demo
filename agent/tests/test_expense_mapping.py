import pytest
from fastapi.testclient import TestClient

from app import main


@pytest.mark.parametrize("local,name,target", [
    ("6455", "IT Consulting", "6110"),
    ("62100", "Cyber Insurance", "6500"),
    ("466", "Cloud Hosting", "6100"),
])
def test_fallback_suggestion_is_deterministic_and_does_not_write(monkeypatch, local, name, target):
    calls = []

    async def pipeline(method, path, *, json):
        calls.append((method, path, json))
        return {"local_account_name": name, "dataset_suggestion": target,
                "chart": [{"account": target, "account_name": "Consolidated expense"}]}

    monkeypatch.setattr(main, "_pipeline", pipeline)
    monkeypatch.setattr(main, "get_llm", lambda: None)
    client = TestClient(main.app)
    payload = {"local_account": local}
    first = client.post("/api/expense/suggestions", json=payload)
    second = client.post("/api/expense/suggestions", json=payload)
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert first.json() == {
        "account": target, "confidence": .86, "account_name": "Consolidated expense",
        "source": "Dataset fallback", "dataset_suggestion": target,
        "rationale": f"The supplied exception crosswalk aligns {name} with Consolidated expense. "
                     "Verify the source account's use before approving.",
    }
    assert calls == [("POST", "/expense/suggestion-context", payload)] * 2


@pytest.mark.parametrize("endpoint,payload", [
    ("mappings", {"action": "approve", "expected_version": "version",
                  "local_account": "6455", "account": "6110"}),
    ("reconciliation-review", {"action": "resolve", "period": "2026-09", "branch_code": "BR183"}),
    ("trial-balance", {"action": "upload", "content": "csv"}),
])
def test_expense_writes_reject_reader_before_pipeline_dispatch(monkeypatch, endpoint, payload):
    async def pipeline(*args, **kwargs):
        pytest.fail("A reader mutation reached the pipeline")

    monkeypatch.setattr(main, "_pipeline", pipeline)
    monkeypatch.setattr(main, "MCP_ANALYST_TOKEN", "test-token")
    response = TestClient(main.app).post(f"/api/expense/{endpoint}", json=payload)
    assert response.status_code == 403
