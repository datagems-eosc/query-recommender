import os, logging
from qr_api.resources import correlation

#----------------------------------------------------------------
# configure logging to track requests and errors; [%(cid)s] is the request's correlation id
correlation.install_log_records()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [%(cid)s] %(name)s: %(message)s")
logging.getLogger("qr_api").setLevel(os.getenv("LOG_LEVEL", "INFO").upper())
#----------------------------------------------------------------


from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from qr_api.resources.endpoints import router
from qr_api.resources.security import router as security_router
from qr_api.resources.errors import register_error_handlers
import uvicorn





# Release tag and commit, baked into the image by the CI build ("dev" when run locally)
APP_VERSION = os.getenv("APP_VERSION", "dev")
APP_COMMIT = os.getenv("APP_COMMIT", "unknown")

app = FastAPI(
    title="Query Recommender API",
    description="API for the Query Recommender",
    version=APP_VERSION,
    openapi_url="/api/v1/openapi.json",
    docs_url="/api/v1/swagger",
    redoc_url="/api/v1/redoc",
    root_path=os.getenv("ROOT_PATH", ""),
)

# for the comon error format
register_error_handlers(app)
# correlation id of each request (x-tracking-correlation), in logs, errors and calls to the User Profiler
app.add_middleware(correlation.CorrelationMiddleware)

app.include_router(router, prefix="/api/v1")
app.include_router(security_router, prefix="/api/v1")


# Root
@app.get("/", include_in_schema=False)
async def home():
    """Root endpoint to redirect to the API home"""
    return RedirectResponse(url="/api/v1")


@app.get("/health", tags=["health"])
async def health():
    """Liveness check with the running version. No token needed."""
    return {"status": "ok", "version": APP_VERSION, "commit": APP_COMMIT}


# API
@app.get("/api/v1")
async def api_home():
    """API root endpoint showing available endpoints"""
    return {
        "message": "API V1 is running",
        "endpoints": {
            "recommend-next-queries": {
                "description": "Get the next queries given the previous one",
                "methods": ["POST"],
                "url": "/api/v1/recommend-next-queries",
                "example_url": "/api/v1/recommend-next-queries",
            },
            "authtest": {
                "description": "Test endpoint requiring a valid bearer token",
                "methods": ["POST"],
                "url": "/api/v1/authtest",
            },
        },
    }


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=5000)
