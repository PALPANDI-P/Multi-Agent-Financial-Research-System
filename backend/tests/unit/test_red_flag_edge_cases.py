from app.agents.red_flag_agent import RedFlagAgent


def metric(kind, value, period):
    return {
        "metric_type": kind,
        "metric_name": kind,
        "metric_value": value,
        "reporting_period": period,
    }


def test_revenue_decline_severity():
    agent = RedFlagAgent()

    cases = [
        (96, "low"),
        (95, "medium"),
        (85, "high"),
        (70, "critical"),
    ]

    for latest, expected in cases:
        findings = agent._rule_declining_revenue({
            "metrics": [
                metric("revenue", 100, "2023"),
                metric("revenue", latest, "2024"),
            ]
        })
        assert findings
        assert findings[0].severity == expected


def test_stable_revenue_no_flag():
    agent = RedFlagAgent()
    findings = agent._rule_declining_revenue({
        "metrics": [
            metric("revenue", 100, "2023"),
            metric("revenue", 100, "2024"),
        ]
    })
    assert findings == []


def test_declining_margin_severity():
    agent = RedFlagAgent()

    cases = [
        (39, "low"),
        (38, "medium"),
        (35, "high"),
        (30, "critical"),
    ]

    for latest_profit, expected in cases:
        findings = agent._rule_declining_margin({
            "metrics": [
                metric("revenue", 100, "2023"),
                metric("gross_profit", 40, "2023"),
                metric("revenue", 100, "2024"),
                metric("gross_profit", latest_profit, "2024"),
            ]
        })
        assert findings
        assert findings[0].severity == expected


def test_rising_debt_severity():
    agent = RedFlagAgent()

    cases = [
        (105, "low"),
        (110, "medium"),
        (125, "high"),
        (150, "critical"),
    ]

    for latest_debt, expected in cases:
        findings = agent._rule_rising_debt({
            "metrics": [
                metric("total_debt", 100, "2023"),
                metric("total_debt", latest_debt, "2024"),
            ]
        })
        assert findings
        assert findings[0].severity == expected


def test_negative_cash_flow_one_period():
    agent = RedFlagAgent()
    findings = agent._rule_negative_cash_flow({
        "metrics": [
            metric("operating_cash_flow", -10, "2024"),
            metric("revenue", 1000, "2024"),
        ]
    })
    assert findings
    assert findings[0].severity == "medium"


def test_negative_cash_flow_two_consecutive_periods():
    agent = RedFlagAgent()
    findings = agent._rule_negative_cash_flow({
        "metrics": [
            metric("operating_cash_flow", -10, "2023"),
            metric("operating_cash_flow", -10, "2024"),
            metric("revenue", 1000, "2024"),
        ]
    })
    assert findings
    assert findings[0].severity == "high"


def test_liquidity_severity():
    agent = RedFlagAgent()

    cases = [
        (200, 100, None),
        (140, 100, "medium"),
        (90, 100, "high"),
        (40, 100, "critical"),
    ]

    for assets, liabilities, expected in cases:
        findings = agent._rule_liquidity({
            "metrics": [
                metric("current_assets", assets, "2024"),
                metric("current_liabilities", liabilities, "2024"),
            ]
        })

        if expected is None:
            assert findings == []
        else:
            assert findings
            assert findings[0].severity == expected


def test_missing_metrics_produce_no_findings():
    agent = RedFlagAgent()

    assert agent._rule_declining_revenue({"metrics": []}) == []
    assert agent._rule_declining_margin({"metrics": []}) == []
    assert agent._rule_rising_debt({"metrics": []}) == []
    assert agent._rule_negative_cash_flow({"metrics": []}) == []
    assert agent._rule_liquidity({"metrics": []}) == []
