FROM python:3.11-slim

ARG PIP_INDEX_URL=""

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=Asia/Shanghai

WORKDIR /app

COPY backend/requirements.txt /app/backend/requirements.txt
RUN if [ -n "$PIP_INDEX_URL" ]; then \
      pip install --no-cache-dir -i "$PIP_INDEX_URL" -r /app/backend/requirements.txt; \
    else \
      pip install --no-cache-dir -r /app/backend/requirements.txt; \
    fi

COPY backend /app/backend
COPY frontend /app/frontend

WORKDIR /app/backend

EXPOSE 8790

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8790", "--workers", "1", "--proxy-headers"]
