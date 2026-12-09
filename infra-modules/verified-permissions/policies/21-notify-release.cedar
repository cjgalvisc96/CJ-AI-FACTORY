permit (principal, action == Factory::Action::"notify", resource)
when { context.stage == "release" && ${notify_release_environments}.contains(context.environment) };
