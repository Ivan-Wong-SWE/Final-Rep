"""Run a local-only probe route for a bounded rate-limit check with Burp."""

import uvicorn
from fastapi import FastAPI

from app.main import create_app

app: FastAPI = create_app()


@app.get("/__test/rate-limit")
async def rate_limit_probe() -> dict[str, bool]:
    return {"ok": True}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8001)
