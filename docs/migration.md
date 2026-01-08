# Migration Guide: Legacy Plan-Review Loop -> aeo-crucible

## Overview
The new aeo-crucible CLI uses SQLite as the system of record. Legacy YAML is import-only.

## Quick Migration

1) Initialize a new DB

```bash
aeo-crucible init
```

2) Import the legacy YAML

```bash
aeo-crucible import-yaml legacy/plan-review-loop.yaml
```

3) Run the plan loop using the imported recipe

```bash
aeo-crucible plan "Your task" --recipe plan-review-loop
```

## Using a Project-Local DB

```bash
aeo-crucible init --db ./aeo-crucible.db
aeo-crucible import-yaml --db ./aeo-crucible.db legacy/plan-review-loop.yaml
aeo-crucible plan --db ./aeo-crucible.db "Your task" --recipe plan-review-loop
```

## Notes
- SQLite is the system of record. YAML is an import/export artifact only.
- Secrets must be stored as env references (e.g., env:OPENAI_API_KEY).
- `legacy/plan-review-loop.py` remains available during the transition.
