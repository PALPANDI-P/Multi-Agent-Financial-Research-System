"""Tests for Company Comparison Agent and workflow."""

import uuid
from decimal import Decimal
from app.agents.comparison_agent import ComparisonAgent


def test_company_name_matching():
    agent = ComparisonAgent()
    parsed = agent._collect_inputs(
        company_a="Netflix",
        company_b="Infosys",
        data={"Netflix, Inc.": {"metrics": []}, "Infosys Limited": {"metrics": []}}
    )
    assert "Netflix, Inc." in parsed["companies"]
    assert "Infosys Limited" in parsed["companies"]
    assert len(parsed["companies"]) == 2


def test_comparison_result_synthesis():
    agent = ComparisonAgent()
    result = agent.compare(
        companies={
            "Netflix, Inc.": {
                "metrics": [
                    {"metric_type": "revenue", "metric_name": "Revenue", "metric_value": Decimal("1776.00"), "currency": "USD", "unit": "million", "reporting_period": "FY2025"}
                ],
                "calculations": [
                    {"calculation_name": "net_margin", "result_value": Decimal("1.75"), "currency": "USD", "unit": "percent", "reporting_period": "FY2025"}
                ]
            },
            "Infosys Limited": {
                "metrics": [
                    {"metric_type": "revenue", "metric_name": "Revenue", "metric_value": Decimal("2026.00"), "currency": "USD", "unit": "million", "reporting_period": "FY2025"}
                ],
                "calculations": [
                    {"calculation_name": "net_margin", "result_value": Decimal("-0.25"), "currency": "USD", "unit": "percent", "reporting_period": "FY2025"}
                ]
            }
        }
    )
    
    assert len(result.comparisons) == 2
    assert "Netflix, Inc." in result.companies
    assert "Infosys Limited" in result.companies
    
    d = result.as_dict()
    assert "answer" in d and len(d["answer"]) > 0
    assert "Financial Comparison" in d["answer"]
    assert "revenue" in d["answer"].lower()
    assert "net_margin" in d["answer"]


def test_missing_company_warning():
    agent = ComparisonAgent()
    parsed = agent._collect_inputs(
        company_a="Netflix",
        company_b="NonExistentCorp",
        data={"Netflix, Inc.": {"metrics": []}}
    )
    assert any("NonExistentCorp" in w for w in parsed["warnings"])
