# PSEUDOCODE: Root Image
# 1. Start with the requested Debian OS (Slim for container efficiency)
FROM alpine:3.19 AS root_base

# 2. System Hardening & Updates
# Update package lists and upgrade existing packages to fix CVEs
RUN apk update && apk upgrade && \
    # Install essential security certificates and tools
    apk add --no-cache \
    ca-certificates \
    curl

# 3. Identity Management (Zero Trust)
# Create a dedicated non-root user/group to run the application
RUN groupadd -r pipeline && useradd -r -g pipeline secureuser

# 4. Set global working directory
WORKDIR /app