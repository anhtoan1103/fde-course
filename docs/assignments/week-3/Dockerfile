FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements-docker.txt .
RUN pip install --no-cache-dir -r requirements-docker.txt
COPY server.py fixture_database.py index.html style.css app.js synthetic-cvs.zip ./
USER 10001:10001
CMD ["python", "server.py", "--host", "0.0.0.0"]
