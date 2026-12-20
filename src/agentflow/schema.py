"""JSON Schema (Draft 2020-12) for Agentflow gating recipes.

Provides machine-readable schema documentation for editors, downstream tools,
and coding agents without introducing extra runtime dependencies.
"""

from __future__ import annotations


def recipe_json_schema() -> dict:
    """Return the JSON Schema dictionary describing a valid Agentflow recipe."""
    number_or_null = {"type": ["number", "null"]}
    point_2d = {
        "type": "array",
        "items": {"type": "number"},
        "minItems": 2,
        "maxItems": 2,
    }
    transform_schema = {
        "oneOf": [
            {
                "type": "object",
                "required": ["kind"],
                "properties": {"kind": {"const": "linear"}},
                "additionalProperties": False,
            },
            {
                "type": "object",
                "required": ["kind", "cofactor"],
                "properties": {
                    "kind": {"const": "asinh"},
                    "cofactor": {"type": "number", "exclusiveMinimum": 0},
                },
                "additionalProperties": False,
            },
            {
                "type": "object",
                "required": ["kind", "parameters"],
                "properties": {
                    "kind": {"const": "logicle"},
                    "parameters": {
                        "type": "object",
                        "required": ["param_t", "param_w", "param_m", "param_a"],
                        "properties": {
                            "param_t": {"type": "number", "exclusiveMinimum": 0},
                            "param_w": {"type": "number", "minimum": 0},
                            "param_m": {"type": "number", "exclusiveMinimum": 0},
                            "param_a": {"type": "number"},
                        },
                        "additionalProperties": False,
                    },
                },
                "additionalProperties": False,
            },
        ]
    }
    base_gate_props = {
        "name": {"type": "string", "minLength": 1},
        "parent": {"type": "string", "minLength": 1},
        "channels": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 2},
        "reviewed": {"type": "boolean"},
        "label": {"type": "string"},
        "note": {"type": "string"},
    }
    gate_schema = {
        "oneOf": [
            {
                "type": "object",
                "required": ["name", "parent", "kind", "channels", "vertices"],
                "properties": {
                    **base_gate_props,
                    "kind": {"const": "polygon"},
                    "channels": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 2},
                    "vertices": {"type": "array", "items": point_2d, "minItems": 3},
                },
            },
            {
                "type": "object",
                "required": ["name", "parent", "kind", "channels", "center", "radii", "angle"],
                "properties": {
                    **base_gate_props,
                    "kind": {"const": "ellipse"},
                    "channels": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 2},
                    "center": point_2d,
                    "radii": {
                        "type": "array",
                        "items": {"type": "number", "exclusiveMinimum": 0},
                        "minItems": 2,
                        "maxItems": 2,
                    },
                    "angle": {"type": "number"},
                },
            },
            {
                "type": "object",
                "required": ["name", "parent", "kind", "channels", "bounds"],
                "properties": {
                    **base_gate_props,
                    "kind": {"const": "rectangle"},
                    "channels": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 2},
                    "bounds": {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4},
                },
            },
            {
                "type": "object",
                "required": ["name", "parent", "kind", "channels", "bounds"],
                "properties": {
                    **base_gate_props,
                    "kind": {"const": "range"},
                    "channels": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 1},
                    "bounds": {"type": "array", "items": number_or_null, "minItems": 2, "maxItems": 2},
                    "split_group": {"type": "string", "minLength": 1},
                },
            },
            {
                "type": "object",
                "required": ["name", "parent", "kind", "channels", "bounds", "quadrant_group"],
                "properties": {
                    **base_gate_props,
                    "kind": {"const": "quadrant"},
                    "channels": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 2},
                    "bounds": {"type": "array", "items": number_or_null, "minItems": 4, "maxItems": 4},
                    "quadrant_group": {"type": "string", "minLength": 1},
                },
            },
            {
                "type": "object",
                "required": ["name", "parent", "kind", "channels", "bounds", "denominator_min"],
                "properties": {
                    **base_gate_props,
                    "kind": {"const": "ratio"},
                    "channels": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 2},
                    "bounds": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
                    "denominator_min": {"type": "number", "minimum": 0},
                },
            },
            {
                "type": "object",
                "required": ["name", "parent", "kind", "channels", "operation", "references"],
                "properties": {
                    **base_gate_props,
                    "kind": {"const": "boolean"},
                    "channels": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 2},
                    "operation": {"enum": ["and", "or"]},
                    "references": {"type": "array", "items": {"type": "string"}, "minItems": 2},
                },
            },
            {
                "type": "object",
                "required": ["name", "parent", "kind", "channels", "operation", "references"],
                "properties": {
                    **base_gate_props,
                    "kind": {"const": "boolean"},
                    "channels": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 2},
                    "operation": {"const": "not"},
                    "references": {
                        "type": "array",
                        "items": {"type": "string"},
                        "minItems": 1,
                        "maxItems": 1,
                    },
                },
            },
        ]
    }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "https://github.com/Deliverome-Project/agentflow/schema/recipe.v2.schema.json",
        "title": "Agentflow Gating Recipe",
        "type": "object",
        "required": ["version", "compensation", "transforms", "gates"],
        "properties": {
            "version": {"enum": [1, 2]},
            "compensation": {
                "type": "object",
                "required": ["mode"],
                "properties": {
                    "mode": {"enum": ["none", "fcs", "matrix"]},
                    "detectors": {"type": "array", "items": {"type": "string"}},
                    "matrix": {"type": "array", "items": {"type": "array", "items": {"type": "number"}}},
                },
            },
            "transforms": {"type": "object", "additionalProperties": transform_schema},
            "gates": {"type": "array", "items": gate_schema},
            "pending_gates": {"type": "array", "items": {"type": "object"}},
            "draft_gates": {"type": "array", "items": {"type": "object"}},
            "channel_roles": {"type": "object"},
            "sample_overrides": {"type": "object"},
            "display": {"type": "object"},
            "experiment": {"type": "object"},
            "provenance": {"type": "object"},
        },
    }
