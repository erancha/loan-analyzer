# syntax=docker/dockerfile:1
# Prometheus with its settings inside the image, so the instance mounts nothing from the
# deployer's machine. The ports it fetches from are build arguments from stack-params.sh, written
# into the settings here, so they are set in one place.
FROM prom/prometheus:v3.17.0
ARG AGENT_METRICS_PORT
ARG ENGINE_METRICS_PORT
COPY prometheus.yml.template /tmp/prometheus.yml.template
USER root
RUN sed -e "s/\${AGENT_METRICS_PORT}/${AGENT_METRICS_PORT:?}/" \
        -e "s/\${ENGINE_METRICS_PORT}/${ENGINE_METRICS_PORT:?}/" \
        /tmp/prometheus.yml.template > /etc/prometheus/prometheus.yml \
    && rm /tmp/prometheus.yml.template
USER nobody
