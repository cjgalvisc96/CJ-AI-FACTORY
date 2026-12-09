# Command: quality-gate

Run the full pre-merge gate. It mirrors CI (`platform/.gitea/workflows/ci.yaml`) and must pass
before a change is proposed.

## Run

```bash
task check
```

## What it runs

| Step | Checks |
|------|--------|
| `task check:linter` | `ruff check` and `ruff format --check` over `src` and `tests` |
| `task check:types` | `pyright` (standard) |
| `task check:deadcode` | `vulture` |
| `task check:architecture` | import-linter contracts: layering, context independence, framework-free core, presentation purity, sandbox isolation |
| `task test:coverage` | unit + architecture tests, branch coverage **>= 97 %** |
| `task check:gui` | TypeScript strict type check and production build |
| `task check:infra` | `tofu fmt -check`, `terragrunt hcl fmt --check`, `helm lint` |

## If it fails

- **Lint, types, dead code**: fix the code. Do not loosen the configuration.
- **Architecture contract**: the import is a real boundary break. Move the code or add a port;
  changing a contract needs an ADR.
- **Coverage**: write the missing test. Do not lower the threshold or extend the omit list.
- **Infra format/lint**: run `task fmt`.

Do not propose a change on a red gate.
