FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# System dependencies for yt-dlp audio extraction & Whisper
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# CPU-only PyTorch first
RUN pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu

# Install Python dependencies
COPY requirements.txt .
RUN pip install --upgrade pip \
    && pip install -r requirements.txt

# Bake the Whisper model into the image
RUN python -c "import whisper; whisper.load_model('small')"

# Copy application code
COPY . .

# Ensure downloads directory exists
RUN mkdir -p downloads

# Expose the application port
EXPOSE 8080

# Single worker so Whisper loads once and Telegram webhook registers cleanly
CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8080} --workers 1"]