# The application image, used by the web app, worker, migrations and seeder.
FROM node:22-alpine AS assets
WORKDIR /assets
RUN npm install --no-save --no-audit --no-fund bootstrap@5.3.3 htmx.org@2.0.4 line-awesome@1.3.0 @fontsource/ibm-plex-sans@5.1.0 \
   @editorjs/editorjs@2.31.7 @editorjs/header@2.8.9 @editorjs/list@2.0.9 @editorjs/code@2.9.4 @editorjs/image@2.10.3 \
 && mkdir -p vendor/bootstrap/css vendor/bootstrap/js vendor/htmx vendor/line-awesome vendor/plex vendor/editorjs \
 && cp node_modules/@editorjs/editorjs/dist/editorjs.umd.js vendor/editorjs/editorjs.js \
 && cp node_modules/@editorjs/header/dist/header.umd.js vendor/editorjs/header.js \
 && cp node_modules/@editorjs/list/dist/editorjs-list.umd.js vendor/editorjs/list.js \
 && cp node_modules/@editorjs/code/dist/code.umd.js vendor/editorjs/code.js \
 && cp node_modules/@editorjs/image/dist/image.umd.js vendor/editorjs/image.js \
 && cp node_modules/@fontsource/ibm-plex-sans/files/ibm-plex-sans-latin-[456]00-normal.woff2 vendor/plex/ \
 && cp node_modules/bootstrap/dist/css/bootstrap.min.css* vendor/bootstrap/css/ \
 && cp node_modules/bootstrap/dist/js/bootstrap.bundle.min.js* vendor/bootstrap/js/ \
 && cp node_modules/htmx.org/dist/htmx.min.js vendor/htmx/ \
 && cp -r node_modules/line-awesome/dist/line-awesome/css node_modules/line-awesome/dist/line-awesome/fonts vendor/line-awesome/

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
# Pango, HarfBuzz and a fallback font are needed to write PDFs.
RUN useradd --uid 10001 --no-create-home app \
 && apt-get update \
 && apt-get install -y --no-install-recommends libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/* \
 && mkdir -p /data/resumes /data/interview /data/academy && chown app /data/resumes /data/interview /data/academy

COPY shared /srv/shared
COPY application /srv/application
# Editable installs keep templates, styles and migrations where the code expects them.
RUN pip install -e /srv/shared/ui_kit -e /srv/shared/service_kit -e /srv/shared/ai_kit -e /srv/application
COPY --from=assets /assets/vendor /srv/application/app/vendor

WORKDIR /srv/application
USER app
EXPOSE 8000
CMD ["uvicorn", "--factory", "app.main:build", "--host", "0.0.0.0", "--port", "8000", "--no-server-header"]
