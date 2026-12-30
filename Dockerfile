FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    MP_DATA_DIR=/data/mp_producao \
    MP_SECURE_COOKIE=1
WORKDIR /app
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY app.py db.py pdf_quote.py excel_attachment.py setup_admin.py backup.py railway_restore.py start_railway.py v7.py v7_ai.py v7_bids.py v7_olist.py v8_finance.py v9_ops.py ./
COPY static/ ./static/
CMD ["python", "start_railway.py"]
