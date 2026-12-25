FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Build từ gốc repo (infra/docker-compose.yml). Package review cần schema manifest
# trong packages/contracts khi cài, nên copy cả hai trước.
COPY services/api/requirements.txt .
COPY packages/contracts ./packages/contracts
COPY services/review ./services/review
RUN pip install --no-cache-dir -r requirements.txt ./services/review \
    && useradd --create-home --uid 10001 appuser

COPY --chown=appuser:appuser services/api/app ./app
COPY --chown=appuser:appuser services/api/alembic.ini ./
COPY --chown=appuser:appuser services/api/migrations ./migrations
USER appuser

EXPOSE 8000
# Relay giữ kết nối WSS trong bộ nhớ nên chạy đúng một worker.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--ws-max-size", "262144"]
