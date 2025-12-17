# Use Python 3.11 slim image
FROM python:3.11-slim

# Set working directory inside container
WORKDIR /app

COPY data_quality_agent /app/data_quality_agent
COPY deploy.py /app/deploy.py
COPY requirements.txt /app/requirements.txt

# Upgrade pip and install dependencies
RUN pip install --upgrade pip
RUN pip install --no-cache-dir -r /app/requirements.txt

# Default command to run deploy.py
CMD ["python", "deploy.py", "--create"]