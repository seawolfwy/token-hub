from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, Text, ForeignKey, Enum
from sqlalchemy.orm import relationship
from datetime import datetime
import enum
from .database import Base


class UserRole(str, enum.Enum):
    USER = "user"
    ADMIN = "admin"


class TransactionType(str, enum.Enum):
    RECHARGE = "recharge"
    USAGE = "usage"
    BONUS = "bonus"
    WITHDRAWAL = "withdrawal"
    REFERRAL = "referral"


class TransactionStatus(str, enum.Enum):
    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class WithdrawalStatus(str, enum.Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class RechargeStatus(str, enum.Enum):
    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    username = Column(String, nullable=False)
    hashed_password = Column(String, nullable=False)
    role = Column(String, default=UserRole.USER.value)
    is_active = Column(Boolean, default=True)
    
    # Balances
    free_balance = Column(Integer, default=0)
    paid_balance = Column(Integer, default=0)
    
    # User's own API key for Qwen
    qwen_api_key = Column(String, nullable=True)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    last_login = Column(DateTime, nullable=True)
    
    # Relationships
    api_keys = relationship("ApiKey", back_populates="user", cascade="all, delete-orphan")
    transactions = relationship("Transaction", back_populates="user", cascade="all, delete-orphan")
    recharges = relationship("Recharge", back_populates="user", cascade="all, delete-orphan")
    withdrawals = relationship("Withdrawal", back_populates="user", cascade="all, delete-orphan")
    user_api_keys = relationship("UserApiKey", back_populates="user", cascade="all, delete-orphan")


class ApiKey(Base):
    __tablename__ = "api_keys"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    name = Column(String, nullable=False)
    key = Column(String, unique=True, nullable=False)
    model = Column(String, default="all")  # Can specify model or "all"
    created_at = Column(DateTime, default=datetime.utcnow)
    is_active = Column(Boolean, default=True)
    
    # Relationships
    user = relationship("User", back_populates="api_keys")
    usage_logs = relationship("UsageLog", back_populates="api_key", cascade="all, delete-orphan")


class UserApiKey(Base):
    """Store user's own API keys for different providers"""
    __tablename__ = "user_api_keys"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    provider = Column(String, nullable=False)  # qwen, openai, anthropic, etc.
    name = Column(String, nullable=False)
    api_key = Column(String, nullable=False)  # Encrypted in production
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    user = relationship("User", back_populates="user_api_keys")


class Transaction(Base):
    __tablename__ = "transactions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    type = Column(String, nullable=False)  # recharge, usage, bonus, withdrawal
    amount = Column(Integer, nullable=False)  # Positive for credit, negative for debit
    balance_after = Column(Integer, nullable=False)
    description = Column(String, nullable=True)
    model = Column(String, nullable=True)  # For usage transactions
    input_tokens = Column(Integer, default=0)
    output_tokens = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    user = relationship("User", back_populates="transactions")


class Recharge(Base):
    __tablename__ = "recharges"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    amount = Column(Integer, nullable=False)  # Token amount
    usd_amount = Column(Float, nullable=False)  # USD amount
    status = Column(String, default=RechargeStatus.PENDING.value)
    paypal_order_id = Column(String, nullable=True)
    paypal_capture_id = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)
    
    user = relationship("User", back_populates="recharges")


class Withdrawal(Base):
    __tablename__ = "withdrawals"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    amount = Column(Integer, nullable=False)  # Token amount
    usd_amount = Column(Float, nullable=False)  # USD amount after fee
    fee = Column(Float, nullable=False)
    paypal_email = Column(String, nullable=False)
    status = Column(String, default=WithdrawalStatus.PENDING.value)
    admin_notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    processed_at = Column(DateTime, nullable=True)
    
    user = relationship("User", back_populates="withdrawals")


class UsageLog(Base):
    __tablename__ = "usage_logs"

    id = Column(Integer, primary_key=True, index=True)
    api_key_id = Column(Integer, ForeignKey("api_keys.id"), nullable=False)
    model = Column(String, nullable=False)
    input_tokens = Column(Integer, default=0)
    output_tokens = Column(Integer, default=0)
    cost = Column(Integer, default=0)  # Token cost
    request_data = Column(Text, nullable=True)  # JSON string of request
    response_data = Column(Text, nullable=True)  # JSON string of response (truncated)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    api_key = relationship("ApiKey", back_populates="usage_logs")


class Pricing(Base):
    __tablename__ = "pricing"

    id = Column(Integer, primary_key=True, index=True)
    model_id = Column(String, unique=True, nullable=False)
    name = Column(String, nullable=False)
    input_price = Column(Float, nullable=False)  # Per 1M tokens
    output_price = Column(Float, nullable=False)  # Per 1M tokens
    is_active = Column(Boolean, default=True)
    # API Configuration
    provider = Column(String, default="qwen")  # qwen, openai, anthropic, ernie, deepseek, custom
    api_endpoint = Column(String, nullable=True)  # e.g. https://dashscope.aliyuncs.com/compatible-mode/v1
    context_window = Column(Integer, default=32000)  # Max context tokens
    description = Column(String, nullable=True)  # Model description
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
