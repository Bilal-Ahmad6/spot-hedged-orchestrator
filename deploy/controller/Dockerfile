FROM python:3.12-slim

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir ".[k8s]"

COPY configs ./configs
COPY experiments/traces/demand_30d.csv ./experiments/traces/demand_30d.csv

ENV SPOTHEDGE_CONFIG=/etc/spothedge/base.yaml
ENV SPOTHEDGE_TRACE=/etc/spothedge/demand_30d.csv
ENV SPOTHEDGE_DECISIONS=/var/log/spothedge/decisions.jsonl

CMD ["kopf", "run", "-m", "spothedge.controller.operator"]
