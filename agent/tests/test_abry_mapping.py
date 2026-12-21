import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from app import main


@pytest.mark.parametrize("local,name,target", [
    ("RETRO", "Retro Pay Adjustment", "5100"),
])
def test_fallback_suggestion_is_deterministic_and_does_not_write(monkeypatch, local, name, target):
    calls = []

    async def pipeline(method, path, *, json):
        calls.append((method, path, json))
        return {"local_account_name": name, "dataset_suggestion": target,
                "chart": [{"account": target, "account_name": "Consolidated expense"}]}

    monkeypatch.setattr(main, "_pipeline", pipeline)
    monkeypatch.setattr(main, "get_llm", lambda: None)
    monkeypatch.setattr(main, "LLM_PROVIDER", "none")
    client = TestClient(main.app)
    payload = {"agency_id": "AG055", "local_account": local}
    first = client.post("/api/abry/suggestions", json=payload)
    second = client.post("/api/abry/suggestions", json=payload)
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert first.json() == {
        "account": target, "confidence": .86, "account_name": "Consolidated expense",
        "source": "Dataset fallback", "dataset_suggestion": target,
        "llm_status": "disabled",
        "rationale": f"The supplied Paycor mapping proposes Consolidated expense for {name}. "
                     "Verify the source account's use before approving.",
    }
    assert calls == [("POST", "/abry/suggestion-context", payload)] * 2


@pytest.mark.parametrize("content,account,source", [
    ([
        {"type": "thinking", "thinking": "Compare this consulting expense with similar local accounts.",
         "signature": "example"},
        {"type": "text", "text": 'Recommendation:\n```json\n'
         '{"account": 6110, "confidence": "0.81", "rationale": "IT consulting matches the mapped IT support accounts."}'
         '\n```'},
    ], "6110", "claude-sonnet-5-5"),
    ('{"account": " 6110 ", "confidence": 0.81, "rationale": "IT consulting matches the mapped IT support accounts."}',
     "6110", "claude-sonnet-5-5"),
    ('{"account": "9999", "confidence": 0.81, "rationale": "Not an eligible account."}', "6100", "Dataset fallback"),
    ("I can't recommend a mapping.", "6100", "Dataset fallback"),
])
def test_model_suggestion_parses_claude_text_and_falls_back_on_invalid_output(monkeypatch, content, account, source):
    calls = []

    async def pipeline(method, path, *, json):
        calls.append((method, path, json))
        return {"local_account_name": "IT Consulting", "dataset_suggestion": "6100",
                "chart": [{"account": "6110", "account_name": "IT Support & Hardware"},
                          {"account": "6100", "account_name": "Software & Licenses"}]}

    class ClaudeResponse:
        async def ainvoke(self, messages):
            assert "JSON object" in messages[0].content
            assert "dataset_suggestion" not in messages[1].content
            return AIMessage(content=content, response_metadata={"stop_reason": "end_turn"})

    monkeypatch.setattr(main, "_pipeline", pipeline)
    monkeypatch.setattr(main, "get_llm", ClaudeResponse)
    monkeypatch.setattr(main, "LLM_PROVIDER", "anthropic")
    monkeypatch.setattr(main, "_last_model_available", None)
    monkeypatch.setattr(main, "LLM_MODEL", "claude-sonnet-5-5")
    payload = {"agency_id": "AG055", "local_account": "6455"}
    response = TestClient(main.app).post("/api/abry/suggestions", json=payload)
    assert response.status_code == 200
    suggestion = response.json()
    assert suggestion["account"] == account
    assert suggestion["source"] == source
    assert suggestion["llm_status"] == "available"
    assert suggestion["dataset_suggestion"] == "6100"
    assert suggestion["confidence"] == (.81 if account == "6110" else .86)
    assert calls == [("POST", "/abry/suggestion-context", payload)]


@pytest.mark.parametrize("endpoint,payload", [
    ("mapping", {"action": "approve", "expected_version": "version",
                  "agency_id": "AG055", "local_account": "RETRO", "account": "5100"}),
    ("heatmap-review", {"action": "resolve", "agency_id": "AG206", "account": "6900"}),
    ("crosswalk", {"action": "upload", "content": "csv"}),
])
def test_abry_writes_reject_reader_before_pipeline_dispatch(monkeypatch, endpoint, payload):
    async def pipeline(*args, **kwargs):
        pytest.fail("A reader mutation reached the pipeline")

    monkeypatch.setattr(main, "_pipeline", pipeline)
    monkeypatch.setattr(main, "MCP_ANALYST_TOKEN", "test-token")
    response = TestClient(main.app).post(f"/api/abry/{endpoint}", json=payload)
    assert response.status_code == 403
