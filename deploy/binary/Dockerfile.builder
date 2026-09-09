# Ubuntu 22.04 builder — yields a PyInstaller binary linked against glibc 2.35,
# which runs on Ubuntu 22.04 LTS / Debian 12 production servers.

FROM ubuntu:22.04

ENV DEBIAN_FRONTEND=noninteractive
ENV TZ=Etc/UTC

# Build tools + Python 3.12 from deadsnakes PPA (default Ubuntu 22.04 ships 3.10).
RUN apt-get update && apt-get install -y --no-install-recommends \
        software-properties-common \
        curl \
        ca-certificates \
        gnupg \
    && add-apt-repository -y ppa:deadsnakes/ppa \
    && apt-get update && apt-get install -y --no-install-recommends \
        python3.12 \
        python3.12-dev \
        python3.12-venv \
        build-essential \
        git \
        libglib2.0-0 \
        libgomp1 \
        libgl1 \
    && rm -rf /var/lib/apt/lists/*

# uv (fast Python package manager)
RUN curl -LsSf https://astral.sh/uv/install.sh | sh \
    && mv /root/.local/bin/uv /usr/local/bin/uv

# Build user (avoid running PyInstaller as root inside the project tree)
RUN useradd -m -u 1000 builder && mkdir -p /workspace && chown builder /workspace

USER builder
WORKDIR /workspace

# /workspace is mounted from the host at runtime.
# The `make binary` target sets up .venv with all deps + GPU runtime libs and
# runs PyInstaller; the resulting binary is written to dist/binary/.
CMD ["make", "binary"]
