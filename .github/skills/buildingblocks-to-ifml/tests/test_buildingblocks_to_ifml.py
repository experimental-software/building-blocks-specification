import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SKILL = Path(__file__).resolve().parents[1]
SCRIPT = SKILL / "scripts" / "buildingblocks-to-ifml.py"
REPO = SKILL.parents[2]
spec = importlib.util.spec_from_file_location("buildingblocks_to_ifml", SCRIPT)
converter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(converter)


class BuildingBlocksToIfmlTests(unittest.TestCase):
    def convert_yaml(self, source):
        return converter.convert(converter.YAMLParser(source).parse())

    def test_components_and_event_edges(self):
        output = self.convert_yaml("""
components:
  - name: AdventureWorks Order Estimate
    children:
      - type: Card
        name: Input
        id: InputCard
        children:
          - type: Input
            name: Quantity
          - type: Input
            name: Unit price
        events:
          - name: Updated
            target: ResultCard
      - type: Card
        name: Result
        id: ResultCard
        children:
          - name: Subtotal
          - name: Discount
          - name: Tax
          - name: Total
""")
        self.assertEqual(output, """@startuml IFML

skinparam componentStyle rectangle
skinparam linetype ortho

component "AdventureWorks Order Estimate" {
    component "«Card» Input" as InputCard {
        [«Input»\\nQuantity]
        [«Input»\\nUnit price]
    }
    component "«Card» Result" as ResultCard {
        [Subtotal]
        [Discount]
        [Tax]
        [Total]
    }
}

InputCard 0->> ResultCard

@enduml
""")

    def test_actions_leaf_ids_anonymous_sources_and_events(self):
        output = self.convert_yaml("""
components:
  - name: Form
    events:
      - name: ignored
        target: calculate
      - name: no target
    children:
      - name: Submit
        id: button
        type: Button
        children: []
        events: [{target: calculate}]
actions:
  - name: Calculate
    id: calculate
    events:
      - target: button
  - name: Other
    events:
      - target: calculate
  - name: Unused
    id: unused
    events:
      - target: button
""")
        self.assertIn('component "Form" as Form {', output)
        self.assertIn('[«Button»\\nSubmit] as button', output)
        self.assertIn('hexagon "Calculate" as calculate', output)
        self.assertNotIn("Other", output)
        self.assertNotIn("Unused", output)
        self.assertNotIn("unused", output)
        self.assertIn('Form 0->> calculate', output)
        self.assertIn('button 0->> calculate', output)
        self.assertIn('calculate 0->> button', output)
        self.assertNotIn("ignored", output)

    def test_id_collisions_and_unknown_targets_fail(self):
        for document, message in [
            ({"components": [{"name": "a", "id": "x"}], "actions": [{"name": "b", "id": "x"}]}, "duplicate ID"),
            ({"components": [{"name": "a", "id": "!"}, {"name": "b", "id": "bb_21"}]}, "alias collision"),
        ]:
            with self.subTest(document=document), self.assertRaisesRegex(converter.InputError, message):
                converter.convert(document)

    def test_action_reachability_chains_cycles_and_unreachable_sources(self):
        output = self.convert_yaml("""
components:
  - name: Manage
    children:
      - name: Export
        events: [{target: createExcelFileAction}]
      - name: Export again
        events: [{target: createExcelFileAction}]
      - name: Table row
        id: tableRow
actions:
  - name: Download Excel file
    id: downloadExcelFileAction
    events: [{target: finalAction}, {target: missing}]
  - name: Final
    id: finalAction
    events: [{target: createExcelFileAction}, {target: finalAction}, {target: tableRow}, {target: branchAction}]
  - name: Branch
    id: branchAction
  - name: Create Excel file
    id: createExcelFileAction
    events: [{target: downloadExcelFileAction}]
  - name: Unreachable
    id: unreachableAction
    events: [{target: unreachableNext}, {target: createExcelFileAction}]
  - name: Unreachable next
    id: unreachableNext
    events: [{target: unreachableAction}]
  - name: Self cycle
    id: selfCycle
    events: [{target: selfCycle}]
""")
        for line in (
            'hexagon "Create Excel file" as createExcelFileAction',
            'hexagon "Download Excel file" as downloadExcelFileAction',
            'hexagon "Final" as finalAction',
            'hexagon "Branch" as branchAction',
            'Export 0->> createExcelFileAction',
            'ExportAgain 0->> createExcelFileAction',
            'createExcelFileAction 0->> downloadExcelFileAction',
            'downloadExcelFileAction 0->> finalAction',
            'finalAction 0->> createExcelFileAction',
            'finalAction 0->> finalAction',
            'finalAction 0->> tableRow',
            'finalAction 0->> branchAction',
        ):
            self.assertIn(line, output)
        self.assertEqual(output.count('hexagon "Create Excel file"'), 1)
        for absent in ("unreachableAction", "unreachableNext", "selfCycle", "missing"):
            self.assertNotIn(absent, output)

    def test_non_identifier_ids_and_safe_labels(self):
        output = self.convert_yaml("""
components:
  - name: 'Close ] "quoted"'
    id: product-catalog
    events:
      - target: product-catalog
  - name: "Escaped\\nline"
""")
        self.assertIn('[Close &#93; &#34;quoted&#34;] as bb_70726f647563742d636174616c6f67', output)
        self.assertIn('bb_70726f647563742d636174616c6f67 0->> bb_70726f647563742d636174616c6f67', output)
        self.assertIn('[Escaped\\nline]', output)

    def test_yaml_flow_json_comments_and_quoted_values(self):
        yaml = """
components: # comment
  - {name: 'It''s a # label', type: "Input", id: safe}
  - name: "A: B"
    events: [{name: skip, target: safe}]
"""
        output = self.convert_yaml(yaml)
        self.assertIn("[«Input»\\nIt's a # label] as safe", output)
        self.assertIn("[A: B] as AB", output)
        self.assertIn("AB 0->> safe", output)
        self.assertEqual(self.convert_yaml(json.dumps({"components": [{"name": "Test"}]})),
                         self.convert_yaml("components: [{name: Test}]"))

    def test_real_repository_examples(self):
        for name in ("adventureworks-preferences.yml", "buttons-splitbutton-record-observation.yml", "gherkin.yml"):
            with self.subTest(name=name):
                output = self.convert_yaml((REPO / "examples" / name).read_text(encoding="utf-8"))
                self.assertIn("@enduml", output)
                self.assertNotIn("scenario", output)

    def test_cli_writes_output_and_does_not_overwrite_on_error(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "in.yml"
            out = Path(directory) / "out.puml"
            source.write_text("components: [{name: Example}]\n", encoding="utf-8")
            command = [sys.executable, str(SCRIPT), "--out", str(out), str(source)]
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("[Example]", out.read_text(encoding="utf-8"))
            source.write_text("components: [{name: Example, events: [{target: missing}]}]\n", encoding="utf-8")
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn("0->>", out.read_text(encoding="utf-8"))
            result = subprocess.run([sys.executable, str(SCRIPT), "--out", str(source), str(source)],
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("separate", result.stderr)

    def test_invalid_yaml_fails(self):
        for source in ("components: [", "components: &list []",
                       "components:\n  - name: A\n    name: B",
                       "components: []\n---\nactions: []",
                       "components: []\n...\nactions: []",
                       "components: [{<<: {name: hidden}}]",
                       "components: [{{}: value}]"):
            with self.subTest(source=source), self.assertRaises(converter.InputError):
                self.convert_yaml(source)

    def test_multiline_plain_scalar_and_document_markers(self):
        output = self.convert_yaml("""---
components:
  - name: A long
      component name
    description: An ignored
      longer description.
...
""")
        self.assertIn("[A long component name]", output)

    def test_comments_after_apostrophes_and_block_scalar_chomping(self):
        output = self.convert_yaml("""components:
  - name: Bob's # comment
    id: |-
      source

    events:
      - target: target
  - name: Target
    id: target # comment
""")
        self.assertIn("[Bob's] as source", output)
        self.assertIn("source 0->> target", output)
        self.assertNotIn("# comment", output)

    def test_folded_block_scalar_paragraphs_and_keep_chomping(self):
        data = converter.YAMLParser("""value: >-
  First line
  second line

  second paragraph
kept: |+
  line


end: value
""").parse()
        self.assertEqual(data["value"], "First line second line\nsecond paragraph")
        self.assertEqual(data["kept"], "line\n\n\n")

    def test_multiline_flow_and_repeated_anonymous_labels(self):
        output = self.convert_yaml("""components: [
  {name: First, children: [{name: Submit}]},
  {name: Second, children: [
    {name: Submit}
  ]}
]
""")
        self.assertEqual(output.count("[Submit]"), 2)

    def test_anonymous_event_sources_get_unique_upper_camel_aliases(self):
        source = """components:
  - name: Submit
    events: [{target: result}]
  - name: Submit!
    events: [{target: result}]
  - name: Ünicode!!!
    events: [{target: result}]
  - name: Existing
    events: [{target: result}]
  - name: Result
    id: result
  - name: Explicit
    id: Existing
"""
        output = self.convert_yaml(source)
        self.assertIn("[Submit] as Submit", output)
        self.assertIn("[Submit!] as Submit2", output)
        self.assertIn("[Ünicode!!!] as Nicode", output)
        self.assertIn('[Existing] as Existing2', output)
        self.assertIn("[Explicit] as Existing", output)
        self.assertEqual(output.count(" 0->> result"), 4)

    def test_unresolved_targets_are_skipped(self):
        output = self.convert_yaml("""components:
  - name: Source
    events: [{target: missing}]
""")
        self.assertIn("[Source]", output)
        self.assertNotIn(" as ", output)
        self.assertNotIn("0->>", output)

    def test_components_without_ids_only_alias_if_they_are_event_sources(self):
        output = self.convert_yaml("""components:
  - name: No events
  - name: Event source
    events: [{target: target}]
  - name: Target
    id: target
""")
        self.assertIn("[No events]", output)
        self.assertNotIn("[No events] as", output)
        self.assertIn("[Event source] as EventSource", output)
        self.assertIn("EventSource 0->> target", output)


if __name__ == "__main__":
    unittest.main()
