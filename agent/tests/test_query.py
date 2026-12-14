from fastapi.testclient import TestClient

from app import main, mcp_tools


def test_query_passes_active_role_and_bounds_rows(monkeypatch):
    calls = []

    async def query_tool(tool, **args):
        calls.append((tool, mcp_tools.role.get(), args))
        return {"columns": ["agency_president"], "rows": [["A***-123456"]],
                "row_count": 1, "truncated": False}

    monkeypatch.setattr(mcp_tools, "call", query_tool)
    sql = "SELECT agency_president FROM gold.dim_agency"
    with TestClient(main.app) as client:
        preview = client.post("/api/query", json={"sql": sql, "max_rows": 50})
        query = client.post("/api/query", headers={"X-Data-Role": "analyst"},
                            json={"sql": sql, "max_rows": 1000})
    assert preview.status_code == query.status_code == 200
    assert preview.json()["rows"] == [["A***-123456"]]
    assert query.json()["elapsed_ms"] >= 0
    assert calls == [("query", "reader", {"sql": sql, "max_rows": 50}),
                     ("query", "analyst", {"sql": sql, "max_rows": 500})]


def test_query_reports_read_only_error(monkeypatch):
    async def query_tool(tool, **args):
        return {"error": "Only read-only SELECT queries are allowed."}

    monkeypatch.setattr(mcp_tools, "call", query_tool)
    with TestClient(main.app) as client:
        response = client.post("/api/query", json={"sql": "DROP TABLE gold.dim_agency"})
    assert response.status_code == 400
    assert response.json() == {"detail": "Only read-only SELECT queries are allowed."}
