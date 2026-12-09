---
name: add-bounded-context
description: >-
  Add a bounded context to the platform as a DDD vertical slice (domain, application,
  infrastructure), wire it in the composition root and register it in the import-linter contracts.
---

# Skill: Add a bounded context

Justified only by a separate domain with its own language. Otherwise add a use case to an
existing context.

1. Create `platform/src/factory/contexts/<name>/{domain,application,infrastructure}/` with
   `__init__.py` files. Model in `domain/model.py`, ports in `domain/ports.py`, use cases in
   `application/service.py`, adapters in `infrastructure/adapters.py`.
2. What the context needs from another context is a port in *its own* domain. Implement the
   port in `core/bridges.py`; never import the other context.
3. Register the context in **all four** places in `platform/pyproject.toml`
   `[tool.importlinter]`: the layers contract `containers`, the independence contract
   `modules`, the framework-free `source_modules` (domain and application), and the
   presentation contract's `forbidden_modules` (its infrastructure).
4. Wire it in `core/container.py` as `cached_property` providers.
5. Mirror the tree under `platform/tests/unit/contexts/<name>/` and add fakes for its ports to
   `platform/tests/support/`.
6. `task check`.
