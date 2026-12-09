# Development and quality gate

## Set up

```bash
mise install
cd platform && uv sync
```

## The gate

```bash
task check
```

| Step | Task | Tool |
|------|------|------|
| Lint and format | `check:linter` | ruff (line length 100) |
| Types | `check:types` | pyright, standard mode |
| Dead code | `check:deadcode` | vulture |
| Architecture | `check:architecture` | import-linter, 5 contracts |
| Tests and coverage | `test:coverage` | pytest, branch coverage ≥ 97 % |
| GUI | `check:gui` | TypeScript strict, Vite build |
| Infrastructure | `check:infra` | `tofu fmt`, `terragrunt hcl fmt`, `helm lint` |

`task fmt` fixes what can be fixed automatically. `task test:integration` runs the adapter
tests against the running emulator.

## Rules of the road

The full text is in `.claude/rules/`. In short:

- Dependency direction and context independence are enforced, not suggested.
- Ports are faked by hand in `tests/support`. No mocking library for ports, no network and no
  live model in unit tests.
- Tests assert behaviour: what the workflow is told, what is written to Git, which event is
  published.
- A bug fix comes with the test that would have caught it.
- Do not move logic into an adapter to escape the coverage gate.
- A change that breaks a flow invariant needs an [ADR](../adr/index.md) first.

## Harness for AI agents

| Path | Contents |
|------|----------|
| `.claude/rules/` | architecture, coding style, testing, infrastructure |
| `.claude/skills/` | `add-agent`, `add-bounded-context`, `add-infra-unit`, `onboard-project` |
| `.claude/commands/quality-gate.md` | runs the gate and fixes what fails |
| `.agents/` | roles: lead, architect, developer, tester, devops, sre |

## Documentation

```bash
task docs:serve         # http://127.0.0.1:8000
task docs:build         # strict build into site/
task docs:screenshots   # re-capture every screenshot from the running factory
```

Screenshots are taken by Playwright (`tools/screenshots/capture.mjs`). The script signs in to
the GUI, Gitea, Argo CD and Grafana with credentials read from the emulator's Secrets Manager
and writes PNGs to `docs/screenshots/`. Pass a prefix to capture one group:
`scripts/screenshots.sh gui`.
