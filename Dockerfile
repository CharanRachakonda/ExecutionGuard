FROM node:22-bookworm-slim AS ui
WORKDIR /ui
COPY web/ .
RUN npm ci --no-fund --no-audit && npm run build

FROM python:3.12-slim-bookworm
WORKDIR /app
COPY requirements.txt .
RUN apt-get update && apt-get install -y --no-install-recommends libseccomp2 && rm -rf /var/lib/apt/lists/* && pip install --no-cache-dir -r requirements.txt && mkdir /data && chown 10001:10001 /data
COPY --chown=10001:10001 guard/ guard/
COPY --chown=10001:10001 examples/ examples/
COPY --chown=10001:10001 projects/ projects/
COPY --chown=10001:10001 research/ research/
COPY --from=ui --chown=10001:10001 /ui/dist web/dist
ENV EG_DB=/data/reviews.sqlite PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
EXPOSE 3000
CMD ["python","-m","uvicorn","guard.api:app","--host","0.0.0.0","--port","3000","--no-proxy-headers","--no-access-log"]
