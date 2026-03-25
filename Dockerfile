FROM --platform=linux/amd64 ubuntu:22.04

ENV DEBIAN_FRONTEND=noninteractive

# Install system dependencies
RUN apt-get update && apt-get install -y \
    python3 python3-pip python3-dev \
    build-essential git curl \
    libssl3 libcurl4 zlib1g \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Upgrade pip
RUN pip3 install --upgrade pip

# Install OpenVDS with multiple fallback strategies (matching vds-metadata-crawler)
RUN pip3 install openvds==3.4.6 || \
    pip3 install openvds --only-binary=:all: || \
    pip3 install openvds --no-deps || \
    echo "OpenVDS installation failed, continuing without it"

# Install remaining requirements
COPY requirements.txt .
RUN pip3 install --no-cache-dir -r requirements.txt || \
    pip3 install --no-cache-dir anthropic>=0.18.0 mcp>=0.9.0 pydantic>=2.0.0 numpy>=1.24.0 aiohttp>=3.9.0

# Install pyproj for coordinate transformations (WGS84 ↔ UTM)
RUN pip3 install --no-cache-dir pyproj httpx || echo "pyproj/httpx installation optional"

# Test OpenVDS installation and create fallback mock module if needed
RUN python3 -c "import openvds; print('OpenVDS installed successfully')" || \
    (python3 -c "import os; os.makedirs('/usr/local/lib/python3.10/dist-packages', exist_ok=True); open('/usr/local/lib/python3.10/dist-packages/openvds.py', 'w').write('def open(path): return None\\ndef getVersion(): return \"Mock\"\\n__MOCK_MODULE__ = True\\n'); print('Mock OpenVDS created')")

COPY src/ ./src/
COPY test_server.py .
COPY test_validation_fix.py .
COPY test_validation_comprehensive.py .

# Add entrypoint script for optional mount handling
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

# Create mount point directories (will be empty if not mounted)
RUN mkdir -p /mnt/fatso /mnt/hue /vds-data

ENV PYTHONUNBUFFERED=1
ENV VDS_DATA_PATH=/data

ENTRYPOINT ["/entrypoint.sh"]
CMD ["python3", "src/openvds_mcp_server.py"]
