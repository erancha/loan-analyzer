# syntax=docker/dockerfile:1
# Grafana with the loan simulator's data source and dashboard inside the image, so the instance
# mounts nothing from the deployer's machine and a dashboard changes only by a deploy.
FROM grafana/grafana:13.3.2
COPY provisioning /etc/grafana/provisioning
