import copy
import json
import re
import unittest
from pathlib import Path

from quantaudit.import_presets import validate_preset

ROOT = Path(__file__).resolve().parent.parent


def _equal(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_equal(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_equal(x, y) for x, y in zip(a, b))
    return a == b


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def schema_errors(value, schema, root, path=""):
    """Validate the JSON Schema keywords used by the preset schema without extra dependencies."""
    errors = []

    def fail(message):
        errors.append(f"{path or '/'}: {message}")

    def sub(v, s, p=path):
        return schema_errors(v, s, root, p)

    known = {
        "$schema", "$id", "$defs", "$ref", "title", "description", "type", "const",
        "enum", "oneOf", "anyOf", "allOf", "not", "minimum", "exclusiveMinimum",
        "maximum", "minLength", "pattern", "minItems", "items", "uniqueItems",
        "minProperties", "properties", "required", "additionalProperties",
    }
    unknown = set(schema) - known
    if unknown:
        raise AssertionError(f"Unsupported schema keywords: {sorted(unknown)}")
    if "$ref" in schema:
        ref = schema["$ref"]
        assert ref.startswith("#/"), ref
        target = root
        for part in ref[2:].split("/"):
            target = target[part]
        errors.extend(sub(value, target))
    checks = {
        "null": lambda v: v is None,
        "boolean": lambda v: isinstance(v, bool),
        "object": lambda v: isinstance(v, dict),
        "array": lambda v: isinstance(v, list),
        "string": lambda v: isinstance(v, str),
        "number": _number,
        "integer": lambda v: _number(v) and (isinstance(v, int) or v.is_integer()),
    }
    if "type" in schema:
        types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(checks[t](value) for t in types):
            fail(f"expected {schema['type']}")
    if "const" in schema and not _equal(value, schema["const"]):
        fail("unexpected value")
    if "enum" in schema and not any(_equal(value, e) for e in schema["enum"]):
        fail(f"value not in {schema['enum']}")
    for keyword in ("oneOf", "anyOf", "allOf"):
        if keyword in schema:
            results = [sub(value, s) for s in schema[keyword]]
            matches = sum(not r for r in results)
            if keyword == "allOf":
                for r in results:
                    errors.extend(r)
            elif (keyword == "oneOf" and matches != 1) or (keyword == "anyOf" and matches == 0):
                fail(f"{keyword} matched {matches} alternatives")
    if "not" in schema and not sub(value, schema["not"]):
        fail("matches a forbidden schema")
    if _number(value):
        if "minimum" in schema and value < schema["minimum"]:
            fail("below minimum")
        if "exclusiveMinimum" in schema and value <= schema["exclusiveMinimum"]:
            fail("not above exclusive minimum")
        if "maximum" in schema and value > schema["maximum"]:
            fail("above maximum")
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            fail("string too short")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            fail("pattern mismatch")
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            fail("too few items")
        if "items" in schema:
            for i, item in enumerate(value):
                errors.extend(sub(item, schema["items"], f"{path}/{i}"))
        if schema.get("uniqueItems"):
            for i, item in enumerate(value):
                if any(_equal(item, prev) for prev in value[:i]):
                    fail("duplicate items")
                    break
    if isinstance(value, dict):
        if "minProperties" in schema and len(value) < schema["minProperties"]:
            fail("too few properties")
        for name in schema.get("required", []):
            if name not in value:
                fail(f"missing {name}")
        props = schema.get("properties", {})
        for name, item in value.items():
            if name in props:
                errors.extend(sub(item, props[name], f"{path}/{name}"))
            elif "additionalProperties" in schema:
                extra = schema["additionalProperties"]
                if extra is False:
                    fail(f"unknown field {name}")
                elif isinstance(extra, dict):
                    errors.extend(sub(item, extra, f"{path}/{name}"))
    return errors


class TestPresetSchema(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.store = json.loads((ROOT / "quantaudit/data/prop_presets.json").read_text(encoding="utf-8"))
        cls.schema = json.loads((ROOT / "docs/prop_presets.schema.json").read_text(encoding="utf-8"))

    def check_preset(self, preset):
        return (
            schema_errors(preset, self.schema["$defs"]["preset"], self.schema),
            validate_preset(preset["key"], preset),
        )

    def test_catalog_matches_schema(self):
        self.assertEqual(schema_errors(self.store, self.schema, self.schema), [])

    def test_catalog_passes_full_jsonschema_when_available(self):
        try:
            import jsonschema
        except ImportError:
            self.skipTest("jsonschema is not installed")
        jsonschema.Draft202012Validator.check_schema(self.schema)
        jsonschema.Draft202012Validator(self.schema).validate(self.store)

    def test_legacy_formats_are_accepted(self):
        original = self.store["presets"]["ftmo_2step_phase1"]
        for balance in (0, 0.0, 50000, "account_size"):
            with self.subTest(balance=balance):
                p = copy.deepcopy(original)
                p["funded"]["start_balance"] = balance
                self.assertEqual(self.check_preset(p), ([], []))
        for key in ("apex_eod_50k", "takeprofittrader_classic_50k", "ftmo_2step_phase1"):
            p = copy.deepcopy(self.store["presets"][key])
            self.assertEqual(self.check_preset(p), ([], []))
        p = copy.deepcopy(self.store["presets"]["apex_eod_50k"])
        h = p["history"][0]
        h["rules"] = h.pop("changes")
        h.pop("source_url")
        self.assertEqual(self.check_preset(p), ([], []))

    def test_invalid_nested_formats_are_rejected(self):
        base = self.store["presets"]["apex_eod_50k"]
        mutations = {
            "negative balance": lambda p: p["funded"].update(start_balance=-1),
            "boolean balance": lambda p: p["funded"].update(start_balance=False),
            "null balance": lambda p: p["funded"].update(start_balance=None),
            "unknown balance": lambda p: p["funded"].update(start_balance="starting_cash"),
            "phase field": lambda p: p.update(additional_phases=[{"profit_target": 1000, "unexpected": 1}]),
            "phase source": lambda p: p.update(additional_phases=[{"profit_target": 1000, "source_url": "invalid"}]),
            "phase date": lambda p: p.update(additional_phases=[{"profit_target": 1000, "checked_date": "invalid"}]),
            "missing history rules": lambda p: p["history"][0].pop("changes"),
            "both history forms": lambda p: p["history"][0].update(rules={}),
            "history field": lambda p: p["history"][0].update(unexpected=1),
            "history source": lambda p: p["history"][0].update(source_url="invalid"),
            "history change": lambda p: p["history"][0]["changes"].update(unexpected=1),
            "history target": lambda p: p["history"][0]["changes"].update(profit_target=-1),
        }
        for name, mutate in mutations.items():
            with self.subTest(name=name):
                p = copy.deepcopy(base)
                mutate(p)
                schema, validation = self.check_preset(p)
                self.assertTrue(schema, name)
                self.assertTrue(validation, name)


if __name__ == "__main__":
    unittest.main()
