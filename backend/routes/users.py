from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from datetime import timedelta, datetime
from typing import List

from ..database import get_db
from ..models import User, Transaction, UserRole
from ..schemas import (
    UserCreate, UserLogin, UserResponse, Token, UserUpdate,
    UserBalance, TransactionResponse, ApiKeyResponse, ApiKeyCreate,
    UserApiKeyCreate, UserApiKeyResponse
)
from ..auth import (
    get_password_hash, verify_password, create_access_token,
    get_current_user, get_current_active_user
)
from ..config import settings

router = APIRouter(prefix="/api/auth", tags=["Authentication"])
users_router = APIRouter(prefix="/api/users", tags=["Users"])

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


@router.post("/register", response_model=Token)
async def register(user_data: UserCreate, db: Session = Depends(get_db)):
    """Register a new user"""
    # Check if email exists
    existing_user = db.query(User).filter(User.email == user_data.email).first()
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered"
        )
    
    # Create user
    hashed_password = get_password_hash(user_data.password)
    new_user = User(
        email=user_data.email,
        username=user_data.username,
        hashed_password=hashed_password,
        role=UserRole.USER.value,
        free_balance=settings.NEW_USER_FREE_TOKENS,
        paid_balance=0
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    
    # Create welcome transaction
    transaction = Transaction(
        user_id=new_user.id,
        type="bonus",
        amount=settings.NEW_USER_FREE_TOKENS,
        balance_after=settings.NEW_USER_FREE_TOKENS,
        description="Welcome bonus"
    )
    db.add(transaction)
    db.commit()
    
    # Generate token
    access_token = create_access_token(
        data={"sub": str(new_user.id), "email": new_user.email}
    )

    return {"access_token": access_token, "token_type": "bearer"}


@router.post("/login", response_model=Token)
async def login(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db)
):
    """Login with email and password"""
    user = db.query(User).filter(User.email == form_data.username).first()
    
    if not user or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is disabled"
        )
    
    # Update last login
    user.last_login = datetime.utcnow()
    db.commit()
    
    access_token = create_access_token(
        data={"sub": str(user.id), "email": user.email}
    )
    
    return {"access_token": access_token, "token_type": "bearer"}


@router.get("/me", response_model=UserResponse)
async def get_me(current_user: User = Depends(get_current_active_user)):
    """Get current user info"""
    return current_user


# User routes
@users_router.get("/profile", response_model=UserResponse)
async def get_profile(current_user: User = Depends(get_current_active_user)):
    """Get user profile"""
    return current_user


@users_router.put("/profile", response_model=UserResponse)
async def update_profile(
    user_data: UserUpdate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Update user profile"""
    if user_data.username is not None:
        current_user.username = user_data.username
    if user_data.qwen_api_key is not None:
        current_user.qwen_api_key = user_data.qwen_api_key
    
    db.commit()
    db.refresh(current_user)
    return current_user


@users_router.get("/balance", response_model=UserBalance)
async def get_balance(current_user: User = Depends(get_current_active_user)):
    """Get user balance"""
    return {
        "free_balance": current_user.free_balance,
        "paid_balance": current_user.paid_balance,
        "total": current_user.free_balance + current_user.paid_balance
    }


@users_router.get("/transactions", response_model=List[TransactionResponse])
async def get_transactions(
    skip: int = 0,
    limit: int = 50,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Get user transaction history"""
    transactions = db.query(Transaction).filter(
        Transaction.user_id == current_user.id
    ).order_by(Transaction.created_at.desc()).offset(skip).limit(limit).all()
    return transactions


# API Keys
@users_router.get("/keys", response_model=List[ApiKeyResponse])
async def get_api_keys(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Get user's API keys"""
    from ..models import ApiKey
    keys = db.query(ApiKey).filter(ApiKey.user_id == current_user.id).all()
    return keys


@users_router.post("/keys", response_model=ApiKeyResponse)
async def create_api_key(
    key_data: ApiKeyCreate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Create a new API key"""
    import secrets
    from ..models import ApiKey
    
    # Generate a secure random key
    key = "tk_" + secrets.token_hex(24)
    
    new_key = ApiKey(
        user_id=current_user.id,
        name=key_data.name,
        key=key,
        model=key_data.model
    )
    db.add(new_key)
    db.commit()
    db.refresh(new_key)
    
    return new_key


@users_router.delete("/keys/{key_id}")
async def delete_api_key(
    key_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Delete an API key"""
    from ..models import ApiKey
    
    api_key = db.query(ApiKey).filter(
        ApiKey.id == key_id,
        ApiKey.user_id == current_user.id
    ).first()
    
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="API key not found"
        )
    
    db.delete(api_key)
    db.commit()
    
    return {"message": "API key deleted"}


# User API Keys (for storing user's own keys for different providers)
@users_router.get("/provider-keys", response_model=List[UserApiKeyResponse])
async def get_provider_keys(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Get user's provider API keys"""
    from ..models import UserApiKey
    keys = db.query(UserApiKey).filter(UserApiKey.user_id == current_user.id).all()
    return keys


@users_router.post("/provider-keys", response_model=UserApiKeyResponse)
async def create_provider_key(
    key_data: UserApiKeyCreate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Store a new provider API key"""
    from ..models import UserApiKey
    
    new_key = UserApiKey(
        user_id=current_user.id,
        provider=key_data.provider,
        name=key_data.name,
        api_key=key_data.api_key
    )
    db.add(new_key)
    db.commit()
    db.refresh(new_key)
    
    return new_key


@users_router.delete("/provider-keys/{key_id}")
async def delete_provider_key(
    key_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Delete a provider API key"""
    from ..models import UserApiKey
    
    api_key = db.query(UserApiKey).filter(
        UserApiKey.id == key_id,
        UserApiKey.user_id == current_user.id
    ).first()
    
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="API key not found"
        )
    
    db.delete(api_key)
    db.commit()
    
    return {"message": "API key deleted"}
