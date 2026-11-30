"""Comprehensive end-to-end verification script for Milestones 1 - 4."""

import sys
from pathlib import Path
from uuid import UUID

from fastapi.testclient import TestClient
from app.main import create_app
from app.api.deps import get_session_factory
from app.repositories.workspace_repository import WorkspaceRepository
from app.repositories.document_repository import DocumentRepository
from app.repositories.financial_metric_repository import FinancialMetricRepository
from app.repositories.financial_calculation_repository import FinancialCalculationRepository
from app.repositories.red_flag_finding_repository import RedFlagFindingRepository

def run_e2e_tests():
    print("==================================================")
    print("STARTING E2E VERIFICATION OF ALL 4 MILESTONES")
    print("==================================================")

    app = create_app()
    client = TestClient(app)

    # 1. Health check
    print("\n--- Test 1: Health Check ---")
    res = client.get("/api/v1/health")
    assert res.status_code == 200, f"Health check failed: {res.text}"
    health = res.json()
    print(f"Health Status: {health.get('status')}")
    print("✓ Health Check Passed")

    # 2. Authentication: Login demo analyst
    print("\n--- Test 2: Authentication (Login) ---")
    res = client.post(
        "/api/v1/auth/login",
        json={"email": "analyst@demo.local", "password": "DemoAnalyst2024!"},
    )
    assert res.status_code == 200, f"Login failed: {res.text}"
    user = res.json()["user"]
    print(f"Logged in user: {user['email']} ({user['full_name']})")
    print("✓ Authentication Passed")

    # 3. Workspaces: List workspaces and find Seed Documents
    print("\n--- Test 3: Workspace Management ---")
    res = client.get("/api/v1/workspaces")
    assert res.status_code == 200, f"List workspaces failed: {res.text}"
    workspaces = res.json()
    items = workspaces if isinstance(workspaces, list) else workspaces.get("items", [])
    print(f"Found {len(items)} workspaces.")
    seed_ws = next((w for w in items if "seed" in w["name"].lower()), None)
    if not seed_ws:
        # Create a workspace if not found
        res = client.post("/api/v1/workspaces", json={"name": "Verification Workspace"})
        assert res.status_code in (200, 201)
        seed_ws = res.json()
    workspace_id = seed_ws["id"]
    print(f"Using workspace: '{seed_ws['name']}' (ID: {workspace_id})")
    print("✓ Workspace Management Passed")

    # 4. Documents: List ingested seed documents
    print("\n--- Test 4: Document List & Status ---")
    res = client.get(f"/api/v1/workspaces/{workspace_id}/documents")
    assert res.status_code == 200, f"List documents failed: {res.text}"
    docs = res.json()
    doc_items = docs if isinstance(docs, list) else docs.get("items", [])
    print(f"Found {len(doc_items)} documents in workspace:")
    for d in doc_items:
        print(f"  - {d.get('original_filename')} | Company: {d.get('company_name')} | Status: {d.get('processing_status')}")
    assert len(doc_items) >= 1, "Expected at least 1 document in seed workspace"
    print("✓ Document Listing Passed")

    # 5. Financial Metrics: List extracted metrics
    print("\n--- Test 5: Extraction Agent Metrics ---")
    res = client.get(f"/api/v1/workspaces/{workspace_id}/financial-metrics")
    assert res.status_code == 200, f"List metrics failed: {res.text}"
    metrics_data = res.json()
    metrics = metrics_data if isinstance(metrics_data, list) else metrics_data.get("items", [])
    print(f"Total extracted metrics: {len(metrics)}")
    revenue_metrics = [m for m in metrics if "revenue" in m.get("metric_name", "").lower()]
    print(f"Revenue metrics found: {len(revenue_metrics)}")
    for rm in revenue_metrics[:3]:
        print(f"  - {rm.get('metric_name')}: {rm.get('metric_value')} ({rm.get('context', {}).get('reporting_period', 'N/A')})")
    assert len(metrics) > 0, "Expected extracted financial metrics in workspace"
    print("✓ Financial Extraction Passed")

    # 6. Financial Calculations & Ratios
    print("\n--- Test 6: Financial Calculations & Validation ---")
    res = client.get(f"/api/v1/workspaces/{workspace_id}/financial-calculations")
    assert res.status_code == 200, f"List calculations failed: {res.text}"
    calcs_data = res.json()
    calcs = calcs_data if isinstance(calcs_data, list) else calcs_data.get("items", [])
    print(f"Total financial calculations: {len(calcs)}")
    for c in calcs[:4]:
        print(f"  - {c.get('calculation_name')}: {c.get('result_value')}")
    print("✓ Financial Calculations Passed")

    # 7. Red Flags
    print("\n--- Test 7: Red Flag Agent Findings ---")
    res = client.get(f"/api/v1/workspaces/{workspace_id}/red-flags")
    assert res.status_code == 200, f"List red flags failed: {res.text}"
    flags_data = res.json()
    flags = flags_data if isinstance(flags_data, list) else flags_data.get("items", [])
    print(f"Total red flags detected: {len(flags)}")
    for f in flags:
        print(f"  - [{f.get('severity')}] {f.get('title')}: {f.get('fact') or f.get('factual_observation')}")
    assert len(flags) > 0, "Expected red flags to be detected"
    print("✓ Red Flag Agent Passed")

    # 8. Research Agent
    print("\n--- Test 8: Research Agent Q&A ---")
    res = client.post(
        f"/api/v1/workspaces/{workspace_id}/research",
        json={"question": "What is the revenue growth and operating profit?"},
    )
    assert res.status_code == 200, f"Research failed: {res.text}"
    research_res = res.json()
    answer = research_res.get("answer") or research_res.get("text") or ""
    citations = research_res.get("citations") or []
    print(f"Research Answer snippet:\n{answer[:300]}...")
    print(f"Citations count: {len(citations)}")
    assert len(answer) > 20, "Expected substantial research answer"
    print("✓ Research Agent Passed")

    # 9. Copilot / Chatbot (Single turn)
    print("\n--- Test 9: Copilot / Chatbot Single Turn ---")
    res = client.post(
        f"/api/v1/workspaces/{workspace_id}/chat",
        json={"question": "What was the total revenue in FY2025?"},
    )
    assert res.status_code == 200, f"Chat failed: {res.text}"
    chat_res = res.json()
    print(f"Copilot Answer:\n{chat_res['answer'][:250]}...")
    print(f"Source chunks cited: {len(chat_res['sources'])}")
    assert len(chat_res['answer']) > 0, "Expected non-empty copilot answer"
    print("✓ Copilot Single Turn Passed")

    # 10. Copilot / Chatbot Multi-turn Follow-up
    print("\n--- Test 10: Copilot Multi-Turn Follow-Up ---")
    history = [
        {"role": "user", "content": "What was the total revenue in FY2025?"},
        {"role": "assistant", "content": chat_res['answer']},
    ]
    res = client.post(
        f"/api/v1/workspaces/{workspace_id}/chat",
        json={
            "question": "How did that change compared to the previous year?",
            "history": history,
        },
    )
    assert res.status_code == 200, f"Chat follow-up failed: {res.text}"
    followup_res = res.json()
    print(f"Copilot Follow-up Answer:\n{followup_res['answer'][:250]}...")
    print(f"Follow-up sources cited: {len(followup_res['sources'])}")
    assert len(followup_res['answer']) > 0, "Expected non-empty follow-up answer"
    print("✓ Copilot Multi-Turn Follow-up Passed")

    # 11. Comparison Agent
    print("\n--- Test 11: Comparison Agent ---")
    res = client.post(
        f"/api/v1/workspaces/{workspace_id}/compare",
        json={"question": "Compare revenue and net income across companies"},
    )
    assert res.status_code == 200, f"Comparison failed: {res.text}"
    comp_res = res.json()
    comp_ans = comp_res.get("answer") or comp_res.get("comparison") or comp_res.get("summary") or ""
    print(f"Comparison Result snippet:\n{str(comp_ans)[:250]}...")
    print("✓ Comparison Agent Passed")

    # 12. Report Agent & PDF Generation
    print("\n--- Test 12: Report Agent Generation ---")
    res = client.post(
        f"/api/v1/workspaces/{workspace_id}/reports",
        json={"title": "Comprehensive FY2025 Financial Evaluation"},
    )
    assert res.status_code == 201, f"Report generation failed: {res.text}"
    report_res = res.json()
    print(f"Report Title: {report_res.get('title')}")
    print(f"Executive Summary: {report_res.get('executive_summary')}")
    download_url = report_res.get("download_url")
    print(f"Download URL: {download_url}")
    assert download_url is not None, "Expected download_url in report response"
    print("✓ Report Generation Passed")

    # 13. PDF Report Download
    print("\n--- Test 13: Report PDF Download ---")
    res = client.get(download_url)
    assert res.status_code == 200, f"Download failed: {res.status_code}"
    assert res.headers.get("content-type") == "application/pdf"
    assert res.content.startswith(b"%PDF-"), "Expected valid PDF header %PDF-"
    print(f"Downloaded PDF size: {len(res.content)} bytes, header: {res.content[:8]}")
    print("✓ PDF Report Download Passed")

    # 14. Data Export (CSV, JSON, PDF)
    print("\n--- Test 14: Data Export Service ---")
    res_csv = client.get(f"/api/v1/workspaces/{workspace_id}/exports?format=csv&data_type=metrics")
    assert res_csv.status_code == 200, f"CSV export failed: {res_csv.status_code}"
    print(f"Exported CSV: {len(res_csv.content)} bytes")
    res_pdf = client.get(f"/api/v1/workspaces/{workspace_id}/exports?format=pdf&data_type=metrics")
    assert res_pdf.status_code == 200, f"PDF export failed: {res_pdf.status_code}"
    print(f"Exported PDF: {len(res_pdf.content)} bytes")
    print("✓ Data Export Passed")

    print("\n==================================================")
    print("ALL 14 E2E INTEGRATION TESTS PASSED SUCCESSFULLY!")
    print("==================================================")

if __name__ == "__main__":
    run_e2e_tests()
