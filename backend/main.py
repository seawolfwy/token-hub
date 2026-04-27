from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, RedirectResponse
from contextlib import asynccontextmanager
import os

from .database import engine, Base
from .models import User, UserRole
from .auth import get_password_hash
from .config import settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize database on startup"""
    # Create database tables
    Base.metadata.create_all(bind=engine)
    
    # Create default admin user if not exists
    from .database import SessionLocal
    db = SessionLocal()
    try:
        admin = db.query(User).filter(User.email == settings.ADMIN_EMAIL).first()
        if not admin:
            admin = User(
                email=settings.ADMIN_EMAIL,
                username="Admin",
                hashed_password=get_password_hash("admin123"),  # Change this!
                role=UserRole.ADMIN.value,
                free_balance=0,
                paid_balance=0,
                is_active=True
            )
            db.add(admin)
            db.commit()
            print(f"Admin user created: {settings.ADMIN_EMAIL}")
    finally:
        db.close()
    
    yield


app = FastAPI(
    title="TokenHub API",
    description="LLM Token Proxy Platform API",
    version="1.0.0",
    lifespan=lifespan
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # In production, specify allowed origins
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount static files for frontend
frontend_path = os.path.join(os.path.dirname(__file__), "..", "public")
if os.path.exists(frontend_path):
    app.mount("/static", StaticFiles(directory=frontend_path), name="static")


# Import and include routers
from .routes.users import router as users_router, users_router as profile_router
from .routes.tokens import router as tokens_router
from .routes.paypal import router as paypal_router
from .routes.qwen_proxy import router as qwen_router
from .routes.admin import router as admin_router

app.include_router(users_router)
app.include_router(profile_router)
app.include_router(tokens_router)
app.include_router(paypal_router)
app.include_router(qwen_router)
app.include_router(admin_router)


@app.get("/")
async def root():
    """Root endpoint - serve frontend"""
    frontend_index = os.path.join(os.path.dirname(__file__), "..", "public", "index.html")
    if os.path.exists(frontend_index):
        return FileResponse(frontend_index)
    return {
        "name": "TokenHub API",
        "version": "1.0.0",
        "docs": "/docs",
        "health": "/health"
    }


@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy"}


@app.get("/api")
async def api_info():
    """API information"""
    return {
        "name": "TokenHub API",
        "version": "1.0.0",
        "description": "LLM Token Proxy Platform API",
        "endpoints": {
            "auth": "/api/auth",
            "users": "/api/users",
            "tokens": "/api/tokens",
            "paypal": "/api/paypal",
            "proxy": "/api/proxy",
            "admin": "/api/admin"
        }
    }


@app.get("/api/pricing")
async def get_public_pricing():
    """Public endpoint: get active model pricing for homepage"""
    from .database import SessionLocal
    from .models import Pricing
    from .schemas import PricingResponse
    from .config import settings
    
    db = SessionLocal()
    try:
        prices = db.query(Pricing).filter(Pricing.is_active == True).all()
        if prices:
            return [PricingResponse.model_validate(p) for p in prices]
        
        # Fallback to default config
        defaults = {
            "qwen-plus": {"name": "Qwen Plus", "input": 0.8, "output": 2.4, "provider": "qwen", "endpoint": "https://dashscope.aliyuncs.com/compatible-mode/v1", "context": 32000, "desc": "通义千问Plus，擅长复杂推理和多轮对话"},
            "qwen-turbo": {"name": "Qwen Turbo", "input": 0.4, "output": 1.2, "provider": "qwen", "endpoint": "https://dashscope.aliyuncs.com/compatible-mode/v1", "context": 8000, "desc": "通义千问Turbo，速度快"},
            "qwen-max": {"name": "Qwen Max", "input": 1.2, "output": 3.6, "provider": "qwen", "endpoint": "https://dashscope.aliyuncs.com/compatible-mode/v1", "context": 32000, "desc": "通义千问Max，最强推理"},
            "ERNIE-4": {"name": "ERNIE 4", "input": 1.2, "output": 3.6, "provider": "ernie", "endpoint": "https://aip.baidubce.com/rpc/2.0/ai_custom/v1", "context": 32000, "desc": "文心一言4.0"},
            "gpt-3.5-turbo": {"name": "GPT-3.5 Turbo", "input": 0.5, "output": 1.5, "provider": "openai", "endpoint": "https://api.openai.com/v1", "context": 16000, "desc": "OpenAI经济实惠模型"},
            "gpt-4": {"name": "GPT-4", "input": 3.0, "output": 6.0, "provider": "openai", "endpoint": "https://api.openai.com/v1", "context": 8000, "desc": "OpenAI最强大模型"},
            "claude-3": {"name": "Claude-3", "input": 2.5, "output": 7.5, "provider": "anthropic", "endpoint": "https://api.anthropic.com/v1", "context": 200000, "desc": "Anthropic Claude-3"},
            "deepseek-v3": {"name": "DeepSeek V3", "input": 0.1, "output": 0.3, "provider": "deepseek", "endpoint": "https://api.deepseek.com/v1", "context": 64000, "desc": "DeepSeek V3，性价比最高"},
        }
        return [
            {"model_id": k, "name": v["name"], "input_price": v["input"], "output_price": v["output"],
             "is_active": True, "provider": v["provider"], "api_endpoint": v["endpoint"],
             "context_window": v["context"], "description": v["desc"], "id": 0}
            for k, v in defaults.items()
        ]
    finally:
        db.close()


@app.get("/{full_path:path}")
async def spa_catch_all(full_path: str):
    """Catch-all route for SPA frontend - serve index.html for all non-API routes"""
    # Don't intercept API routes
    if full_path.startswith("api/"):
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Not Found")
    frontend_index = os.path.join(os.path.dirname(__file__), "..", "public", "index.html")
    if os.path.exists(frontend_index):
        return FileResponse(frontend_index)
    return {"detail": "Not Found"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
