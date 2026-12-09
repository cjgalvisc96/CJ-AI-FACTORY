// Environments a verified digest is promoted to without a human.
permit (principal, action == Factory::Action::"auto", resource)
when { context.stage == "release" && ${auto_release_environments}.contains(context.environment) };
