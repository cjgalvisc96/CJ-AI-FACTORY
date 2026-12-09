// Stages that proceed and notify the owners.
permit (principal, action == Factory::Action::"notify", resource)
when { context.stage != "release" && ${notify_stages}.contains(context.stage) };
