# 0002. One EKS cluster per trust zone

**Status:** accepted

## Context

The hub, the factory and the applications it delivers have different blast radii. The plan asks for EKS with as little node management as possible.

## Decision

Separate accounts and clusters for hub, factory, non-production applications and production applications. On AWS the clusters use EKS Auto Mode. Inside the factory cluster, namespaces separate control plane, agents and sandboxes, each with its own ServiceAccounts, Pod Identity roles and network policies.

## Consequences

- A compromised sandbox is contained by namespace policy, and beyond that by the cluster and account boundary.
- More clusters cost more; non-production keeps one NAT gateway and scales workers to zero.
- Locally the emulator runs one Kubernetes per cluster without Auto Mode; nothing in the modules depends on that.
