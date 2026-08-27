# syntax=docker/dockerfile:1
#
# Kansei Engine — the four-agent design pipeline, packaged.
#
# WHAT IS IN THE IMAGE:  Python, the pinned dependencies, WordNet, and the code
#                        of all four agents plus the orchestrator and the UI.
# WHAT IS NOT:           the 916 MB crawl cache, the 755 MB image assets, the
#                        API response caches, the committed data tables, and
#                        the keys. Those are bind-mounted at run time.
#
# The split is not tidiness. Those directories are (a) large, (b) rewritten by
# every run, and (c) in the case of .env, secret. Baking them in would give you
# a 1.7 GB image that is stale after the first branch and that carries your
# OpenAI key to anywhere it is pushed.

FROM python:3.13-slim AS base

# 3.13, not the 3.14 on the development machine, is deliberate: numpy 2.3.4 and
# scipy 1.16.3 both publish manylinux wheels for 3.13, so this image needs no
# compiler and builds in about a minute. Moving to 3.14 is fine once you have
# confirmed those wheels exist for it -- otherwise pip falls back to building
# scipy from source and you will need gcc, gfortran and OpenBLAS in here.

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    NLTK_DATA=/usr/share/nltk_data

# PYTHONUNBUFFERED is not cosmetic here. Without it a detached sweep writes
# nothing to its log for hours, which on 2026-08-26 made a dead run and a
# healthy one look identical from the outside.

WORKDIR /app

# ── dependencies ──────────────────────────────────────────────────────────
# Copied alone so the layer is cached: editing an agent script must not
# reinstall scipy.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# WordNet is baked in, not downloaded on first use. `groundability.py` (rule R7)
# calls nltk.download() when the corpus is missing, and it is imported at module
# scope by ui/server.py -- so without this the server would need outbound
# network just to start, and would fail confusingly behind a proxy.
RUN python -m nltk.downloader -d "$NLTK_DATA" wordnet omw-1.4 \
 && chmod -R a+rX "$NLTK_DATA"

# ── optional: the segmentation cutout ─────────────────────────────────────
# rembg pulls onnxruntime and roughly 400 MB. prune.py only reaches for it when
# PRUNE_ALPHA=1, and degrades to the colour+component cutout otherwise -- which
# is what every asset committed so far was produced with. Off by default.
ARG WITH_REMBG=0
RUN if [ "$WITH_REMBG" = "1" ]; then \
        pip install --no-cache-dir "rembg==2.0.59" "onnxruntime==1.20.1"; \
    fi

# ── the code ──────────────────────────────────────────────────────────────
# .dockerignore keeps the caches, assets and secrets out; see that file for the
# full list and the reasoning.
COPY . .

# The marker every script walks up to find the project root. If this is absent
# the whole path-resolution scheme fails at import time, so fail the BUILD
# instead of every container.
RUN test -f /app/.kansei_root || (echo "FATAL: .kansei_root missing from the build context" && exit 1)

# ── the mount points ──────────────────────────────────────────────────────
# Created and owned before the user drops privileges, so a fresh `docker
# compose up` with empty host directories does not die on permissions.
RUN mkdir -p \
      /app/TrendMarketIntelligenceAgent/crawler/cache \
      /app/TrendMarketIntelligenceAgent/skills/market-intel-target-search/cache_serper \
      /app/KanseiTranslatorAgent/skills/kansei-image-vetting/assets \
      /app/KanseiTranslatorAgent/skills/kansei-image-vetting/cache_vlm \
      /app/KanseiTranslatorAgent/skills/kansei-image-vetting/cache_sd \
      /app/KanseiTranslatorAgent/skills/kansei-image-vetting/cache_anchor \
      /app/VisualDesignAgent/skills/mesh-parameter-extraction/cache_2d \
      /app/VisualDesignAgent/skills/mesh-parameter-extraction/meshes \
      /app/VisualDesignAgent/skills/mesh-parameter-extraction/overlays \
      /app/3DMeshGenerationAgent/skills/mesh-design-spec/generated \
      /app/orchestrator/reports \
      /app/_backups

RUN useradd --create-home --uid 1000 kansei && chown -R kansei:kansei /app
USER kansei

# 0.0.0.0 is correct ONLY because the container's network namespace is private
# and compose publishes the port to the host's loopback. The server itself
# still defaults to 127.0.0.1 when this variable is unset.
ENV KANSEI_HOST=0.0.0.0 \
    KANSEI_PORT=5000

EXPOSE 5000

# The default is the thing that is safe to start by accident. The UI spends
# nothing until you click something; the orchestrator spends on every path, so
# it is a separate, explicitly invoked service.
CMD ["python", "ui/server.py"]
