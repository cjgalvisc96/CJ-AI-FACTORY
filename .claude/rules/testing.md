# Testing rules

| Tier | Where | Uses | Runs |
|------|-------|------|------|
| Unit | `platform/tests/unit` (mirrors `src`) | in-memory fakes from `tests/support` | always |
| Architecture | `platform/tests/architecture` | import-linter + AST checks | always |
| Integration | `platform/tests/integration` | the local AWS emulator | when `AWS_ENDPOINT_URL` is set, otherwise self-skips |
| Evals | `platform/evals` | golden tickets against the agents | `task eval` |
| End to end | `scripts/e2e.sh` | the running local factory | `task e2e` |

- Ports are faked by hand in `tests/support`; no mocking library for ports, no network, no live
  model in unit tests. A `ScriptedLlm` plays the model.
- Coverage gate: **>= 97 %**, branch coverage, measured over domain, application, presentation,
  core bridges, sandbox workspace and SDK. Adapters (`*/infrastructure/*`) are covered by the
  integration tier and are excluded from the number; do not move logic into an adapter to
  escape the gate.
- Tests assert behaviour (what the workflow is told, what is written to Git, which event is
  published), not that a line ran.
- Tests are order-independent (`pytest-randomly`) and parallel (`pytest-xdist`).
- A bug fix comes with the test that would have caught it.
- Agent behaviour changes come with an eval case when the change is about model output.
