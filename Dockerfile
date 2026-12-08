FROM python:3.12-slim

WORKDIR /app
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cu128 \
        torch==2.11.0 torchvision==0.26.0
COPY requirements-api.txt .
RUN pip install --no-cache-dir -r requirements-api.txt
COPY detector.py incident_gate.py storage.py api.py telegram_bot.py rtsp_ingest.py ./

EXPOSE 8000
CMD ["uvicorn", "api:build_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
