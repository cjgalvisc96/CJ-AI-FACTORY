# Agent roles

Role definitions for multi-agent work **on this repository** (not to be confused with the
factory's own runtime agents in `platform/src/factory/contexts/agents`).

| Role | Owns |
|------|------|
| [Lead](lead/role.md) | plan, sequencing, definition of done |
| [Architect](architect/role.md) | boundaries, contracts, ADRs, trust zones |
| [Developer](developer/role.md) | platform code and GUI |
| [Tester](tester/role.md) | tests, fakes, evals, the coverage gate |
| [DevOps](devops/role.md) | Terragrunt, Helm, GitOps, CI, identities |
| [SRE](sre/role.md) | observability, reliability, cost, runbooks |

## How the roles work together

1. Lead breaks the request down and orders it along real dependencies
   (infrastructure outputs -> ports -> application -> adapters -> wiring -> chart -> GitOps).
2. Architect confirms the change respects `.claude/rules/architecture.md` or writes the ADR.
3. Developer and DevOps implement in their areas; Tester writes tests alongside, not after.
4. SRE checks the change is observable, bounded in cost, and has a failure story.
5. Everyone runs `task check`; Lead confirms done.

Every role reads `.claude/README.md` and the rules first. A role does not do another role's
work to save time; it hands over.
