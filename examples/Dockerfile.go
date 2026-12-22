# An agent image with Go on top of the kapsul base image.
#   docker build -t kapsul-agent-go -f examples/Dockerfile.go .
#   then in config.toml: [run] image = "kapsul-agent-go"
FROM kapsul-agent:latest
USER root
RUN apt-get update && apt-get install -y --no-install-recommends golang-go && rm -rf /var/lib/apt/lists/*
USER node
