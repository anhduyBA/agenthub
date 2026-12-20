from fastapi import FastAPI

from .modules.review.routes import catalog_stub, router
from .modules.review.store import MemoryStore

app = FastAPI(title="AgentHub API")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


app.state.review_store = MemoryStore()
app.include_router(router)
app.include_router(catalog_stub)
