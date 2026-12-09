# CI toolbox for the Gitea Actions runner. Jobs run directly in this container ("host" mode),
# so the cluster needs no privileged Docker-in-Docker pod.
FROM gitea/act_runner:0.2.13 AS runner

FROM python:3.12-slim
ARG CRANE=0.22.1 TRIVY=0.77.0 COSIGN=2.6.1 SYFT=1.57.2
RUN apt-get update && apt-get install -y --no-install-recommends git curl ca-certificates jq bash tini nodejs \
    && rm -rf /var/lib/apt/lists/* \
    && curl -fsSL "https://github.com/google/go-containerregistry/releases/download/v${CRANE}/go-containerregistry_Linux_x86_64.tar.gz" | tar -xz -C /usr/local/bin crane \
    && curl -fsSL "https://github.com/aquasecurity/trivy/releases/download/v${TRIVY}/trivy_${TRIVY}_Linux-64bit.tar.gz" | tar -xz -C /usr/local/bin trivy \
    && curl -fsSL -o /usr/local/bin/cosign "https://github.com/sigstore/cosign/releases/download/v${COSIGN}/cosign-linux-amd64" && chmod +x /usr/local/bin/cosign \
    && curl -fsSL "https://github.com/anchore/syft/releases/download/v${SYFT}/syft_${SYFT}_linux_amd64.tar.gz" | tar -xz -C /usr/local/bin syft \
    && useradd --uid 10001 --create-home runner
COPY --from=runner /usr/local/bin/act_runner /usr/local/bin/act_runner
COPY entrypoint.sh /entrypoint.sh
USER 10001
WORKDIR /home/runner
ENTRYPOINT ["tini", "--", "/entrypoint.sh"]
