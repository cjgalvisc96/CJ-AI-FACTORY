// Who may answer a gate.
permit (principal in Factory::Group::"approvers", action == Factory::Action::"approve", resource)
unless { context.stage == "release" && context.environment == "prod" };
