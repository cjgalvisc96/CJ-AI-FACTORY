# 0005. Autonomy is Cedar policy, not code

**Status:** accepted

## Context

How much the factory may do without a person will change per stage, per environment and over time. Encoding it in workflow branches would make every change a deployment and hide the current rules.

## Decision

Gates always run. The approval service asks Verified Permissions whether a gate may run, pass automatically or pass with a notification. The default is approval. Risk flags are part of the request context and a `forbid` policy keeps flagged work in front of a person. Who may decide a gate is policy too.

## Consequences

- The effective matrix can be shown by asking the same questions the gates ask.
- Raising autonomy is a reviewed change to four lists.
- A kill switch is one context attribute.
- A model can raise a flag and never clear one.
