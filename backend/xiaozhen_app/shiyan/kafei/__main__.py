"""单独运行栖木咖啡实验：python -m backend.shiyan.kafei  →  http://127.0.0.1:8731/shiyan/kafei"""
import os

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from .luyou import ROOT, router

app = FastAPI(title="栖木咖啡 · 日销量预测")
app.mount("/static", StaticFiles(directory=ROOT / "frontend" / "static"), name="static")
app.include_router(router)


@app.get("/")
def root():
    return RedirectResponse("/shiyan/kafei")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=os.environ.get("XZ_HOST", "127.0.0.1"), port=int(os.environ.get("KAFEI_PORT", "8731")))
