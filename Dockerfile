# ==========================================
# PRODUCTION DOCKERFILE
# ==========================================

FROM python:3.13-slim

# ==========================================
# PYTHON CONFIGURATION
# ==========================================

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app/src

# Disable pip cache
ENV PIP_NO_CACHE_DIR=1

WORKDIR /app


# ==========================================
# INSTALL PRODUCTION DEPENDENCIES
# ==========================================

COPY requirements-prod.txt .

RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements-prod.txt


# ==========================================
# COPY APPLICATION FILES
# ==========================================

COPY ./src ./src
COPY ./alembic ./alembic
COPY ./alembic.ini ./alembic.ini


# ==========================================
# CREATE NON-ROOT USER
# ==========================================

RUN addgroup --system app \
    && adduser --system --ingroup app app \
    && chown -R app:app /app

USER app


# ==========================================
# EXPOSE APPLICATION PORT
# ==========================================

EXPOSE 8000


# ==========================================
# START FASTAPI APPLICATION
# ==========================================

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
