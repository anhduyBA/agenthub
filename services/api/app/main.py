from fastapi import FastAPI

from .modules.catalog.routes import router as catalog_router
from .modules.identity.routes import router as identity_router
from .modules.ledger.routes import router as ledger_router
from .modules.registry.routes import router as registry_router
from .modules.rental.routes import router as rental_router
from .modules.review.routes import router as review_router

app = FastAPI(title="AgentHub API")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


app.include_router(identity_router)
app.include_router(rental_router)
app.include_router(registry_router)

app.include_router(review_router)
app.include_router(catalog_router)

app.include_router(ledger_router)
