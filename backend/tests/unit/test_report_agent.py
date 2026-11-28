from __future__ import annotations

import fitz

from app.agents.report_agent import ReportAgent


REQUIRED_SECTIONS = [
    "Executive Summary",
    "Key Financials",
    "Red Flags",
    "Company Comparison",
    "Outlook",
]


def test_report_contains_all_required_sections():
    agent = ReportAgent()

    result = agent.generate(
        title="Milestone 4 Test Report",
        metrics=[],
        calculations=[],
        risk_findings=[],
        comparisons=[],
        research=[],
    )

    section_titles = [section.title for section in result.sections]

    for required in REQUIRED_SECTIONS:
        assert required in section_titles


def test_report_explains_when_data_is_unavailable():
    agent = ReportAgent()

    result = agent.generate(
        title="Empty Data Report",
        metrics=[],
        calculations=[],
        risk_findings=[],
        comparisons=[],
        research=[],
    )

    sections = {section.title: section.content for section in result.sections}

    assert "unavailable" in sections["Key Financials"].lower()
    assert "unavailable" in sections["Red Flags"].lower()
    assert "unavailable" in sections["Company Comparison"].lower()
    assert (
        "insufficient evidence" in sections["Outlook"].lower()
        or "unavailable" in sections["Outlook"].lower()
    )


def test_report_pdf_is_valid_and_contains_required_sections():
    agent = ReportAgent()

    result = agent.generate(
        title="PDF Validation Report",
        metrics=[],
        risk_findings=[],
        comparisons=[],
        research=[],
    )

    assert result.pdf_bytes.startswith(b"%PDF-")

    with fitz.open(stream=result.pdf_bytes, filetype="pdf") as pdf:
        assert len(pdf) >= 1
        extracted_text = "\n".join(page.get_text() for page in pdf)

    for required in REQUIRED_SECTIONS:
        assert required in extracted_text
