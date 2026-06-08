FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1
ENV TZ=America/New_York

# Create a non-root user to run the application
RUN groupadd --gid 1001 appgroup && \
    useradd --uid 1001 --gid appgroup --no-create-home appuser

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY ./app /app

# Ensure the data directory exists with correct ownership
# (actual volume mount will overlay this, but it sets the default inside the image)
RUN mkdir -p /data/state && chown -R appuser:appgroup /data /app

USER appuser

# Expose webhook port
EXPOSE 8080

# Health check — uses the /health endpoint to tell orchestrators if the app is alive
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8080/health')" || exit 1

# Run the application
CMD ["python", "main.py"]
