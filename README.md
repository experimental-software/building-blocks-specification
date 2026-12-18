# Building Blocks Specification [![Stability: Experimental](https://masterminds.github.io/stability/experimental.svg)](https://masterminds.github.io/stability/experimental.html)

This project contains a JSON schema that defines the structure of YAML files. These files can be used to add details to elements of IFML diagrams so that the diagrams remain compact. These details may be visual properties or behavioral events.

The project complements workflows around the IFML standard and is not affiliated with or endorsed by OMG.

## Usage

Here is an example for YAML files that use the `buildingblocks` schema:

```yml
# yaml-language-server: $schema=https://raw.githubusercontent.com/experimental-software/building-blocks-specification/refs/tags/0.5.0/buildingblocks_schema.json
buildingblocks: 0.5.0
info:
  title: Product Catalog UI Specification
components:
  - type: Window
    name: Product Catalog
    id: product-catalog
    description: Browse and search the product catalog.
    children:
      - type: Text
        name: Headline
        description: Displays the page heading.
        properties:
          text: Product Catalog
      - type: Input
        name: Product
        properties:
          minLength: 1
          maxLength: 255
          placeholder: What is the searched product name?
          pattern: '[\s\S]*\S[\s\S]*'
      - type: Button
        name: Search
  - type: Alert Dialog
    name: Search Results
    children:
      - type: Text
        name: Found Article Names
      - type: Button
        name: Close
```

## Examples

- Button
  - [SplitButton](./examples/buttons-splitbutton-record-observation.yml)

## Alternatives

- [Using use cases as specification format](https://lnkd.in/p/d96kjzXc)
- https://github.com/gcsebas99/web-ui-component-spec-mcp
- https://nathanacurtis.substack.com/p/spec-driven-ui-component-development
- https://claritee.io
- [Claude Artifacts](https://www.youtube.com/watch?v=CmSVWd0TV-g)

## References

- https://json-schema.org/
- https://en.wikipedia.org/wiki/Interaction_Flow_Modeling_Language
- https://en.wikipedia.org/wiki/OpenAPI_Specification
- https://www.qt.io/software-insights/atomic-design-systems-why-the-labels-dont-matter
