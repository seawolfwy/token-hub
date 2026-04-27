from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    # Database
    DATABASE_URL: str = "sqlite:///./database/tokenhub.db"
    
    # JWT
    SECRET_KEY: str = "your-secret-key-change-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 24 hours
    
    # PayPal
    PAYPAL_CLIENT_ID: Optional[str] = None
    PAYPAL_CLIENT_SECRET: Optional[str] = None
    PAYPAL_MODE: str = "sandbox"  # sandbox or live
    PAYPAL_BASE_URL: str = "https://api-m.sandbox.paypal.com"
    
    # Qwen API
    QWEN_API_KEY: Optional[str] = None
    QWEN_API_BASE: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    
    # Admin
    ADMIN_EMAIL: str = "admin@tokenhub.dev"
    
    # Free Credits
    NEW_USER_FREE_TOKENS: int = 100000
    
    # Token to USD rate (1 USD = X tokens)
    TOKEN_USD_RATE: int = 1000000
    
    # Withdrawal fee
    WITHDRAWAL_FEE_PERCENT: float = 5.0
    
    # Pricing (default values, can be changed by admin)
    DEFAULT_PRICING: dict = {
        "qwen-plus": {"name": "Qwen Plus", "input": 0.8, "output": 2.4},
        "qwen-turbo": {"name": "Qwen Turbo", "input": 0.4, "output": 1.2},
        "qwen-max": {"name": "Qwen Max", "input": 1.2, "output": 3.6},
        "ERNIE-4": {"name": "ERNIE 4", "input": 1.2, "output": 3.6},
        "gpt-3.5-turbo": {"name": "GPT-3.5 Turbo", "input": 0.5, "output": 1.5},
        "gpt-4": {"name": "GPT-4", "input": 3.0, "output": 6.0},
        "claude-3": {"name": "Claude-3", "input": 2.5, "output": 7.5},
        "deepseek-v3": {"name": "DeepSeek V3", "input": 0.1, "output": 0.3},
    }
    
    class Config:
        env_file = ".env"
        extra = "allow"


settings = Settings()
