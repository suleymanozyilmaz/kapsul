# kapsul agent image: Claude Code + git + python3 + make on Debian slim.
# Built locally by `kapsul image build` (or on first run). The same image also runs the filtering proxy.
#
# Need more tools (Go, Rust, a database client)? Build your own image on top of this one and set
# `image = "my-image"` under [run] in config.toml:
#
#   FROM kapsul-agent:latest
#   USER root
#   RUN apt-get update && apt-get install -y --no-install-recommends golang && rm -rf /var/lib/apt/lists/*
#   USER node
FROM node:22-bookworm-slim

ARG CLAUDE_CODE_VERSION=latest

RUN apt-get update \
 && apt-get install -y --no-install-recommends git python3 make ca-certificates \
 && rm -rf /var/lib/apt/lists/*

RUN npm install -g "@anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}" && npm cache clean --force

COPY proxy.py /opt/kapsul/proxy.py

RUN mkdir -p /work /home/agent && chmod 1777 /home/agent

ENV HOME=/home/agent \
    DISABLE_AUTOUPDATER=1 \
    CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1

USER node
WORKDIR /work
