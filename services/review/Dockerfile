FROM python:3.12-slim-bookworm
WORKDIR /service
COPY requirements.lock .
RUN pip install --no-cache-dir --require-hashes -r requirements.lock \
    && groupadd --gid 10001 app \
    && useradd --uid 10001 --gid app --create-home --shell /usr/sbin/nologin app
COPY review_module ./review_module
ARG IMAGE_VERSION
ARG VCS_REF=unknown
ARG BUILD_DATE=unknown
ARG SOURCE_BRANCH=unknown
ARG SOURCE_STATE=unknown
LABEL dis.role="review" \
    org.opencontainers.image.version="${IMAGE_VERSION}" \
    org.opencontainers.image.revision="${VCS_REF}" \
    org.opencontainers.image.created="${BUILD_DATE}"
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/home/app
USER app:app
EXPOSE 8082
CMD ["gunicorn", "--bind", "0.0.0.0:8082", "--workers", "2", "--threads", "2", "--timeout", "60", "--access-logfile", "-", "review_module.api:create_app()"]
