FROM node:18-slim

# System deps
RUN apt-get update && \
    apt-get install -y git python3 perl bash curl file procps && \
    rm -rf /var/lib/apt/lists/*

# Install Claude Code CLI (optional — only needed for E2E tests)
RUN npm install -g @anthropic-ai/claude-code 2>/dev/null || true

# Create test user
RUN useradd -m -s /bin/bash testuser

# Copy the migration script into the image
COPY --chown=testuser:testuser migrate-repos.sh /home/testuser/_migrate-repos.sh

# Copy and run the test environment setup
COPY --chown=testuser:testuser setup-test-env.sh /home/testuser/setup-test-env.sh
USER testuser
WORKDIR /home/testuser
RUN chmod +x /home/testuser/setup-test-env.sh && /home/testuser/setup-test-env.sh

CMD ["bash"]
