FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    HOME=/tmp

WORKDIR /worker

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/* /root/.cache

COPY render.py .

# Create unprivileged user and mount points
RUN groupadd -g 10001 pdfworker \
    && useradd -u 10001 -g pdfworker -s /usr/sbin/nologin -M pdfworker \
    && mkdir -p /input /output \
    && chown -R pdfworker:pdfworker /worker /output \
    && chmod -R a+rX /ms-playwright

USER 10001:10001

ENTRYPOINT ["python", "/worker/render.py"]
