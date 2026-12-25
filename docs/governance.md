# Autonomy and policy

How much the factory may do on its own is data in Amazon Verified Permissions, not code.

## Modes

| Mode | At a gate |
|------|-----------|
| `AUTO` | passes |
| `NOTIFY` | passes, and `approval.notified` is published |
| `APPROVAL` | waits for a person who is allowed to decide it |
| `DISABLED` | the stage does not run; the use case fails |

The approval service asks three questions about the gate and takes the most permissive answer
the policies allow:

| `run` allowed | `auto` allowed | `notify` allowed | Mode |
|:---:|:---:|:---:|------|
| no | – | – | `DISABLED` |
| yes | yes | – | `AUTO` |
| yes | no | yes | `NOTIFY` |
| yes | no | no | `APPROVAL` |

Nothing permits by default, so the default is `APPROVAL`.

## The policies

Cedar templates in `infra-modules/verified-permissions/policies/`, rendered with the lists a
factory stack sets:

```cedar
// Everything may run unless the global kill switch is on.
permit (principal, action == Factory::Action::"run", resource)
unless { context.killSwitch };

// Stages that proceed without a human.
permit (principal, action == Factory::Action::"auto", resource)
when { context.stage != "release" && ["intake", "implement", "review"].contains(context.stage) };

// Infrastructure- or security-touching work, anything an agent flagged, and anything that
// tripped a guardrail always goes to a person, whatever the matrix says.
forbid (principal, action in [Factory::Action::"auto", Factory::Action::"notify"], resource)
when { context.infraTouching || context.securityTouching || context.needsHuman || context.guardrailTripped };

// Who may answer a gate.
permit (principal in Factory::Group::"approvers", action == Factory::Action::"approve", resource)
unless { context.stage == "release" && context.environment == "prod" };
permit (principal in Factory::Group::"prod-approvers", action == Factory::Action::"approve", resource);
```

The context of every request: `stage`, `environment`, `killSwitch`, `infraTouching`,
`securityTouching`, `needsHuman`, `guardrailTripped`.

## The matrix in factory-dev

Set in `infra-live/factory-dev/us-east-1/terragrunt.stack.hcl`:

| Stage | Environment | Mode |
|-------|-------------|------|
| intake, implement, review | – | `AUTO` |
| spec | – | `NOTIFY` |
| verify (business review) | – | `APPROVAL` |
| release | dev, test | `AUTO` |
| release | staging | `NOTIFY` |
| release | prod | `APPROVAL` |

`factory-prod` is stricter. Raising autonomy is a reviewed change to four lists.

![Autonomy and policy in the GUI](screenshots/gui-governance.png)

## Risk flags

Flags are set by deterministic checks and can only be raised during a use case, never cleared:

| Flag | Raised by |
|------|-----------|
| `infraTouching` | infrastructure terms in the request, infrastructure changes in the spec, `.tf`/`.hcl` paths in the diff |
| `securityTouching` | security terms in the request; build, deployment, auth or secret paths in the diff |
| `needsHuman` | an agent that is unsure, out of attempts, or out of token budget |
| `guardrailTripped` | the input guardrail |

A model can add a flag. It cannot remove one.

## Kill switch

An administrator can engage it from the GUI, the CLI or the API. It makes `run` fail for every
gate, so nothing proceeds until it is released. Work already inside an agent finishes its
current step and stops at the next gate.

## Editing policy

Administrators can edit a policy statement in the GUI; the change is validated by Verified
Permissions and takes effect at the next gate. For anything lasting, change the Terragrunt
inputs instead, so the change is reviewed and survives the next apply.
