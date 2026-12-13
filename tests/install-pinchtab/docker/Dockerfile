FROM node:20-slim

RUN apt-get update && \
    apt-get install -y bash curl ca-certificates && \
    rm -rf /var/lib/apt/lists/*

# Copy only what we need: _deps.sh (source of install_pinchtab) and the test harness
COPY _deps.sh /test/_deps.sh
COPY run-install.sh /test/run-install.sh

RUN chmod +x /test/run-install.sh

WORKDIR /test
CMD ["bash", "run-install.sh"]
