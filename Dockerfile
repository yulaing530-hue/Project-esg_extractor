FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=3000 \
    ESG_UPLOAD_DIR=/tmp/uploads \
    ESG_DB_URL=sqlite:////tmp/esg_data.db

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN mkdir -p /tmp/uploads

EXPOSE 3000 8000 8080
CMD ["sh", "-c", "if [ -n \"${K_SERVICE}\" ]; then exec python api_server.py; else API_PORT=8000 python api_server.py & exec python web_server.py; fi"]
