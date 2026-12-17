from fastapi import FastAPI

app = FastAPI(title="AgentHub Model Gateway")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
