FROM python:3.12-slim
WORKDIR /app
ENV PYTHONPATH=/app

# Install uv
RUN pip install --no-cache-dir uv

# Install dependencies first (cached layer; only rebuilt when pyproject.toml changes)
COPY pyproject.toml .
RUN uv pip install --system --no-cache -r pyproject.toml

# Copy application source (code changes no longer bust the dependency layer)
COPY . .

# PORT is set by Railway. 0.0.0.0 (IPv4): uvicorn on "::" would be IPv6-only, which Railway's health check can't
# reach; Railway private networking resolves to IPv4 too in environments created after Oct 2025.
ENV PORT=8000
CMD ["sh", "-c", "exec uvicorn app.fastapi_server:app --host 0.0.0.0 --port ${PORT}"]
