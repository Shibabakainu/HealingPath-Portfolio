# Verification image only: never deploy or publish this image.
FROM python:3.11.18-slim
WORKDIR /app
COPY deploy/requirements.lock /app/deploy/requirements.lock
RUN python -m pip install --no-cache-dir -r deploy/requirements.lock && python -m pip check
COPY healingpath /app/healingpath
COPY migrations /app/migrations
COPY alembic.ini /app/alembic.ini
COPY scripts/build_public.py scripts/serve_frontend.py scripts/deployment.py /app/scripts/
COPY *.html *.js *.css /app/
COPY data /app/data
COPY assets /app/assets
COPY verification/render_starter /app/verification/render_starter
RUN python -m scripts.build_public
CMD ["python", "-B", "verification/render_starter/run.py"]
