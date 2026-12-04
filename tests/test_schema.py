import json
import unittest
from pathlib import Path

import jsonschema
import yaml


ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "buildingblocks_schema.json").read_text())


class ComponentTypeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        jsonschema.Draft202012Validator.check_schema(SCHEMA)
        cls.validator = jsonschema.Draft202012Validator(SCHEMA)

    def assert_component_valid(self, component, expected):
        document = {
            "buildingblocks": "0.2.1",
            "info": {"title": "Test"},
            "components": [component],
        }
        self.assertEqual(self.validator.is_valid(document), expected)

    def test_inventory_example_without_types(self):
        fixture = ROOT / "tests/fixtures/optional-component-type.yml"
        document = yaml.safe_load(fixture.read_text())
        self.validator.validate(document)

    def test_untyped_component_can_have_generic_properties_and_children(self):
        self.assert_component_valid({
            "name": "Container",
            "properties": {"custom": True},
            "children": [{"name": "Child"}],
        }, True)

    def test_component_types_have_no_special_rules(self):
        for component_type in (
            "Text", "Input", "Button", "Select", "List", "RadioGroup", "SplitButton",
            "Custom",
        ):
            with self.subTest(component_type=component_type):
                component = {"name": "Test", "type": component_type}
                self.assert_component_valid(component, True)
                self.assert_component_valid({**component, "properties": {}}, True)
                self.assert_component_valid({
                    **component,
                    "properties": {
                        "options": {"arbitrary": [1, None]},
                        "minLength": -1,
                        "custom": True,
                    },
                    "children": [{"name": "Child", "type": component_type}],
                }, True)

    def test_generic_component_validation_remains_enforced(self):
        self.assert_component_valid({"name": "Test", "type": None}, False)
        self.assert_component_valid({"name": "Test", "properties": []}, False)
        self.assert_component_valid({"name": "Test", "children": [{}]}, False)
        self.assert_component_valid({"name": "Test", "unknown": True}, False)
        self.assert_component_valid({"type": "Custom"}, False)

    def test_events_replace_features_and_allow_optional_target_and_reaction(self):
        self.assert_component_valid({"name": "Button", "events": [
            {"target": "calculateStory"},
            {"name": "Submit", "reaction": [{"scenario": {"name": "Works", "steps": []}}]},
        ]}, True)
        for event in ({"language": "en"}, {"tags": ["smoke"]},
                      {"children": []}, {"target": ""}):
            with self.subTest(event=event):
                self.assert_component_valid({"name": "Button", "events": [event]}, False)
        self.assert_component_valid({"name": "Button", "features": []}, False)

    def test_actions_can_be_event_sources_and_targets(self):
        document = {
            "buildingblocks": "0.2.3-SNAPSHOT",
            "info": {"title": "Test"},
            "components": [{"name": "Result", "id": "result"}],
            "actions": [{"name": "Calculate", "id": "calculate",
                         "events": [{"target": "result"}]}],
        }
        self.validator.validate(document)
        document["actions"][0]["events"] = [{"target": 123}]
        self.assertFalse(self.validator.is_valid(document))


if __name__ == "__main__":
    unittest.main()
