FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Copy only runtime code. Repository data, credentials, and local run artifacts
# are deliberately excluded from the image and provided through Compose mounts.
COPY src ./src
COPY scripts ./scripts

EXPOSE 8000
CMD ["python", "-m", "uvicorn", "src.inspection.app:app", "--host", "0.0.0.0", "--port", "8000"]
