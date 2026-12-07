FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    MCP_ATLAS_HOST=0.0.0.0 MCP_ATLAS_TRANSPORT=streamable-http \
    MCP_ATLAS_DB=/app/data/mcp_atlas_public.sqlite
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN python -m pip install --no-cache-dir . \
    && useradd --create-home --uid 10001 atlas
COPY scripts/unpack_public_database.py /tmp/unpack_public_database.py
COPY data/atlas-public.* /tmp/data/
RUN python /tmp/unpack_public_database.py --parts-dir /tmp/data --out /app/data/mcp_atlas_public.sqlite \
    && rm -rf /tmp/data /tmp/unpack_public_database.py
USER atlas
EXPOSE 8000
CMD ["mcp-atlas"]
