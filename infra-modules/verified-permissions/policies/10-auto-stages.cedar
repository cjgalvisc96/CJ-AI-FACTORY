// Stages that proceed without a human.
permit (principal, action == Factory::Action::"auto", resource)
when { context.stage != "release" && ${auto_stages}.contains(context.stage) };
