FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY counter ./counter
COPY resources ./resources
RUN mkdir -p tmp/debug

EXPOSE 5000

CMD ["python", "-m", "counter.entrypoints.webapp"]
