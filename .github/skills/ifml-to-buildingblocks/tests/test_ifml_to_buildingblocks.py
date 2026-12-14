import base64
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import urllib.parse
import zlib

import sys

import jsonschema
import yaml

SCRIPT_DIR = Path(__file__).resolve().parents[1] / "scripts"
SCRIPT = SCRIPT_DIR / "ifml-to-buildingblocks.py"
spec = importlib.util.spec_from_file_location("ifml_to_buildingblocks", SCRIPT)
if spec is None or spec.loader is None:
    raise ImportError(f"Could not load converter at {SCRIPT}")
convert_ifml = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = convert_ifml
spec.loader.exec_module(convert_ifml)


def diagram(cells: str) -> str:
    return f"""<mxfile><diagram name="Page-1"><mxGraphModel><root>
      <mxCell id="0"/><mxCell id="1" parent="0"/>{cells}
    </root></mxGraphModel></diagram></mxfile>"""


class ConvertIfmlTests(unittest.TestCase):
    def test_yaml_scalars_are_plain_when_safe_and_quoted_when_ambiguous(self):
        plain = [
            "Homepage", "Alert Dialog", "1.2.3", "2.4.10-SNAPSHOT",
            "https://example.com/a#fragment", "-item", "a:b", "café",
        ]
        quoted = [
            "", " leading", "trailing ", "true", "No", "null", "~", "42",
            "0xFF", "0o17", "1e3", ".NaN", "1:23", "2026-11-28",
            "2026-11-28T11:13:46Z", "a: b", "a:", "a # comment",
            "# comment", "- item", ":symbol", "[one, two]", "a\nb", "a\u2028b",
            "<<", "=",
        ]
        for value in plain:
            with self.subTest(value=value):
                self.assertEqual(convert_ifml._yaml_scalar(value), value)
        for value in quoted:
            with self.subTest(value=value):
                self.assertEqual(convert_ifml._yaml_scalar(value), json.dumps(value))
        self.assertEqual(convert_ifml._yaml_scalar("👋: wave"), '"👋: wave"')

    def test_yaml_emitter_quotes_ambiguous_strings_in_each_property(self):
        output = convert_ifml._emit_yaml({
            "schema": "https://example.com/schema.json",
            "version": "1.2.3",
            "title": "true",
            "components": [
                {"type": "List", "name": "a: b", "id": "ListComponent", "children": [
                    {"name": "42"},
                ]},
                {"name": "Submit", "id": "SubmitButton", "events": [
                    {"name": "Saved", "target": "SaveAction"},
                ]},
            ],
            "actions": [{"name": "off"}],
        })
        self.assertEqual(output, (
            "# yaml-language-server: $schema=https://example.com/schema.json\n"
            "buildingblocks: 1.2.3\n"
            'info:\n  title: "true"\n'
            'components:\n  - type: List\n    name: "a: b"\n'
            '    id: ListComponent\n'
            '    children:\n      - name: "42"\n'
            '  - name: Submit\n    id: SubmitButton\n'
            '    events:\n      - name: Saved\n        target: SaveAction\n'
            'actions:\n  - name: "off"\n'
        ))

    def convert_and_validate(self, path):
        output, omissions = convert_ifml.convert(path)
        schema = json.loads(convert_ifml.SCHEMA.read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator(schema).validate(yaml.safe_load(output))
        return output, omissions

    def test_event_name_is_required_by_schema(self):
        schema = json.loads(convert_ifml.SCHEMA.read_text(encoding="utf-8"))
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.Draft202012Validator(schema["$defs"]["event"]).validate({})

    def test_mad_lib_event_flows_generate_valid_yaml(self):
        source = diagram("""
          <mxCell id="form" parent="1" vertex="1" style="childLayout=stackLayout;"/>
          <mxCell id="form-header" parent="form" vertex="1" value="Mad Lib"/>
          <mxCell id="form-body" parent="form" vertex="1" style="swimlane;"/>
          <mxCell id="noun" parent="form-body" vertex="1" value="«Input» Noun" style="shape=mxgraph.bpmn.task2;"/>
          <mxCell id="verb" parent="form-body" vertex="1" value="«Input» Verb" style="shape=mxgraph.bpmn.task2;"/>
          <mxCell id="adjective" parent="form-body" vertex="1" value="«Input» Adjective" style="shape=mxgraph.bpmn.task2;"/>
          <mxCell id="adverb" parent="form-body" vertex="1" value="«Input» Adverb" style="shape=mxgraph.bpmn.task2;"/>
          <mxCell id="submit" parent="form-body" vertex="1" value="«Button» Submit" style="shape=mxgraph.bpmn.task2;"/>
          <mxCell id="result" parent="1" vertex="1" style="childLayout=stackLayout;"/>
          <mxCell id="result-header" parent="result" vertex="1" value="«Modal» Result"/>
          <mxCell id="result-body" parent="result" vertex="1" style="swimlane;"/>
          <mxCell id="message" parent="result-body" vertex="1" value="«Text» Message" style="shape=mxgraph.bpmn.task2;"/>
          <mxCell id="close" parent="result-body" vertex="1" value="«Button» Close" style="shape=mxgraph.bpmn.task2;"/>
          <mxCell id="calculate" parent="1" vertex="1" value="Calculate story" style="shape=hexagon;"/>
          <mxCell id="flow1" parent="1" edge="1" source="submit" target="calculate" value="Story Requested" style="startArrow=oval;endArrow=block;"/>
          <mxCell id="flow2" parent="1" edge="1" source="calculate" target="result-body" value="Story Calculated" style="startArrow=oval;endArrow=block;"/>
        """)
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "mad-lib.drawio"
            output_path = Path(temp_dir) / "mad-lib.yml"
            path.write_text(source, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(SCRIPT), str(path), str(output_path)],
                capture_output=True, text=True, check=True,
            )
            document = yaml.safe_load(output_path.read_text(encoding="utf-8"))

        schema = json.loads(convert_ifml.SCHEMA.read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator.check_schema(schema)
        jsonschema.Draft202012Validator(schema).validate(document)
        self.assertEqual(result.stderr, "")
        form, modal = document["components"]
        submit = next(child for child in form["children"] if child["name"] == "Submit")
        self.assertEqual(submit["events"], [
            {"name": "Story Requested", "target": "CalculateStoryAction"},
        ])
        self.assertEqual(modal["id"], "ResultModal")
        self.assertEqual(document["actions"], [{
            "name": "Calculate story", "id": "CalculateStoryAction",
            "events": [{"name": "Story Calculated", "target": "ResultModal"}]
        }])
        for component in [form, *form["children"], *modal["children"]]:
            self.assertNotIn("id", component)

    def test_select_components_with_event_flows_are_resolved(self):
        source = diagram("""
          <mxCell id="example" parent="1" vertex="1" style="childLayout=stackLayout;"/>
          <mxCell id="example-header" parent="example" vertex="1" value="Example"/>
          <mxCell id="example-body" parent="example" vertex="1" style="swimlane;"/>
          <mxCell id="settings" parent="example-body" vertex="1" style="childLayout=stackLayout;"/>
          <mxCell id="settings-header" parent="settings" vertex="1" value="«Page» Settings"/>
          <mxCell id="settings-body" parent="settings" vertex="1" style="swimlane;"/>
          <mxCell id="language" parent="settings-body" vertex="1"
            value="&lt;div&gt;«Select»&lt;/div&gt;&lt;span&gt;Primary language&lt;/span&gt;"
            style="shape=mxgraph.bpmn.task2;"/>
          <mxCell id="date-format" parent="settings-body" vertex="1"
            value="&lt;div&gt;«Select»&lt;/div&gt;&lt;span&gt;Date format&lt;/span&gt;"
            style="shape=mxgraph.bpmn.task2;"/>
          <mxCell id="update-settings" parent="1" vertex="1" value="Update user settings"
            style="shape=hexagon;"/>
          <mxCell id="language-flow" parent="1" edge="1" source="language"
            target="update-settings" style="startArrow=oval;endArrow=block;"/>
          <mxCell id="language-label" parent="language-flow" vertex="1" value="selected"
            style="edgeLabel;"/>
          <mxCell id="date-format-flow" parent="1" edge="1" source="date-format"
            target="update-settings" style="startArrow=oval;endArrow=block;"/>
          <mxCell id="date-format-label" parent="date-format-flow" vertex="1" value="selected"
            style="edgeLabel;"/>
        """)
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "settings.drawio"
            path.write_text(source, encoding="utf-8")
            output, omissions = self.convert_and_validate(path)

        document = yaml.safe_load(output)
        settings = document["components"][0]["children"][0]
        self.assertEqual(settings["children"], [
            {
                "type": "Select",
                "name": "Primary language",
                "events": [{"name": "selected", "target": "UpdateUserSettingsAction"}],
            },
            {
                "type": "Select",
                "name": "Date format",
                "events": [{"name": "selected", "target": "UpdateUserSettingsAction"}],
            },
        ])
        self.assertEqual(document["actions"], [{
            "name": "Update user settings",
            "id": "UpdateUserSettingsAction",
        }])
        self.assertEqual(omissions, [])

    def test_unique_target_ids_and_unresolved_or_unsupported_flows(self):
        source = diagram("""
          <mxCell id="source" parent="1" vertex="1" value="«Button» Go" style="shape=mxgraph.bpmn.task2;"/>
          <mxCell id="a" parent="1" vertex="1" value="Same name" style="shape=hexagon;"/>
          <mxCell id="b" parent="1" vertex="1" value="Same name" style="shape=hexagon;"/>
          <mxCell id="c" parent="1" vertex="1" value="Same name 2" style="shape=hexagon;"/>
          <mxCell id="d" parent="1" vertex="1" value="Same name" style="shape=hexagon;"/>
          <mxCell id="e1" parent="1" edge="1" source="source" target="a" value="Click" style="startArrow=oval;endArrow=block;"/>
          <mxCell id="e2" parent="1" edge="1" source="source" target="b" value="Second Selected" style="startArrow=oval;endArrow=block;"/>
          <mxCell id="e3" parent="1" edge="1" source="source" target="c" value="Third Selected" style="startArrow=oval;endArrow=block;"/>
          <mxCell id="e4" parent="1" edge="1" source="source" target="d" value="Fourth Selected" style="startArrow=oval;endArrow=block;"/>
          <mxCell id="e5" parent="1" edge="1" source="source" target="a" value="Selected Again" style="startArrow=oval;endArrow=block;"/>
          <mxCell id="e6" parent="1" edge="1" source="source" target="missing" style="startArrow=oval;endArrow=block;"/>
          <mxCell id="e7" parent="1" edge="1" source="source" target="source" style="dashed=1;endArrow=classic;"/>
        """)
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "diagram.drawio"
            path.write_text(source, encoding="utf-8")
            output, omissions = self.convert_and_validate(path)
        document = yaml.safe_load(output)
        self.assertEqual([action["id"] for action in document["actions"]],
                         ["SameNameAction", "SameNameAction2", "SameName2Action",
                          "SameNameAction3"])
        self.assertEqual(document["components"][0]["events"], [
            {"name": "Click", "target": "SameNameAction"},
            {"name": "Second Selected", "target": "SameNameAction2"},
            {"name": "Third Selected", "target": "SameName2Action"},
            {"name": "Fourth Selected", "target": "SameNameAction3"},
            {"name": "Selected Again", "target": "SameNameAction"},
        ])
        self.assertNotIn("id", document["components"][0])
        self.assertEqual(len(omissions), 2)
        self.assertIn("could not be resolved", omissions[0]["reason"])
        self.assertIn("not a supported event flow", omissions[1]["reason"])

    def test_target_ids_are_unique_across_diagram_pages(self):
        page = """<mxGraphModel><root>
          <mxCell id="0"/><mxCell id="1" parent="0"/>
          <mxCell id="source" parent="1" vertex="1" value="«Button» Go" style="shape=mxgraph.bpmn.task2;"/>
          <mxCell id="target" parent="1" vertex="1" value="Calculate story" style="shape=hexagon;"/>
          <mxCell id="flow" parent="1" edge="1" source="source" target="target" value="Story Calculated" style="startArrow=oval;endArrow=block;"/>
        </root></mxGraphModel>"""
        source = f"<mxfile><diagram>{page}</diagram><diagram>{page}</diagram></mxfile>"
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "pages.drawio"
            path.write_text(source, encoding="utf-8")
            output, omissions = self.convert_and_validate(path)
        document = yaml.safe_load(output)
        self.assertEqual([action["id"] for action in document["actions"]],
                         ["CalculateStoryAction", "CalculateStoryAction2"])
        self.assertEqual([item["events"][0]["target"] for item in document["components"]],
                         ["CalculateStoryAction", "CalculateStoryAction2"])
        self.assertEqual(omissions, [])

    def test_target_id_normalizes_capitals_and_non_word_names(self):
        used_ids = set()
        self.assertEqual(convert_ifml._target_id("CREATE story", "Action", used_ids),
                         "CreateStoryAction")
        self.assertEqual(convert_ifml._target_id("123 choices", "Component", used_ids),
                         "Component123ChoicesComponent")
        self.assertEqual(convert_ifml._target_id("!!!", "Component", used_ids),
                         "ComponentComponent")
        self.assertEqual(convert_ifml._target_id("???", "Component", used_ids),
                         "ComponentComponent2")

    def test_target_ids_include_component_type_or_component_suffix(self):
        source = diagram("""
          <mxCell id="source" parent="1" vertex="1" value="Source"
            style="shape=mxgraph.bpmn.task2;"/>
          <mxCell id="typed" parent="1" vertex="1" value="«Alert Dialog» Greeting"/>
          <mxCell id="plain" parent="1" vertex="1" value="Dashboard" style="text;"/>
          <mxCell id="typed-flow" parent="1" edge="1" source="source" target="typed"
            value="Greeting Opened" style="startArrow=oval;endArrow=block;"/>
          <mxCell id="plain-flow" parent="1" edge="1" source="source" target="plain"
            value="Dashboard Opened" style="startArrow=oval;endArrow=block;"/>
        """)
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "diagram.drawio"
            path.write_text(source, encoding="utf-8")
            output, omissions = self.convert_and_validate(path)

        document = yaml.safe_load(output)
        self.assertEqual(document["components"][0]["events"], [
            {"name": "Greeting Opened", "target": "GreetingAlertDialog"},
            {"name": "Dashboard Opened", "target": "DashboardComponent"},
        ])
        self.assertEqual([item["id"] for item in document["components"][1:]],
                         ["GreetingAlertDialog", "DashboardComponent"])
        self.assertEqual(omissions, [])

    def test_unlabeled_event_flow_aborts_with_component_name(self):
        source = diagram("""
          <mxCell id="source" parent="1" vertex="1" value="«Button» Go"
            style="shape=mxgraph.bpmn.task2;"/>
          <mxCell id="target" parent="1" vertex="1" value="Calculate story" style="shape=hexagon;"/>
          <mxCell id="flow" parent="1" edge="1" source="source" target="target"
            style="startArrow=oval;endArrow=block;"/>
        """)
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "diagram.drawio"
            output_path = Path(temp_dir) / "output.yml"
            path.write_text(source, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(SCRIPT), str(path), str(output_path)],
                capture_output=True, text=True,
            )

        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr.strip(), "ERROR: Event on component 'Go' has no name.")
        self.assertFalse(output_path.exists())

    def test_required_properties_for_container_are_not_invented(self):
        source = diagram("""
          <mxCell id="select" parent="1" vertex="1" style="childLayout=stackLayout;"/>
          <mxCell id="header" parent="select" vertex="1" value="«Select» Choice"/>
          <mxCell id="body" parent="select" vertex="1" style="swimlane;"/>
          <mxCell id="child" parent="body" vertex="1" value="«Button» Go" style="shape=mxgraph.bpmn.task2;"/>
          <mxCell id="flow" parent="1" edge="1" source="child" target="body" value="Child Selected" style="startArrow=oval;endArrow=block;"/>
        """)
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "diagram.drawio"
            path.write_text(source, encoding="utf-8")
            output, omissions = self.convert_and_validate(path)
        self.assertEqual(yaml.safe_load(output)["components"], [{"type": "Button", "name": "Go"}])
        self.assertEqual(len(omissions), 2)
        self.assertIn("requires schema properties", omissions[0]["reason"])
        self.assertIn("could not be resolved", omissions[1]["reason"])
    def test_schema_version_and_directive_follow_schema_id(self):
        tagged_url = "https://example.com/refs/tags/1.2.3/buildingblocks_schema.json"
        snapshot_url = "https://example.com/refs/heads/main/buildingblocks_schema.json"
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            schema = root / "buildingblocks_schema.json"
            readme = root / "README.md"
            source = root / "diagram.drawio"
            source.write_text(diagram(""), encoding="utf-8")
            with patch.object(convert_ifml, "SCHEMA", schema), patch.object(
                convert_ifml, "README", readme
            ):
                schema.write_text(json.dumps({"$id": tagged_url}), encoding="utf-8")
                output, _ = convert_ifml.convert(source)
                self.assertTrue(output.startswith(
                    f'# yaml-language-server: $schema={tagged_url}\nbuildingblocks: 1.2.3\n'
                ))

                schema.write_text(json.dumps({"$id": snapshot_url}), encoding="utf-8")
                for value in ('2.4.9', '"2.4.9"', "'2.4.9'"):
                    with self.subTest(value=value):
                        readme.write_text(
                            'buildingblocks: 8.8.8\n'
                            '## Usage\n\n```yaml\n'
                            '# yaml-language-server: $schema=https://example.com/refs/tags/9.9.9/schema.json\n'
                            f'buildingblocks: {value}\n'
                            '```\n\n```yml\nbuildingblocks: 5.6.7\n```\n',
                            encoding="utf-8",
                        )
                        output, _ = convert_ifml.convert(source)
                        self.assertTrue(output.startswith(
                            f'# yaml-language-server: $schema={snapshot_url}\nbuildingblocks: 2.4.10-SNAPSHOT\n'
                        ))

    def test_invalid_tag_and_missing_readme_version_are_errors(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            schema = root / "schema.json"
            readme = root / "README.md"
            readme.write_text("No usage example\n", encoding="utf-8")
            with patch.object(convert_ifml, "SCHEMA", schema), patch.object(
                convert_ifml, "README", readme
            ):
                schema.write_text(json.dumps({
                    "$id": "https://example.com/refs/tags/not-a-version/schema.json"
                }), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "valid version tag"):
                    convert_ifml._read_schema_info()
                schema.write_text(json.dumps({
                    "$id": "https://example.com/refs/heads/main/schema.json"
                }), encoding="utf-8")
                readme.write_text(
                    "## Usage\n```yaml\ninfo: {}\n```\n"
                    "```yaml\nbuildingblocks: 1.2.3\n```\n",
                    encoding="utf-8",
                )
                with self.assertRaisesRegex(ValueError, "README usage example"):
                    convert_ifml._read_schema_info()

    def test_maps_view_containers_and_components(self):
        source = diagram("""
          <mxCell id="10" parent="1" vertex="1" value=""
            style="childLayout=stackLayout;"><mxGeometry as="geometry"/></mxCell>
          <mxCell id="11" parent="10" vertex="1" value="Homepage"
            style="align=left;"><mxGeometry as="geometry"/></mxCell>
          <mxCell id="12" parent="10" vertex="1" value=""
            style="swimlane=1;"><mxGeometry as="geometry"/></mxCell>
          <mxCell id="13" parent="12" vertex="1"
            value="&lt;div&gt;«Text»&lt;/div&gt;&lt;span&gt;Headline&lt;/span&gt;"
            style="shape=mxgraph.bpmn.task2;"><mxGeometry as="geometry"/></mxCell>
          <mxCell id="14" parent="12" vertex="1"
            value="&lt;div&gt;«Input»&lt;/div&gt;&lt;span&gt;Name&lt;/span&gt;"
            style="shape=mxgraph.bpmn.task2;"><mxGeometry as="geometry"/></mxCell>
          <mxCell id="15" parent="12" vertex="1" value=""
            style="childLayout=stackLayout;"><mxGeometry y="200" as="geometry"/></mxCell>
          <mxCell id="18" parent="15" vertex="1" value="«Alert Dialog» Greeting"/>
          <mxCell id="16" parent="15" vertex="1" value=""
            style="swimlane=1;"><mxGeometry as="geometry"/></mxCell>
          <mxCell id="17" parent="16" vertex="1"
            value="&lt;div&gt;«Button»&lt;/div&gt;&lt;span&gt;Close&lt;/span&gt;"
            style="shape=mxgraph.bpmn.task2;"><mxGeometry as="geometry"/></mxCell>
        """)
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "desktop.ifml.drawio"
            path.write_text(source, encoding="utf-8")
            output, omissions = self.convert_and_validate(path)

        schema = json.loads(convert_ifml.SCHEMA.read_text(encoding="utf-8"))
        self.assertIn(schema["$id"], output)
        self.assertIn(f'buildingblocks: {convert_ifml._read_schema_info()[0]}', output)
        self.assertNotIn('type: Window', output)
        self.assertIn('- name: Homepage', output)
        self.assertIn('type: Alert Dialog', output)
        self.assertIn('name: Headline', output)
        self.assertIn('name: Name', output)
        self.assertIn('name: Close', output)
        self.assertEqual(omissions, [])

    def test_maps_rectangular_component_parts_inside_nested_view_component(self):
        source = diagram("""
          <mxCell id="outer" parent="1" vertex="1" style="childLayout=stackLayout;"/>
          <mxCell id="outer-header" parent="outer" vertex="1" value="«Foo» Bar"/>
          <mxCell id="outer-icon" parent="outer-header" vertex="1" style="shape=component;"/>
          <mxCell id="outer-body" parent="outer" vertex="1" style="swimlane;"/>
          <mxCell id="inner" parent="outer-body" vertex="1" style="childLayout=stackLayout;"/>
          <mxCell id="inner-header" parent="inner" vertex="1" value="Baz"/>
          <mxCell id="inner-icon" parent="inner-header" vertex="1" style="shape=component;"/>
          <mxCell id="inner-body" parent="inner" vertex="1" style="swimlane;"/>
          <mxCell id="eggs" parent="inner-body" vertex="1"
            style="rounded=0;whiteSpace=wrap;html=1;align=left;spacingLeft=7;"
            value="&lt;div style=&quot;font-size: 11px;&quot;&gt;Eggs&lt;/div&gt;">
            <mxGeometry y="60" x="20" as="geometry"/>
          </mxCell>
          <mxCell id="spam" parent="inner-body" vertex="1"
            style="rounded=0;whiteSpace=wrap;html=1;align=left;spacingLeft=7;"
            value="&lt;div style=&quot;font-size: 11px;&quot;&gt;Spam&lt;/div&gt;">
            <mxGeometry y="10" x="20" as="geometry"/>
          </mxCell>
        """)
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "diagram.drawio"
            output_path = Path(temp_dir) / "output.yml"
            path.write_text(source, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(SCRIPT), str(path), str(output_path)],
                capture_output=True, text=True, check=True,
            )
            output = output_path.read_text(encoding="utf-8")

        schema = json.loads(convert_ifml.SCHEMA.read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator(schema).validate(yaml.safe_load(output))
        self.assertEqual(output, (
            f"# yaml-language-server: $schema={schema['$id']}\n"
            f"buildingblocks: {convert_ifml._read_schema_info()[0]}\n"
            "info:\n  title: Bar\n"
            "components:\n  - type: Foo\n    name: Bar\n"
            "    children:\n      - name: Baz\n"
            "        children:\n          - name: Spam\n          - name: Eggs\n"
        ))
        self.assertEqual(result.stderr, "")

    def test_component_parts_support_flows_and_preserve_ambiguous_omissions(self):
        source = diagram("""
          <mxCell id="container" parent="1" vertex="1" style="childLayout=stackLayout;"/>
          <mxCell id="header" parent="container" vertex="1" value="View"/>
          <mxCell id="body" parent="container" vertex="1" style="swimlane;"/>
          <mxCell id="part" parent="body" vertex="1" value="Spam"
            style="rounded=0;whiteSpace=wrap;html=1;"/>
          <mxCell id="binding" parent="body" vertex="1" value="«DataBinding» Items"
            style="rounded=0;whiteSpace=wrap;html=1;"/>
          <mxCell id="label" parent="body" vertex="1" value="Ambiguous"
            style="html=1;"/>
          <mxCell id="outside" parent="1" vertex="1" value="Outside"
            style="rounded=0;whiteSpace=wrap;html=1;"/>
          <mxCell id="flow" parent="1" edge="1" source="header" target="part"
            value="Selected" style="startArrow=oval;endArrow=block;"/>
        """)
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "diagram.drawio"
            path.write_text(source, encoding="utf-8")
            output, omissions = self.convert_and_validate(path)

        self.assertEqual(yaml.safe_load(output)["components"], [{
            "name": "View",
            "children": [{"name": "Spam", "id": "SpamComponent"}],
            "events": [{"name": "Selected", "target": "SpamComponent"}],
        }])
        self.assertEqual([item["cell"] for item in omissions], ["binding", "label", "outside"])

    def test_component_parts_in_leaf_container_are_promoted(self):
        source = diagram("""
          <mxCell id="outer" parent="1" vertex="1" style="childLayout=stackLayout;"/>
          <mxCell id="outer-header" parent="outer" vertex="1" value="View"/>
          <mxCell id="outer-body" parent="outer" vertex="1" style="swimlane;"/>
          <mxCell id="leaf" parent="outer-body" vertex="1" style="childLayout=stackLayout;"/>
          <mxCell id="leaf-header" parent="leaf" vertex="1" value="«Button» Button"/>
          <mxCell id="leaf-body" parent="leaf" vertex="1" style="swimlane;"/>
          <mxCell id="part" parent="leaf-body" vertex="1" value="Part"
            style="rounded=0;whiteSpace=wrap;html=1;"/>
        """)
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "diagram.drawio"
            path.write_text(source, encoding="utf-8")
            output, omissions = self.convert_and_validate(path)

        self.assertEqual(yaml.safe_load(output)["components"], [{
            "name": "View",
            "children": [{"type": "Button", "name": "Button"}, {"name": "Part"}],
        }])
        self.assertEqual(len(omissions), 1)
        self.assertIn("promoted", omissions[0]["reason"])

    def test_maps_actions_and_reports_unrepresentable_elements(self):
        source = diagram("""
          <mxCell id="20" parent="1" vertex="1" value="Send"
            style="shape=hexagon;"/><mxGeometry as="geometry"/>
          <mxCell id="21" parent="1" vertex="1" value="«DataBinding» Items"
            style="rounded=0;whiteSpace=wrap;"/>
          <mxCell id="22" parent="1" vertex="1" value="«ActivationExpression» x = 1"
            style="shape=note;"/>
          <mxCell id="23" parent="1" vertex="1" value="contact → contactID"
            style="shape=parallelogram;"/>
          <mxCell id="24" parent="1" vertex="1" value=""
            style="shape=mxgraph.bpmn.event;"/>
          <mxCell id="25" parent="1" edge="1" value=""
            style="dashed=1;endArrow=classic;"/>
        """)
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "diagram.drawio"
            path.write_text(source, encoding="utf-8")
            output, omissions = self.convert_and_validate(path)

        self.assertIn('actions:\n  - name: Send', output)
        self.assertEqual(len(omissions), 5)
        self.assertTrue(any("component part" in item["reason"] for item in omissions))
        self.assertTrue(any("annotation" in item["reason"] for item in omissions))
        self.assertTrue(any("Parameter binding" in item["reason"] for item in omissions))
        self.assertTrue(any("event" in item["reason"] for item in omissions))
        self.assertTrue(any("flow/relationship" in item["reason"] for item in omissions))

    def test_omits_nameless_components_and_types_with_required_properties(self):
        source = diagram("""
          <mxCell id="30" parent="1" vertex="1" value="Unknown"
            style="shape=mxgraph.bpmn.task2;"/>
          <mxCell id="31" parent="1" vertex="1" value="«SplitButton» Choose"
            style="shape=mxgraph.bpmn.task2;"/>
          <mxCell id="32" parent="1" vertex="1" value="«Button»"
            style="shape=mxgraph.bpmn.task2;"/>
        """)
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "diagram.drawio"
            path.write_text(source, encoding="utf-8")
            output, omissions = self.convert_and_validate(path)

        self.assertIn('components:\n  - name: Unknown\n', output)
        self.assertNotIn("Choose", output)
        self.assertNotIn('Button', output)
        self.assertEqual(len(omissions), 2)
        self.assertTrue(any("schema properties" in item["reason"] for item in omissions))
        self.assertTrue(any("name could not be inferred" in item["reason"] for item in omissions))

    def test_maps_module_text_and_list_components(self):
        source = diagram("""
          <mxCell id="40" parent="1" vertex="1" value=""
            style="childLayout=stackLayout;fillColor=#f5f5f5;strokeColor=#666666;"/>
          <mxCell id="41" parent="40" vertex="1" value="PreferenceSetter"/>
          <mxCell id="42" parent="40" vertex="1" value="" style="swimlane=1;"/>
          <mxCell id="43" parent="42" vertex="1" value="Text"
            style="text;html=1;"/>
          <mxCell id="44" parent="42" vertex="1" value="«List» MessageList"
            style="text;html=1;"/>
        """)
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "module.drawio"
            path.write_text(source, encoding="utf-8")
            output, omissions = self.convert_and_validate(path)

        self.assertNotIn('type: Module', output)
        self.assertIn('- name: PreferenceSetter', output)
        self.assertNotIn('type: Text', output)
        self.assertIn('- name: Text', output)
        self.assertNotIn('name: MessageList', output)
        self.assertEqual(len(omissions), 1)
        self.assertIn("requires schema properties", omissions[0]["reason"])

    def test_preserves_explicit_container_stereotypes(self):
        source = diagram("""
          <mxCell id="RuopQsZhlrRQ3c0LH_m9-31" parent="1" style="fontStyle=1;align=left;verticalAlign=top;childLayout=stackLayout;horizontal=1;horizontalStack=0;resizeParent=1;resizeParentMax=0;resizeLast=0;marginBottom=0;allowArrows=0;connectable=0;strokeColor=#000000;strokeWidth=1;fontSize=12;fillColor=default;shadow=0;dropTarget=0;" value="" vertex="1">
            <mxGeometry height="410" width="500" x="-770" y="-110" as="geometry" />
          </mxCell>
          <mxCell id="RuopQsZhlrRQ3c0LH_m9-32" parent="RuopQsZhlrRQ3c0LH_m9-31" style="html=1;align=left;spacingLeft=10;verticalAlign=middle;strokeColor=default;fillColor=none;fontStyle=0;strokeWidth=1;fontSize=14;" value="«Modal» Inventory item dialog" vertex="1">
            <mxGeometry height="30" width="500" as="geometry" />
          </mxCell>
          <mxCell id="RuopQsZhlrRQ3c0LH_m9-34" parent="RuopQsZhlrRQ3c0LH_m9-31" style="swimlane;swimlaneBody=1;swimlaneHead=1;horizontal=1;swimlaneLine=0;collapsible=0;fontStyle=0;strokeColor=none;strokeWidth=1;fontSize=12;fillColor=none;" value="" vertex="1">
            <mxGeometry height="380" width="500" y="30" as="geometry" />
          </mxCell>
          <mxCell id="40" parent="1" vertex="1"
            style="childLayout=stackLayout;fillColor=#f5f5f5;"/>
          <mxCell id="41" parent="40" vertex="1" value="«View Container» Settings"/>
          <mxCell id="42" parent="40" vertex="1" style="swimlane=1;"/>
        """)
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "diagram.drawio"
            path.write_text(source, encoding="utf-8")
            output, omissions = self.convert_and_validate(path)

        self.assertIn('type: Modal\n    name: Inventory item dialog', output)
        self.assertIn('type: View Container\n    name: Settings', output)
        self.assertNotIn("type:", output.split("Settings")[1])
        self.assertNotIn('type: Alert Dialog', output)
        self.assertEqual(omissions, [])

    def test_reads_compressed_drawio_pages(self):
        inner = '<mxGraphModel><root><mxCell id="0"/><mxCell id="1" parent="0"/><mxCell id="2" parent="1" vertex="1" value="Do it" style="shape=hexagon;"/></root></mxGraphModel>'
        compressed = zlib.compressobj(wbits=-zlib.MAX_WBITS)
        payload = compressed.compress(urllib.parse.quote(inner).encode("utf-8")) + compressed.flush()
        source = f"<mxfile><diagram>{base64.b64encode(payload).decode('ascii')}</diagram></mxfile>"
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "compressed.drawio"
            path.write_text(source, encoding="utf-8")
            output, omissions = self.convert_and_validate(path)

        self.assertIn('name: Do it', output)
        self.assertEqual(omissions, [])

    def test_cli_writes_complete_yaml_to_file_and_keeps_omissions_on_stderr(self):
        source = diagram("""
          <mxCell id="20" parent="1" vertex="1" value="Send"
            style="shape=hexagon;"/>
          <mxCell id="21" parent="1" edge="1" value="Flow"/>
          <mxCell id="22" parent="1" vertex="1" value="Unsupported"
            style="shape=mxgraph.example.internal;"/>
        """)
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "diagram.drawio"
            output_path = Path(temp_dir) / "output.yaml"
            path.write_text(source, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(SCRIPT), str(path), str(output_path)],
                capture_output=True, text=True, check=True,
            )
            output = output_path.read_text(encoding="utf-8")

        self.assertEqual(result.stdout, "")
        schema = json.loads(convert_ifml.SCHEMA.read_text(encoding="utf-8"))
        self.assertEqual(output, (
            f"# yaml-language-server: $schema={schema['$id']}\n"
            f'buildingblocks: {convert_ifml._read_schema_info()[0]}\n'
            'info:\n  title: Diagram\n'
            'components: []\n'
            'actions:\n  - name: Send\n'
        ))
        self.assertIn("Omissions:", result.stderr)
        self.assertIn("Flow", result.stderr)
        self.assertIn("Diagram element 22 (Unsupported)", result.stderr)
        self.assertNotIn("mxgraph.example.internal", result.stderr)

    def test_cli_rejects_non_files_and_does_not_overwrite_input(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "diagram.drawio"
            source = diagram("")
            path.write_text(source, encoding="utf-8")
            hardlink = Path(temp_dir) / "same-file.yaml"
            hardlink.hardlink_to(path)
            script = str(SCRIPT)
            for input_path, output_path in [
                (str(path), str(path)),
                (str(path), str(hardlink)),
                ("/dev/stdin", str(Path(temp_dir) / "output.yaml")),
                (str(path), "/dev/stdout"),
            ]:
                with self.subTest(input_path=input_path, output_path=output_path):
                    result = subprocess.run(
                        [sys.executable, script, input_path, output_path],
                        input="", capture_output=True, text=True,
                    )
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(result.stdout, "")
                    self.assertIn("ERROR:", result.stderr)
            self.assertEqual(path.read_text(encoding="utf-8"), source)

    def test_reports_missing_or_invalid_diagram_in_plain_language(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "diagram.drawio"
            for source, expected in [
                ("<mxfile/>", "No diagram page was found"),
                ("<mxfile><diagram>not a compressed page</diagram></mxfile>",
                 "Could not read the compressed diagram page"),
            ]:
                with self.subTest(source=source):
                    path.write_text(source, encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, expected):
                        convert_ifml.convert(path)


if __name__ == "__main__":
    unittest.main()
