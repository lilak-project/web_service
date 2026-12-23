# syntax=docker/dockerfile:1
#
# One image baking the WHOLE web_service stack. The BUILD CONTEXT is the
# `web_service/` dir itself (it already holds the repos as siblings):
#   lilak_ui/  lilak_elog/  service_manager/  asset_manager/
#
# Build it (from web_service/):
#   docker compose up -d --build                         # uses ./docker-compose.yml
#   docker build -f service_manager/deploy/Dockerfile -t lilak-web-portal .
#
# lilak_ui is needed only to BUILD the React frontends (it's compiled into the
# dists); it is not in the runtime image.

# ── 1) Frontend builder — build every dist against the shared kit ─────────────
FROM node:20-slim AS frontend
WORKDIR /src
ENV LILAK_UI_PATH=/src/lilak_ui
# Installs first, from package.json + package-lock.json alone: those layers stay
# cached until a dependency changes, so a source change no longer reinstalls (and
# re-stores) every node_modules. The npm download cache is a BuildKit cache mount,
# kept out of the layers. `COPY . .` below merges the sources in; .dockerignore
# drops node_modules from the context, so the installed ones stay.
# The kit is consumed as SOURCE (vite alias → lilak_ui/src). Its OWN bare imports
# (@phosphor-icons/react, react, …) resolve from lilak_ui/node_modules, so install
# them here. Vite dedups react, so no double-react.
COPY lilak_ui/package.json lilak_ui/package-lock.json lilak_ui/
RUN --mount=type=cache,target=/root/.npm cd lilak_ui && npm install --no-audit --no-fund
# NEON (neon_ui), the DAQ screens' kit, is consumed the same way (@neon alias);
# its own install gives its sources their react/uplot types.
COPY neon_ui/package.json neon_ui/package-lock.json neon_ui/
RUN --mount=type=cache,target=/root/.npm cd neon_ui && npm install --no-audit --no-fund
COPY lilak_elog/frontend/package.json lilak_elog/frontend/package-lock.json lilak_elog/frontend/
RUN --mount=type=cache,target=/root/.npm cd lilak_elog/frontend && npm install --no-audit --no-fund
COPY service_manager/frontend/package.json service_manager/frontend/package-lock.json service_manager/frontend/
RUN --mount=type=cache,target=/root/.npm cd service_manager/frontend && npm install --no-audit --no-fund
COPY asset_manager/package.json asset_manager/package-lock.json asset_manager/
RUN --mount=type=cache,target=/root/.npm cd asset_manager && npm install --no-audit --no-fund
# Whole stack SOURCE — .dockerignore keeps it lean (no node_modules/.git/dist/data).
COPY . .
RUN cd lilak_elog/frontend       && npm run build
RUN cd service_manager/frontend  && npm run build
RUN cd asset_manager             && npm run build

# Scaffolded services (admin "create empty service"): build EVERY deploy/seed/<name>
# that ships uniform code (web_service/<name>/frontend on the kit, <name>/backend on
# the shared venv), then assemble each one's backend + built dist into /out for a
# single runtime COPY. New services thus deploy automatically once committed.
RUN --mount=type=cache,target=/root/.npm set -e; mkdir -p /out; \
    for seed in service_manager/deploy/seed/*/; do \
      name=$(basename "$seed"); \
      case "$name" in elog|asset_manager) continue ;; esac; \
      [ -d "$name/backend" ] || continue; \
      echo "→ scaffolded service: $name"; \
      if [ -f "$name/frontend/package.json" ]; then \
        (cd "$name/frontend" && LILAK_UI_PATH=/src/lilak_ui npm install --no-audit --no-fund && npm run build); \
      elif [ -f "$name/package.json" ]; then \
        (cd "$name" && LILAK_UI_PATH=/src/lilak_ui npm install --no-audit --no-fund && npm run build); \
      fi; \
      cp -a "$name" "/out/$name"; \
      find "/out/$name" -name node_modules -type d -prune -exec rm -rf {} + 2>/dev/null || true; \
    done

# The rack services (lilak_rack: one checkout, installed together): each built
# against the kit, the checkout kept whole at /app/lilak_rack — its services sit
# beside racklist/, the frame they are built on (their seeds say /app/lilak_rack/<name>).
RUN --mount=type=cache,target=/root/.npm set -e; \
    for d in lilak_rack/*/; do \
      [ -f "$d/package.json" ] && [ -d "$d/src-lilak" ] || continue; \
      echo "→ rack service: $d"; \
      (cd "$d" && npm install --no-audit --no-fund && npm run build); \
    done; \
    cp -a lilak_rack /out/lilak_rack; \
    find /out/lilak_rack -name node_modules -type d -prune -exec rm -rf {} +

# The log services (lilak_log): drawn with lilak_rack's racklist (../../lilak_rack),
# built and installed on their own, kept whole at /app/lilak_log.
RUN --mount=type=cache,target=/root/.npm set -e; \
    for d in lilak_log/*/; do \
      [ -f "$d/package.json" ] && [ -d "$d/src-lilak" ] || continue; \
      echo "→ log service: $d"; \
      (cd "$d" && npm install --no-audit --no-fund && npm run build); \
    done; \
    cp -a lilak_log /out/lilak_log; \
    find /out/lilak_log -name node_modules -type d -prune -exec rm -rf {} +

# The pipeline services (lilak_pipeline: jobboard): drawn with lilak_rack's racklist
# (../../lilak_rack) like the log services, their backend on the shared python
# (fastapi, rackstore, lilak_portal_auth — no requirements of their own), kept
# whole at /app/lilak_pipeline so the store finds them baked and only registers.
RUN --mount=type=cache,target=/root/.npm set -e; \
    for d in lilak_pipeline/*/; do \
      [ -f "$d/package.json" ] && [ -d "$d/src-lilak" ] || continue; \
      echo "→ pipeline service: $d"; \
      (cd "$d" && npm install --no-audit --no-fund && npm run build); \
    done; \
    cp -a lilak_pipeline /out/lilak_pipeline; \
    find /out/lilak_pipeline -name node_modules -type d -prune -exec rm -rf {} +

