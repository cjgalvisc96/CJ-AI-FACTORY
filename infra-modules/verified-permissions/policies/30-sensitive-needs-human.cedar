// Infrastructure- or security-touching work, anything an agent flagged NEEDS_HUMAN, and
// anything that tripped an input guardrail always goes to a person, whatever the matrix says.
forbid (principal, action in [Factory::Action::"auto", Factory::Action::"notify"], resource)
when { context.infraTouching || context.securityTouching || context.needsHuman || context.guardrailTripped };
