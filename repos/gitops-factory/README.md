# gitops-factory

Desired state of every cluster, synced by the hub Argo CD. Nothing is applied by hand.

    clusters/<cluster>/   Argo CD Applications for that cluster (its root app points here)
    apps/                 plain manifests those Applications deploy
    values/               Helm values per cluster

Each cluster's root Application is created by Terragrunt when the cluster is registered
(`infra-modules/argocd-cluster`); everything below it is owned by this repository.
