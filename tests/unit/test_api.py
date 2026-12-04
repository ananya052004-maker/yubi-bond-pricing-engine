from fastapi.testclient import TestClient

from bondengine.api.app import app

client = TestClient(app)


def _term_sheet(**overrides: object) -> dict[str, object]:
    defaults: dict[str, object] = {
        "face_value": "100",
        "coupon_rate": "0.08",
        "frequency": 2,
        "issue_date": "2024-01-15",
        "maturity_date": "2027-01-15",
        "day_count": "ACT_ACT_INDIA",
    }
    defaults.update(overrides)
    return defaults


def test_health() -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_price_endpoint() -> None:
    response = client.post(
        "/price",
        json={
            "term_sheet": _term_sheet(),
            "settlement_date": "2024-01-15",
            "yield_rate": "0.08",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert float(body["clean_price"]) == 100
    assert float(body["accrued_interest"]) == 0


def test_price_endpoint_rejects_settlement_after_maturity_with_400() -> None:
    response = client.post(
        "/price",
        json={
            "term_sheet": _term_sheet(),
            "settlement_date": "2028-01-01",
            "yield_rate": "0.08",
        },
    )
    assert response.status_code == 400
    assert "maturity_date" in response.json()["detail"]


def test_price_endpoint_rejects_malformed_term_sheet_with_422() -> None:
    response = client.post(
        "/price",
        json={
            "term_sheet": _term_sheet(day_count="NOT_A_CONVENTION"),
            "settlement_date": "2024-01-15",
            "yield_rate": "0.08",
        },
    )
    assert response.status_code == 422


def test_yield_endpoint_round_trips_price() -> None:
    priced = client.post(
        "/price",
        json={
            "term_sheet": _term_sheet(),
            "settlement_date": "2024-06-01",
            "yield_rate": "0.0925",
        },
    ).json()

    solved = client.post(
        "/yield",
        json={
            "term_sheet": _term_sheet(),
            "settlement_date": "2024-06-01",
            "target_price": priced["clean_price"],
            "price_type": "clean",
        },
    )
    assert solved.status_code == 200
    assert abs(float(solved.json()["yield_rate"]) - 0.0925) < 1e-8


def test_risk_endpoint() -> None:
    response = client.post(
        "/risk",
        json={
            "term_sheet": _term_sheet(),
            "settlement_date": "2024-06-01",
            "yield_rate": "0.08",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert float(body["convexity"]) > 0
    assert float(body["modified_duration"]) < float(body["macaulay_duration"])


def test_explain_endpoint() -> None:
    response = client.post(
        "/explain",
        json={
            "term_sheet": _term_sheet(),
            "settlement_date": "2024-06-01",
            "yield_rate": "0.08",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert len(body["lines"]) == 6
    assert float(body["lines"][-1]["principal_amount"]) == 100
    total_pv = sum(float(line["present_value"]) for line in body["lines"])
    assert abs(total_pv - float(body["dirty_price"])) < 1e-8


def test_batch_endpoint() -> None:
    response = client.post(
        "/batch",
        json={
            "items": [
                {
                    "term_sheet": _term_sheet(),
                    "settlement_date": "2024-06-01",
                    "yield_rate": "0.08",
                },
                {
                    "term_sheet": _term_sheet(coupon_rate="0.05"),
                    "settlement_date": "2024-06-01",
                    "yield_rate": "0.06",
                },
            ]
        },
    )
    assert response.status_code == 200
    results = response.json()["results"]
    assert len(results) == 2
    assert all(float(r["clean_price"]) > 0 for r in results)


def _curve() -> list[dict[str, str]]:
    return [
        {"tenor_years": "1", "rate": "0.070"},
        {"tenor_years": "3", "rate": "0.072"},
        {"tenor_years": "5", "rate": "0.074"},
        {"tenor_years": "10", "rate": "0.076"},
    ]


def test_zspread_endpoint() -> None:
    response = client.post(
        "/zspread",
        json={
            "term_sheet": _term_sheet(),
            "settlement_date": "2024-06-01",
            "curve": _curve(),
            "target_price": "98.50",
            "price_type": "clean",
        },
    )
    assert response.status_code == 200
    spread = float(response.json()["zspread"])
    assert spread > 0  # bond trades below the curve-implied price here


def test_zspread_endpoint_rejects_single_point_curve_with_400() -> None:
    response = client.post(
        "/zspread",
        json={
            "term_sheet": _term_sheet(),
            "settlement_date": "2024-06-01",
            "curve": [{"tenor_years": "1", "rate": "0.07"}],  # only 1 point
            "target_price": "98.50",
        },
    )
    assert response.status_code == 400
    assert "at least 2 points" in response.json()["detail"]


def test_risk_scenarios_endpoint_default_shocks() -> None:
    response = client.post(
        "/risk/scenarios",
        json={
            "term_sheet": _term_sheet(),
            "settlement_date": "2024-06-01",
            "base_yield": "0.085",
        },
    )
    assert response.status_code == 200
    scenarios = response.json()["scenarios"]
    assert len(scenarios) == 7  # the default shock list
    zero_shock = next(s for s in scenarios if float(s["yield_shock_bps"]) == 0)
    assert abs(float(zero_shock["yield_rate"]) - 0.085) < 1e-9
    prices = [float(s["clean_price"]) for s in scenarios]
    assert prices == sorted(prices, reverse=True)  # price falls as yield rises


def test_risk_scenarios_endpoint_custom_shocks() -> None:
    response = client.post(
        "/risk/scenarios",
        json={
            "term_sheet": _term_sheet(),
            "settlement_date": "2024-06-01",
            "base_yield": "0.08",
            "shocks_bps": ["-25", "0", "25"],
        },
    )
    assert response.status_code == 200
    scenarios = response.json()["scenarios"]
    assert len(scenarios) == 3
