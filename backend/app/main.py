from fastapi import FastAPI

from app.config import get_settings
from app.middleware.security import attach_security
from app.routers import dashboard_api, health, internal, twilio

settings = get_settings()

app = FastAPI(
    title="Voice Agent SaaS",
    description="Twilio Media Streams bridged to NVIDIA PersonaPlex (moshi.server); RAG augments persona text prompts.",
    version="0.3.0",
)

attach_security(app, settings)

app.include_router(health.router)
app.include_router(dashboard_api.router)
app.include_router(twilio.router)
app.include_router(internal.router)


@app.get("/")
def root():
    return {
        "message": "Voice Agent SaaS Running",
        "docs": "/docs",
        "health": "/health",
        "readiness": "/health/ready",
    }
