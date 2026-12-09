// Everything may run unless the global kill switch is on. No permit here means DISABLED.
permit (principal, action == Factory::Action::"run", resource)
unless { context.killSwitch };
