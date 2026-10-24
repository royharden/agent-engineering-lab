"""Inert authored SAMPLE responses. No keys, network, oracle, or live adapter."""

from __future__ import annotations

import json
from collections.abc import Mapping

from m9.contracts import BoundaryError, canonical_json


class MockAdapter:
    def __init__(self, responses: Mapping[str, Mapping[str, str]] | None = None):
        self._responses = {key: dict(value) for key, value in (responses or {}).items()}

    def generate(self, request: Mapping[str, object]) -> dict[str, object]:
        if request.get("mode") != "sample" or request.get("requested_model") != "mock-v1":
            raise BoundaryError("mock_only")
        stage = request.get("stage")
        if stage not in ("draft", "revise"):
            raise BoundaryError("invalid_stage")
        scripted = self._responses.get(str(request["run_id"]), {})
        if stage in scripted:
            text = scripted[stage]
            if type(text) is not str:
                raise BoundaryError("invalid_mock_response")
        else:
            # This is the runner's own envelope, never untrusted model output.
            envelope = json.loads(request["messages"][1]["content"])
            text = canonical_json(envelope["public_task"]["input"])
        return {"text": text, "requested_model": "mock-v1", "returned_model": "mock-v1",
                "usage_state": "simulated", "known_cost_usd": "0",
                "lower_bound_usd": "0", "upper_bound_usd": "0"}
