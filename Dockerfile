FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY promptsteer ./promptsteer
COPY profiles ./profiles
RUN pip install --no-cache-dir . && useradd -m steer
USER steer
EXPOSE 8788
ENV STEER_UPSTREAM=https://api.openai.com/v1
ENTRYPOINT ["uvicorn", "promptsteer.proxy:app", "--host", "0.0.0.0", "--port", "8788"]
