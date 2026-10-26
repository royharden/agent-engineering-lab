"""Independent negative vectors for the plan's wire and public-feedback contract."""

import json

import pytest

from m9.contracts import BoundaryError, bounded_local_path, public_task_dict, strict_json_loads
from m9.validator import bounded_feedback, validate_public


@pytest.mark.parametrize("raw,code", [
    ('{"x":1,"x":2}', "duplicate_keys"),
    ('{"a":{"x":1,"x":1}}', "duplicate_keys"),
    ("NaN", "schema_invalid"), ("Infinity", "schema_invalid"),
    ("-Infinity", "schema_invalid"), ("1.0", "schema_invalid"),
    ("1e0", "schema_invalid"), (str(2**53), "schema_invalid"),
    (str(-(2**53)), "schema_invalid"), ('"\\ud800"', "malformed_json"),
    (b'"\xff"', "malformed_json"), ("{", "malformed_json"),
    ('"' + "x" * 4095 + '"', "oversize_output"),
    ("[" * 13 + "0" + "]" * 13, "schema_invalid"),
])
def test_rejects_invalid_wire(raw, code):
    with pytest.raises(BoundaryError) as caught:
        strict_json_loads(raw)
    assert caught.value.code == code


def test_boundary_values_and_exact_types():
    assert strict_json_loads(str(2**53 - 1)) == 2**53 - 1
    assert strict_json_loads('"' + "x" * 4094 + '"') == "x" * 4094
    assert strict_json_loads("[" * 12 + "0" + "]" * 12)
    assert type(strict_json_loads("true")) is bool
    assert type(strict_json_loads("1")) is int
    assert strict_json_loads('"e\\u0301"') != strict_json_loads('"é"')


@pytest.mark.parametrize("raw,schema,expected", [
    ("true", {"type": "integer"}, "type_mismatch"),
    ("1", {"type": "boolean"}, "type_mismatch"),
    ("true", {"enum": [1]}, "enum_mismatch"),
    ('{"x":true}', {"enum": [{"x": 1}]}, "enum_mismatch"),
    ("[2,1]", {"enum": [[1, 2]]}, "enum_mismatch"),
    ("0", {"minimum": 1}, "below_minimum"),
    ("3", {"maximum": 2}, "above_maximum"),
])
def test_no_scalar_coercion_or_array_reordering(raw, schema, expected):
    assert validate_public(raw, schema) == [{"code": expected, "path": ""}]


def test_object_order_pointer_escaping_and_stable_errors():
    assert validate_public('{"b":2,"a":1}', {"enum": [{"a": 1, "b": 2}]}) == []
    schema = {"type": "object", "properties": {}, "additionalProperties": False,
              "required": ["z", "a/b"]}
    assert validate_public('{"~":1}', schema) == [
        {"code": "required_missing", "path": "/a~1b"},
        {"code": "required_missing", "path": "/z"},
        {"code": "additional_property", "path": "/~0"},
    ]


@pytest.mark.parametrize("schema", [
    {"pattern": ".*"}, {"required": ["x", "x"]}, {"minimum": True},
    {"type": "number"}, {"minItems": 2, "maxItems": 1}, {"enum": []},
])
def test_unknown_or_invalid_schema_cannot_silently_pass(schema):
    with pytest.raises(BoundaryError):
        validate_public("null", schema)


def test_feedback_budget_counts_marker_and_never_emits_values():
    rows = [{"code": "type_mismatch", "path": f"/{i:03}"} for i in range(100)]
    feedback = bounded_feedback(rows[::-1] + rows[:1], tokenizer=len)
    assert len(feedback) <= 256
    parsed = json.loads(feedback)
    assert parsed["truncated"] is True
    assert parsed["diagnostics"]
    assert all(set(row) == {"code", "path"} for row in parsed["diagnostics"])
    assert feedback == bounded_feedback(rows, tokenizer=len)
    assert bounded_feedback([], tokenizer=len) == "public_checks_passed"
    with pytest.raises(BoundaryError):
        bounded_feedback(rows, tokenizer=len, max_tokens=1)


@pytest.mark.parametrize("relative", ["../escape", "x/../../escape", "C:/escape", "a\\b", ":bad", ""])
def test_local_paths_reject_escape(tmp_path, relative):
    with pytest.raises(BoundaryError):
        bounded_local_path(tmp_path, relative)


def test_public_request_rejects_private_fields():
    task = {"task_id": "dev-test", "stratum": "nested_updates", "input": {},
            "instructions": "Preserve fields", "public_constraints": {}}
    assert public_task_dict(task) == task
    with pytest.raises(ValueError):
        public_task_dict({**task, "oracle": {"answer": "forbidden"}})
