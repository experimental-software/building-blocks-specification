# Building Blocks Specification [![Stability: Experimental](https://masterminds.github.io/stability/experimental.svg)](https://masterminds.github.io/stability/experimental.html)

An independent specification for annotating IFML models with acceptance criteria and structural properties, using YAML files validated by a JSON Schema. It complements workflows around the IFML standard; it is not affiliated with or endorsed by OMG.

## Usage

The intended use is to create a YAML file that is structured according to the referred `buildingblocks` JSON schema:

```yml
# yaml-language-server: $schema=https://raw.githubusercontent.com/experimental-software/building-blocks-specification/refs/tags/0.2.2/buildingblocks_schema.json
buildingblocks: 0.2.2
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

- https://github.com/gcsebas99/web-ui-component-spec-mcp
- https://nathanacurtis.substack.com/p/spec-driven-ui-component-development

## References

- https://json-schema.org/
- https://en.wikipedia.org/wiki/Interaction_Flow_Modeling_Language
- https://en.wikipedia.org/wiki/OpenAPI_Specification
- https://m3.material.io/
- https://www.qt.io/software-insights/atomic-design-systems-why-the-labels-dont-matter
