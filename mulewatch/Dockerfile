FROM python:3.12-slim
WORKDIR /app
COPY requirements-stream.txt .
RUN pip install --no-cache-dir -r requirements-stream.txt
COPY mulewatch/ mulewatch/
COPY artifacts/ artifacts/
COPY data/sample_events.jsonl.gz data/events.jsonl.gz
ENV PYTHONUNBUFFERED=1
ENTRYPOINT ["python", "-m", "mulewatch.stream"]
