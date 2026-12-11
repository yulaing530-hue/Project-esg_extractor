FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=3000 \
    API_PORT=8000 \
    ESG_UPLOAD_DIR=/data/uploads \
    ESG_DB_URL=sqlite:////data/esg_data.db

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN mkdir -p /data/uploads

EXPOSE 3000 8000
CMD ["sh", "-c", "python api_server.py & exec streamlit run app.py --server.port=${PORT} --server.address=0.0.0.0 --server.headless=true"]