# Live scaffolding also runs in the RUNTIME container, so prebuild a shared
# node_modules every generated service can reuse (identical deps → offline, fast).
RUN --mount=type=cache,target=/root/.npm node scripts/new-service.mjs --name svctmpl --out /tmp/tmpl --data-service --lilak-ui /src/lilak_ui \
 && cd /tmp/tmpl/svctmpl/frontend && LILAK_UI_PATH=/src/lilak_ui npm install --no-audit --no-fund

# ── 2) Runtime — python + both backends + every built dist ────────────────────
FROM python:3.12-slim AS runtime
# lsof: elog stop() finds the port owner. librsvg2-bin: the icon editor's PDF/EPS
# export (rsvg-convert). (.icns rebuild needs macOS iconutil → degrades gracefully.)
# git: the store installs baked-in services without it, but a catalog entry the image
# does NOT carry still has to be cloned, and ensure_kit() falls back to cloning the kit.
RUN apt-get update && apt-get install -y --no-install-recommends git lsof librsvg2-bin \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
# One Python env with BOTH dep sets — the portal SPAWNS the elog backend with it.
COPY service_manager/requirements.txt /tmp/portal-req.txt
COPY lilak_elog/requirements.txt      /tmp/elog-req.txt
# What the rack services need beyond that (activities' public holidays: `holidays`).
COPY lilak_rack/requirements.txt      /tmp/rack-req.txt
RUN pip install --no-cache-dir -r /tmp/portal-req.txt -r /tmp/elog-req.txt -r /tmp/rack-req.txt
# Shared portal-SSO package every managed service imports as `lilak_portal_auth`
# (HS256 verify + identity + introspect) — installed into the one env that spawns
# them, so `import lilak_portal_auth` resolves for every service.
COPY lilak_portal_auth /app/lilak_portal_auth
RUN pip install --no-cache-dir /app/lilak_portal_auth
# What the NEON control services share (run signal, attach, portal:// peers) — `import lilak_daq`.
COPY lilak_daq /app/lilak_daq
RUN pip install --no-cache-dir /app/lilak_daq

# Backends + static services (code). Frontends/dists come pre-built from stage 1.
COPY service_manager          /app/service_manager
COPY lilak_elog               /app/lilak_elog
COPY asset_manager            /app/asset_manager
COPY --from=frontend /src/nptool_cens/Projects /app/nptool_cens/Projects
COPY --from=frontend /src/service_manager/frontend/dist /app/service_manager/frontend/dist
COPY --from=frontend /src/lilak_elog/frontend/dist      /app/lilak_elog/frontend/dist
COPY --from=frontend /src/asset_manager/dist            /app/asset_manager/dist
# Scaffolded services (uniform layout): backend + built dist, assembled in stage 1.
# cwd in each seed manifest points at /app/<name>/backend.
COPY --from=frontend /out /app
# The rack services' shared backend (`rackstore`, in lilak_rack).
RUN pip install --no-cache-dir /app/lilak_rack/rackstore
# The log services' parsers (`parlib`, in lilak_log).
RUN pip install --no-cache-dir /app/lilak_log/parlib
# The rack services' portal-serve.sh run their backend on the host install's
# shared venv (service_manager/.venv). The image's one env IS that venv, so
# point the path at it — otherwise they fall back to a bare static server.
RUN mkdir -p /app/service_manager/.venv/bin \
 && ln -sf /usr/local/bin/python3 /app/service_manager/.venv/bin/python

# Live service scaffolding (admin "create empty service"): Node runtime + the
# generator + the kit source + a shared prebuilt node_modules. New services are
# written to the data volume, built once here, then served like any other.
COPY --from=frontend /usr/local/bin/node               /usr/local/bin/node
COPY --from=frontend /usr/local/lib/node_modules/npm   /usr/local/lib/node_modules/npm
RUN ln -sf /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm
COPY scripts                                            /app/scripts
COPY --from=frontend /src/lilak_ui                      /app/lilak_ui
# Must live at a path literally ending in `node_modules`: a generated service
# symlinks its frontend/node_modules here, and Node resolves vite's deps (esbuild…)
# by walking up from the realpath looking for a `node_modules` ancestor.
COPY --from=frontend /tmp/tmpl/svctmpl/frontend/node_modules /app/svc-modules/node_modules

# Manifest templates for the Service Manager installer (NOT auto-registered)
# + entrypoint.
COPY service_manager/deploy/seed          /app/data-seed
COPY service_manager/deploy/entrypoint.sh /app/entrypoint.sh
RUN chmod +x /app/entrypoint.sh

ENV PORTAL_DATA_ROOT=/app/data \
    PORTAL_SEED_ROOT=/app/data-seed \
    PORTAL_PORT=8025 \
    # absolute: portal-serve.sh scripts test it with [ -x ], which a bare name fails
    PORTAL_PYTHON=/usr/local/bin/python3 \
    EMAIL_VERIFY_DEV_ECHO=1 \
    PORTAL_SCAFFOLD_SCRIPT=/app/scripts/new-service.mjs \
    LILAK_UI_PATH=/app/lilak_ui \
    PORTAL_SVC_NODE_MODULES=/app/svc-modules/node_modules
WORKDIR /app/service_manager
EXPOSE 8025
ENTRYPOINT ["/app/entrypoint.sh"]
