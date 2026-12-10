{{- define "factory.image" -}}
{{ required "image.digest is required: deployments are pinned by digest" .Values.image.digest | printf "%s@%s" .Values.image.repository }}
{{- end -}}

{{- define "factory.labels" -}}
app.kubernetes.io/part-of: factory
app.kubernetes.io/managed-by: {{ .Release.Service }}
factory.cj/environment: {{ .Values.environment }}
{{- end -}}

{{/* Environment shared by every platform process. */}}
{{- define "factory.env" -}}
- { name: FACTORY_ENVIRONMENT, value: {{ .Values.environment | quote }} }
- { name: FACTORY_TENANT, value: {{ .Values.tenant | quote }} }
- { name: FACTORY_DEFAULT_PROJECT, value: {{ .Values.defaultProject | quote }} }
- { name: FACTORY_POLL_SECONDS, value: {{ .Values.pollSeconds | quote }} }
- { name: FACTORY_GUI_URL, value: "{{ .Values.ingress.scheme }}://{{ .Values.ingress.host }}" }
- { name: FACTORY_CHANNELS_URL, value: "{{ .Values.ingress.scheme }}://{{ .Values.ingress.channelsHost }}" }
- { name: FACTORY_INTEGRATION_SECRETS_PREFIX, value: {{ .Values.integrations.secretsPrefix | quote }} }
- { name: FACTORY_INTEGRATIONS_ALLOW_PRIVATE_ADDRESSES, value: {{ .Values.integrations.allowPrivateAddresses | quote }} }
- { name: AWS_REGION, value: {{ .Values.aws.region | quote }} }
- { name: AWS_DEFAULT_REGION, value: {{ .Values.aws.region | quote }} }
{{- if .Values.aws.endpointUrl }}
- { name: AWS_ENDPOINT_URL, value: {{ .Values.aws.endpointUrl | quote }} }
- { name: FACTORY_EMULATOR_ACCOUNT_ID, value: {{ .Values.aws.emulatorAccountId | quote }} }
{{- end }}
{{- if .Values.otlpEndpoint }}
- { name: OTEL_EXPORTER_OTLP_ENDPOINT, value: {{ .Values.otlpEndpoint | quote }} }
{{- end }}
{{- end -}}

{{- define "factory.podSecurity" -}}
securityContext:
  runAsNonRoot: true
  runAsUser: 10001
  fsGroup: 10001
  seccompProfile: { type: RuntimeDefault }
{{- end -}}

{{- define "factory.containerSecurity" -}}
securityContext:
  allowPrivilegeEscalation: false
  readOnlyRootFilesystem: true
  capabilities: { drop: [ALL] }
{{- end -}}
