---
name: buildingblocks-to-ifml
description: Convert a Building Blocks YAML specification into a PlantUML IFML diagram.
---

# Convert Building Blocks to IFML

Use the specification supplied by the user; do not substitute a repository example. If none is supplied, ask for one. Run:

```sh
python3 .github/skills/buildingblocks-to-ifml/scripts/buildingblocks-to-ifml.py --out "<output.puml>" "<input.yml>"
```

Use separate temporary files for input and output and return the complete output in a fenced `plantuml` block. Report errors rather than presenting an incomplete diagram. Do not modify repository files when converting a user's specification.

The script uses only the Python standard library. It accepts JSON and the common block and flow forms of YAML, including quoted strings and block scalars. Unsupported YAML constructs are rejected with an error; do not silently simplify an input to make it parse. Properties, reactions, and test cases are not included in the diagram. Event targets that do not resolve to an ID are skipped. Actions are included only when reachable from a component by following event targets through zero or more actions. Components with explicit IDs use aliases; components without IDs receive a collision-safe UpperCamelCase ASCII alias only when they emit an event with a target.

Run the focused tests with:

```sh
python3 -m unittest discover -s .github/skills/buildingblocks-to-ifml/tests
```
