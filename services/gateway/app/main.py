from fastapi import FastAPI

app = FastAPI(title="AgentHub Connector Credential Broker")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
