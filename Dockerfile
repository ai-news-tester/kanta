FROM python:3.11-slim
WORKDIR /app

# rasterio's manylinux wheel bundles GDAL/PROJ/curl, but still links dynamically
# against expat (XML parsing) and expects the OpenMP runtime — python:3.11-slim
# ships neither, so `import rasterio` dies on libexpat.so.1 without this line.
# ~400 KB total; still no GDAL, GEOS or PROJ system packages.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libexpat1 libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "10000"]
