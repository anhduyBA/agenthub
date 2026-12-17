FROM python:3.12-slim
RUN useradd --create-home --uid 10001 agent
WORKDIR /app
COPY agent ./agent
USER agent
ENTRYPOINT ["python", "-m", "agent"]
