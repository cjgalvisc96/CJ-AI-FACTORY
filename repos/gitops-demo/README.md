# gitops-demo

Deployment manifests of the pilot project `demo-app`.

    chart/                 one chart for every environment (Argo Rollouts canary + analysis)
    envs/<env>/values.yaml what runs in that environment

The factory's release agent promotes a build by writing its image digest into an
environment's values file: directly for environments the autonomy policy lets it release to,
through a pull request for the ones that need a human. Nobody runs `kubectl` or `helm`.
