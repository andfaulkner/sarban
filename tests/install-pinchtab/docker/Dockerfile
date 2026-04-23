FROM node:20-slim

RUN apt-get update && \
    apt-get install -y bash curl ca-certificates && \
    rm -rf /var/lib/apt/lists/*

# Copy only what we need: setup.sh (source of install_pinchtab) and the test harness
COPY setup.sh /test/setup.sh
COPY run-install.sh /test/run-install.sh

RUN chmod +x /test/run-install.sh

WORKDIR /test
CMD ["bash", "run-install.sh"]
