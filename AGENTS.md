When adding Mermaid diagrams in Markdown (` ```mermaid ` blocks):
- Always use the ELK renderer and the neutral theme via an init directive on the first line:
  - `%%{init: {"theme":"neutral","flowchart":{"defaultRenderer":"elk"}}}%%`
- Do not apply any Mermaid styling (`style`, `classDef`, `linkStyle`, custom themes, etc.).
- All visible text (node labels, participant names, message captions, subgraph titles, alt/else labels, notes)
  must be **ASCII alphanumeric only** (`A-Z`, `a-z`, `0-9`). Use `CamelCase` instead of spaces/symbols.
