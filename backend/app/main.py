from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.database import Base, engine
import app.models  # noqa: F401
from app.routes import ai, auth, dashboard, invoice, ledger, parties, settings as settings_route, stock


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title=settings.PROJECT_NAME, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(dashboard.router)
app.include_router(parties.router)
app.include_router(stock.router)
app.include_router(invoice.router)
app.include_router(ledger.router)
app.include_router(ai.router)
app.include_router(settings_route.router)


@app.get("/health")
def health_check():
    return {"status": "ok", "project": settings.PROJECT_NAME}
