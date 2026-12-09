FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.12 /uv /usr/local/bin/uv

WORKDIR /app
ENV PYTHONUNBUFFERED=1 UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev && useradd --system --create-home agent && mkdir /data && chown agent /data
COPY his_ai ./his_ai

USER agent
# The HIS AI chat service. It calls HisWebApi and the private model on loopback, so run it with host networking
# next to them (see compose.yaml). Conversations and the audit log live in /data.
ENV AI_WORKSPACE_DB_PATH=/data/his-workspace.sqlite3
EXPOSE 8765
CMD [".venv/bin/uvicorn", "his_ai.native_workspace:from_environment", "--factory", "--host", "127.0.0.1", "--port", "8765", "--workers", "1"]
