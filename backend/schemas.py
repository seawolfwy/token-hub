from pydantic import BaseModel, EmailStr, Field
from typing import Optional, List
from datetime import datetime
from enum import Enum


# Enums
class UserRole(str, Enum):
    USER = "user"
    ADMIN = "admin"


class TransactionType(str, Enum):
    RECHARGE = "recharge"
    USAGE = "usage"
    BONUS = "bonus"
    WITHDRAWAL = "withdrawal"
    REFERRAL = "referral"


class TransactionStatus(str, Enum):
    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class WithdrawalStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class RechargeStatus(str, Enum):
    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


# Auth Schemas
class UserCreate(BaseModel):
    email: EmailStr
    username: str = Field(..., min_length=2, max_length=50)
    password: str = Field(..., min_length=6)


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class TokenData(BaseModel):
    user_id: Optional[int] = None
    email: Optional[str] = None


# User Schemas
class UserBase(BaseModel):
    email: EmailStr
    username: str


class UserResponse(UserBase):
    id: int
    role: str
    is_active: bool
    free_balance: int
    paid_balance: int
    created_at: datetime
    last_login: Optional[datetime] = None

    class Config:
        from_attributes = True


class UserUpdate(BaseModel):
    username: Optional[str] = None
    qwen_api_key: Optional[str] = None


class UserBalance(BaseModel):
    free_balance: int
    paid_balance: int
    total: int


# API Key Schemas
class ApiKeyCreate(BaseModel):
    name: str
    model: str = "all"


class ApiKeyResponse(BaseModel):
    id: int
    name: str
    key: str
    model: str
    created_at: datetime
    is_active: bool

    class Config:
        from_attributes = True


class UserApiKeyCreate(BaseModel):
    provider: str
    name: str
    api_key: str


class UserApiKeyResponse(BaseModel):
    id: int
    provider: str
    name: str
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


# Transaction Schemas
class TransactionResponse(BaseModel):
    id: int
    type: str
    amount: int
    balance_after: int
    description: Optional[str] = None
    model: Optional[str] = None
    input_tokens: int = 0
    output_tokens: int = 0
    created_at: datetime

    class Config:
        from_attributes = True


# Recharge Schemas
class RechargeCreate(BaseModel):
    tokens: int = Field(..., gt=0)
    usd_amount: float


class RechargeResponse(BaseModel):
    id: int
    amount: int
    usd_amount: float
    status: str
    paypal_order_id: Optional[str] = None
    created_at: datetime
    completed_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class PayPalOrderResponse(BaseModel):
    order_id: str
    approval_url: str


# Withdrawal Schemas
class WithdrawalCreate(BaseModel):
    amount: int = Field(..., gt=9999)  # Min 10000 tokens
    paypal_email: EmailStr


class WithdrawalResponse(BaseModel):
    id: int
    amount: int
    usd_amount: float
    fee: float
    paypal_email: str
    status: str
    admin_notes: Optional[str] = None
    created_at: datetime
    processed_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# Pricing Schemas
class PricingUpdate(BaseModel):
    model_id: str
    name: str
    input_price: float
    output_price: float
    provider: Optional[str] = "qwen"
    api_endpoint: Optional[str] = None
    context_window: Optional[int] = 32000
    description: Optional[str] = None


class PricingResponse(BaseModel):
    id: int
    model_id: str
    name: str
    input_price: float
    output_price: float
    is_active: bool
    provider: Optional[str] = "qwen"
    api_endpoint: Optional[str] = None
    context_window: Optional[int] = 32000
    description: Optional[str] = None

    class Config:
        from_attributes = True


# Usage Schemas
class ChatRequest(BaseModel):
    model: str = "qwen-plus"
    messages: List[dict]
    temperature: Optional[float] = 0.7
    max_tokens: Optional[int] = 2000
    stream: Optional[bool] = False


class ChatResponse(BaseModel):
    id: str
    model: str
    choices: List[dict]
    usage: dict
    created: int


# Admin Schemas
class AdminUserResponse(UserResponse):
    qwen_api_key: Optional[str] = None


class AdminUserUpdate(BaseModel):
    free_balance: Optional[int] = None
    paid_balance: Optional[int] = None
    is_active: Optional[bool] = None
    role: Optional[str] = None


class AdminStats(BaseModel):
    total_users: int
    new_users_today: int
    total_tokens_used: int
    pending_recharges: int
    pending_withdrawals: int
    total_revenue_usd: float


class RechargeApprove(BaseModel):
    notes: Optional[str] = None


class WithdrawalApprove(BaseModel):
    notes: Optional[str] = None


# Error Response
class ErrorResponse(BaseModel):
    detail: str
