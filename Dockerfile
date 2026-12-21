FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/data

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app

RUN useradd --uid 1000 --create-home wein && mkdir -p /data && chown wein /data
COPY entrypoint.sh /usr/local/bin/entrypoint.sh
VOLUME /data
EXPOSE 8080

# Kein Zugriffs-Log und kein Healthcheck: im Leerlauf schreibt der Container nichts.
ENTRYPOINT ["entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log", "--log-level", "warning", "--proxy-headers"]
