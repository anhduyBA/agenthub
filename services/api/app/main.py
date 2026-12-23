from fastapi import FastAPI

from .modules.identity.routes import router as identity_router
from .modules.ledger.routes import router as ledger_router
from .modules.registry.routes import router as registry_router
from .modules.rental.routes import router as rental_router
from .modules.review.routes import catalog_stub, router
from .modules.review.store import MemoryStore

app = FastAPI(title="AgentHub API")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


app.include_router(identity_router)
app.include_router(rental_router)
app.include_router(registry_router)

app.state.review_store = MemoryStore()
app.include_router(router)
app.include_router(catalog_stub)

app.include_router(ledger_router)
