"""
Vercel Python API Handler
This file adapts FastAPI routes for Vercel deployment
"""
import sys
import os

# Add backend to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'backend'))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
import os

app = FastAPI()

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount static files
frontend_path = os.path.join(os.path.dirname(__file__), '..', 'public')
if os.path.exists(frontend_path):
    app.mount("/static", StaticFiles(directory=frontend_path), name="static")

# Import and include routers
from backend.routes.users import router as users_router
from backend.routes.tokens import router as tokens_router
from backend.routes.paypal import router as paypal_router
from backend.routes.qwen_proxy import router as qwen_router
from backend.routes.admin import router as admin_router

app.include_router(users_router)
app.include_router(tokens_router)
app.include_router(paypal_router)
app.include_router(qwen_router)
app.include_router(admin_router)

@app.get("/")
async def root():
    """Serve index.html"""
    index_path = os.path.join(os.path.dirname(__file__), '..', 'public', 'index.html')
    if os.path.exists(index_path):
        return FileResponse(index_path)
    return {"message": "TokenHub API"}

@app.get("/health")
async def health():
    """Health check"""
    return {"status": "ok"}
