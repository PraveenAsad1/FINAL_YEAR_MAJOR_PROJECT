"""Integration tests for FastAPI endpoints using TestClient and tmp rules."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.api.main import create_app


def _write_published_rule(
    directory: Path,
    filename: str,
    *,
    scheme_id: str,
    scheme_name: str,
    policy_version: str,
    effective_from: str,
    effective_to: str | None = None,
    min_age: int = 18,
) -> None:
    payload = {
        "scheme_id": scheme_id,
        "scheme_name": scheme_name,
        "policy_version": policy_version,
        "effective_from": effective_from,
        "effective_to": effective_to,
        "jurisdiction": "Central",
        "status": "active",
        "requires_manual_review": False,
        "eligibility": {
            "logic": "AND",
            "conditions": [
                {
                    "field": "age",
                    "operator": ">=",
                    "value": min_age,
                    "source": {
                        "document_id": "doc-1",
                        "page": 1,
                        "clause": "1.1",
                        "quote": f"Minimum age {min_age}",
                    },
                }
            ],
        },
        "exclusions": [],
    }
    (directory / filename).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def test_api_health_and_empty_or_missing_rules_dir(tmp_path: Path) -> None:
    """Missing rules dir starts cleanly with empty schemes and results."""
    missing_dir = tmp_path / "nonexistent"
    with TestClient(create_app(rules_dir=missing_dir)) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json() == {"status": "ok"}

        schemes = client.get("/schemes")
        assert schemes.status_code == 200
        assert schemes.json() == []

        resp = client.post("/evaluate", json={"profile": {"age": 25}})
        assert resp.status_code == 200
        assert resp.json() == {"results": []}


def test_api_schemes_and_evaluate_single_and_all(tmp_path: Path) -> None:
    """GET /schemes and POST /evaluate work with tmp injected published rules."""
    _write_published_rule(
        tmp_path,
        "a_v1.json",
        scheme_id="SCHEME-A",
        scheme_name="Scheme Alpha",
        policy_version="2024.1",
        effective_from="2024-01-01",
        effective_to="2024-12-31",
        min_age=18,
    )
    _write_published_rule(
        tmp_path,
        "a_v2.json",
        scheme_id="SCHEME-A",
        scheme_name="Scheme Alpha",
        policy_version="2025.1",
        effective_from="2025-01-01",
        min_age=21,
    )
    _write_published_rule(
        tmp_path,
        "b_v1.json",
        scheme_id="SCHEME-B",
        scheme_name="Scheme Beta",
        policy_version="2025.1",
        effective_from="2025-01-01",
        min_age=30,
    )

    with TestClient(create_app(rules_dir=tmp_path)) as client:
        schemes = client.get("/schemes")
        assert schemes.status_code == 200
        assert schemes.json() == [
            {
                "id": "SCHEME-A",
                "name": "Scheme Alpha",
                "status": "active",
                "versions": ["2024.1", "2025.1"],
            },
            {
                "id": "SCHEME-B",
                "name": "Scheme Beta",
                "status": "active",
                "versions": ["2025.1"],
            },
        ]

        single = client.post(
            "/evaluate",
            json={
                "scheme_id": "SCHEME-A",
                "profile": {"age": 25, "as_of_date": "2026-01-01"},
            },
        )
        assert single.status_code == 200
        single_results = single.json()["results"]
        assert len(single_results) == 1
        assert single_results[0]["scheme_id"] == "SCHEME-A"
        assert single_results[0]["policy_version"] == "2025.1"
        assert single_results[0]["status"] == "ELIGIBLE"
        assert single_results[0]["counterfactuals"] == []
        assert single_results[0]["missing_fields"] == []

        all_resp = client.post(
            "/evaluate",
            json={"profile": {"age": 25, "as_of_date": "2026-01-01"}},
        )
        assert all_resp.status_code == 200
        all_results = all_resp.json()["results"]
        assert [(r["scheme_id"], r["status"]) for r in all_results] == [
            ("SCHEME-A", "ELIGIBLE"),
            ("SCHEME-B", "INELIGIBLE"),
        ]


def test_api_invalid_input_returns_422_without_traceback(tmp_path: Path) -> None:
    """Invalid input returns structured 422 JSON without stack traces."""
    with TestClient(create_app(rules_dir=tmp_path)) as client:
        resp = client.post("/evaluate", json={"profile": {"age": "not-an-int"}})
        assert resp.status_code == 422
        body = resp.json()
        assert body["detail"] == "Invalid request payload."
        assert isinstance(body["errors"], list)
        assert "Traceback" not in resp.text


def test_explanation_query_is_opt_in_and_attached_when_requested(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    _write_published_rule(
        tmp_path,
        "scheme.json",
        scheme_id="SCHEME-A",
        scheme_name="Scheme Alpha",
        policy_version="2025.1",
        effective_from="2025-01-01",
    )
    monkeypatch.setattr(
        "app.service.explain_result",
        lambda _result: {
            "summary": "Template explanation.",
            "criteria": [{"field": "age", "text": "The criterion passed."}],
            "source": "template",
        },
    )
    payload = {"scheme_id": "SCHEME-A", "profile": {"age": 25}}

    with TestClient(create_app(rules_dir=tmp_path)) as client:
        default = client.post("/evaluate", json=payload)
        enabled = client.post("/evaluate?explain=true", json=payload)

    assert "explanation" not in default.json()["results"][0]
    assert enabled.json()["results"][0]["explanation"]["summary"] == "Template explanation."
