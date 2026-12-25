FROM python:3.12-slim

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

RUN chown -R appuser:appgroup /app

USER appuser

# Expose webhook port
EXPOSE 8080

# Health check — uses /status, which answers whenever the app is alive. /health also returns 503
# when the internet is down, and restarting the app then would stop its reports.
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8080/status')" || exit 1

# Run the application
CMD ["python", "main.py"]
