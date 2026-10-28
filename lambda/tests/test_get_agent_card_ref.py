"""Handler-level coverage for the content-addressed AgentCard reference.

``card_ref`` is computed over the card the registry actually serves, so a
consumer can recompute it from the response and compare. These tests exercise
the HTTP path rather than the integrity helpers, because the regression risk is
the endpoint wiring: the ref must be derived from the served card, and a missing
card must not produce a ref at all.
"""

from __future__ import annotations

import json
from unittest.mock import Mock, patch

import pytest

from src.handler import lambda_handler
from src.utils.integrity import compute_card_ref, verify_card_ref

AGENT_ID = "123e4567-e89b-12d3-a456-426614174000"

CARD = {
    "agent_id": AGENT_ID,
    "name": "Integrity Test Agent",
    "description": "Agent used to exercise content-addressed card references.",
    "version": "1.0.0",
    "skills": [
        {"id": "python", "name": "Python", "description": "Writes Python", "tags": ["code"]},
    ],
    "capabilities": {"streaming": True, "pushNotifications": False},
}


def _get_agent_event(agent_id: str = AGENT_ID) -> dict:
    return {
        "httpMethod": "GET",
        "path": f"/agents/{agent_id}",
        "queryStringParameters": {},
        "body": None,
    }


def _call_get_agent(agent_card):
    """Invoke GET /agents/{id} with AgentService.get_agent stubbed."""
    with patch("services.agent_service.AgentService") as service_class:
        service_class.return_value.get_agent.return_value = agent_card
        return lambda_handler(_get_agent_event(), Mock())


class TestAgentCardRefOnGetAgent:
    def test_response_includes_card_ref_over_the_served_card(self):
        response = _call_get_agent(CARD)

        assert response["statusCode"] == 200
        body = json.loads(response["body"])
        assert body["agent"] == CARD
        assert body["card_ref"] == compute_card_ref(body["agent"])

    def test_card_ref_verifies_against_the_returned_card(self):
        """A consumer can recompute and verify from the response alone."""
        response = _call_get_agent(CARD)
        body = json.loads(response["body"])

        assert verify_card_ref(body["agent"], body["card_ref"]) is True

    def test_card_ref_changes_when_the_served_card_changes(self):
        first = json.loads(_call_get_agent(CARD)["body"])["card_ref"]
        tampered = dict(CARD, description="A different description entirely.")
        second = json.loads(_call_get_agent(tampered)["body"])["card_ref"]

        assert first != second

    def test_card_ref_is_stable_across_key_order(self):
        reordered = {k: CARD[k] for k in reversed(list(CARD))}
        first = json.loads(_call_get_agent(CARD)["body"])["card_ref"]
        second = json.loads(_call_get_agent(reordered)["body"])["card_ref"]

        assert first == second

    def test_missing_agent_returns_404_without_a_card_ref(self):
        response = _call_get_agent(None)

        assert response["statusCode"] == 404
        body = json.loads(response["body"])
        assert "card_ref" not in body
        assert body["error"]["code"] == "AGENT_NOT_FOUND"

    @pytest.mark.parametrize("agent_card", [{}, {"agent_id": AGENT_ID}])
    def test_sparse_card_still_produces_a_verifiable_ref(self, agent_card):
        """A card with few fields is still hashed over exactly what was served."""
        response = _call_get_agent(agent_card)

        assert response["statusCode"] == 200
        body = json.loads(response["body"])
        assert body["card_ref"] == compute_card_ref(agent_card)
        assert verify_card_ref(body["agent"], body["card_ref"]) is True
