# syntax=docker/dockerfile:1
# Grafana with the loan analyzer's data source, dashboard and alert rules inside the image, so
# the instance mounts nothing from the deployer's machine and each changes only by a deploy.
# Grafana fills no environment value inside a rule's query, so the alert thresholds are build
# arguments from stack-params.sh, written into the rule files here, with the name of the
# deployment (local or production) each alert email carries.
FROM grafana/grafana:13.3.2
ARG METRICS_COST_ALERT_STEP_USD
ARG METRICS_LATENCY_ALERT_SECONDS
ARG METRICS_LATENCY_ALERT_MIN_RESPONSES
ARG METRICS_LATENCY_ALERT_WINDOW_MINUTES
ARG METRICS_STACK_LABEL
COPY provisioning /etc/grafana/provisioning
USER root
RUN sed -i \
    -e "s/\${METRICS_COST_ALERT_STEP_USD}/${METRICS_COST_ALERT_STEP_USD:?}/g" \
    -e "s/\${METRICS_LATENCY_ALERT_SECONDS}/${METRICS_LATENCY_ALERT_SECONDS:?}/g" \
    -e "s/\${METRICS_LATENCY_ALERT_MIN_RESPONSES}/${METRICS_LATENCY_ALERT_MIN_RESPONSES:?}/g" \
    -e "s/\${METRICS_LATENCY_ALERT_WINDOW_MINUTES}/${METRICS_LATENCY_ALERT_WINDOW_MINUTES:?}/g" \
    -e "s/\${METRICS_STACK_LABEL}/${METRICS_STACK_LABEL:?}/g" \
    /etc/grafana/provisioning/alerting/*-alerts.yaml
USER grafana
