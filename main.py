"""Run the PRIME API and dashboard with Uvicorn."""

import os

import uvicorn

from prime.api import app


if __name__ == "__main__":
    uvicorn.run(
        app,
        host=os.getenv("PRIME_HOST", "127.0.0.1"),
        port=int(os.getenv("PRIME_PORT", "8000")),
        reload=os.getenv("PRIME_RELOAD", "false").lower() == "true",
    )
