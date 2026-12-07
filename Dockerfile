FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 SQL_DEMO_DIR=/tmp/sql-demo
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY demo demo
COPY sql_assistant sql_assistant
USER 65534:65534
EXPOSE 8000
CMD ["uvicorn","sql_assistant.api:app","--host","0.0.0.0","--port","8000"]
