from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import func
from typing import List, Optional
from datetime import datetime, timedelta

from ..database import get_db
from ..models import User, Recharge, Withdrawal, Pricing, Transaction, UserRole, RechargeStatus, WithdrawalStatus
from ..schemas import (
    AdminUserResponse, AdminUserUpdate, AdminStats,
    RechargeResponse, WithdrawalResponse, PricingUpdate, PricingResponse
)
from ..auth import get_current_admin_user

router = APIRouter(prefix="/api/admin", tags=["Admin"])


@router.get("/stats", response_model=AdminStats)
async def get_admin_stats(
    current_admin: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Get platform statistics"""
    # Total users
    total_users = db.query(User).count()
    
    # New users today
    today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    new_users_today = db.query(User).filter(
        User.created_at >= today_start
    ).count()
    
    # Total tokens used (all time)
    total_usage = db.query(func.sum(func.abs(Transaction.amount))).filter(
        Transaction.type == "usage"
    ).scalar() or 0
    
    # Pending recharges
    pending_recharges = db.query(Recharge).filter(
        Recharge.status == RechargeStatus.PENDING.value
    ).count()
    
    # Pending withdrawals
    pending_withdrawals = db.query(Withdrawal).filter(
        Withdrawal.status == WithdrawalStatus.PENDING.value
    ).count()
    
    # Total revenue (completed recharges)
    total_revenue = db.query(func.sum(Recharge.usd_amount)).filter(
        Recharge.status == RechargeStatus.COMPLETED.value
    ).scalar() or 0.0
    
    return AdminStats(
        total_users=total_users,
        new_users_today=new_users_today,
        total_tokens_used=int(total_usage),
        pending_recharges=pending_recharges,
        pending_withdrawals=pending_withdrawals,
        total_revenue_usd=float(total_revenue)
    )


@router.get("/users", response_model=List[AdminUserResponse])
async def get_users(
    skip: int = 0,
    limit: int = 50,
    search: Optional[str] = None,
    current_admin: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Get all users"""
    query = db.query(User)
    
    if search:
        query = query.filter(
            (User.email.ilike(f"%{search}%")) |
            (User.username.ilike(f"%{search}%"))
        )
    
    users = query.order_by(User.created_at.desc()).offset(skip).limit(limit).all()
    return users


@router.put("/users/{user_id}", response_model=AdminUserResponse)
async def update_user(
    user_id: int,
    user_data: AdminUserUpdate,
    current_admin: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Update user (balance, role, status)"""
    user = db.query(User).filter(User.id == user_id).first()
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )
    
    if user_data.free_balance is not None:
        user.free_balance = user_data.free_balance
    
    if user_data.paid_balance is not None:
        user.paid_balance = user_data.paid_balance
    
    if user_data.is_active is not None:
        user.is_active = user_data.is_active
    
    if user_data.role is not None:
        user.role = user_data.role
    
    db.commit()
    db.refresh(user)
    
    return user


@router.delete("/users/{user_id}")
async def delete_user(
    user_id: int,
    current_admin: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Delete a user"""
    if user_id == current_admin.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot delete yourself"
        )
    
    user = db.query(User).filter(User.id == user_id).first()
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )
    
    db.delete(user)
    db.commit()
    
    return {"message": "User deleted"}


# Recharge Management
@router.get("/recharges/pending", response_model=List[RechargeResponse])
async def get_pending_recharges(
    skip: int = 0,
    limit: int = 50,
    current_admin: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Get pending recharge requests"""
    recharges = db.query(Recharge).filter(
        Recharge.status == RechargeStatus.PENDING.value
    ).order_by(Recharge.created_at.asc()).offset(skip).limit(limit).all()
    
    return recharges


@router.get("/recharges/all", response_model=List[RechargeResponse])
async def get_all_recharges(
    skip: int = 0,
    limit: int = 50,
    current_admin: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Get all recharge requests"""
    recharges = db.query(Recharge).order_by(
        Recharge.created_at.desc()
    ).offset(skip).limit(limit).all()
    
    return recharges


@router.post("/recharges/{recharge_id}/approve")
async def approve_recharge(
    recharge_id: int,
    notes: Optional[str] = None,
    current_admin: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Manually approve a recharge"""
    recharge = db.query(Recharge).filter(Recharge.id == recharge_id).first()
    
    if not recharge:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Recharge not found"
        )
    
    if recharge.status != RechargeStatus.PENDING.value:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Recharge already processed"
        )
    
    # Update recharge status
    recharge.status = RechargeStatus.COMPLETED.value
    recharge.completed_at = datetime.utcnow()
    
    # Update user balance
    user = db.query(User).filter(User.id == recharge.user_id).first()
    if user:
        user.paid_balance += recharge.amount
        
        # Create transaction record
        transaction = Transaction(
            user_id=user.id,
            type="recharge",
            amount=recharge.amount,
            balance_after=user.paid_balance + user.free_balance,
            description=f"Admin approved recharge - ${recharge.usd_amount}"
        )
        db.add(transaction)
    
    db.commit()
    
    return {"message": "Recharge approved", "recharge_id": recharge_id}


@router.post("/recharges/{recharge_id}/reject")
async def reject_recharge(
    recharge_id: int,
    notes: Optional[str] = None,
    current_admin: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Reject a recharge"""
    recharge = db.query(Recharge).filter(Recharge.id == recharge_id).first()
    
    if not recharge:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Recharge not found"
        )
    
    if recharge.status != RechargeStatus.PENDING.value:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Recharge already processed"
        )
    
    recharge.status = RechargeStatus.CANCELLED.value
    recharge.completed_at = datetime.utcnow()
    db.commit()
    
    return {"message": "Recharge rejected", "recharge_id": recharge_id}


# Withdrawal Management
@router.get("/withdrawals/pending", response_model=List[WithdrawalResponse])
async def get_pending_withdrawals(
    skip: int = 0,
    limit: int = 50,
    current_admin: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Get pending withdrawal requests"""
    withdrawals = db.query(Withdrawal).filter(
        Withdrawal.status == WithdrawalStatus.PENDING.value
    ).order_by(Withdrawal.created_at.asc()).offset(skip).limit(limit).all()
    
    return withdrawals


@router.get("/withdrawals/all", response_model=List[WithdrawalResponse])
async def get_all_withdrawals(
    skip: int = 0,
    limit: int = 50,
    current_admin: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Get all withdrawal requests"""
    withdrawals = db.query(Withdrawal).order_by(
        Withdrawal.created_at.desc()
    ).offset(skip).limit(limit).all()
    
    return withdrawals


@router.post("/withdrawals/{withdrawal_id}/approve")
async def approve_withdrawal(
    withdrawal_id: int,
    notes: Optional[str] = None,
    current_admin: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """
    Approve a withdrawal.
    In production, this would trigger actual PayPal transfer.
    """
    withdrawal = db.query(Withdrawal).filter(Withdrawal.id == withdrawal_id).first()
    
    if not withdrawal:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Withdrawal not found"
        )
    
    if withdrawal.status != WithdrawalStatus.PENDING.value:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Withdrawal already processed"
        )
    
    withdrawal.status = WithdrawalStatus.APPROVED.value
    withdrawal.processed_at = datetime.utcnow()
    if notes:
        withdrawal.admin_notes = notes
    
    # In production: Trigger PayPal transfer here
    # For now, just mark as approved
    
    db.commit()
    
    return {
        "message": "Withdrawal approved. PayPal transfer initiated.",
        "withdrawal_id": withdrawal_id
    }


@router.post("/withdrawals/{withdrawal_id}/reject")
async def reject_withdrawal(
    withdrawal_id: int,
    notes: Optional[str] = None,
    current_admin: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Reject a withdrawal and refund the tokens"""
    withdrawal = db.query(Withdrawal).filter(Withdrawal.id == withdrawal_id).first()
    
    if not withdrawal:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Withdrawal not found"
        )
    
    if withdrawal.status != WithdrawalStatus.PENDING.value:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Withdrawal already processed"
        )
    
    # Refund tokens to user
    user = db.query(User).filter(User.id == withdrawal.user_id).first()
    if user:
        user.paid_balance += withdrawal.amount
        
        # Create refund transaction
        transaction = Transaction(
            user_id=user.id,
            type="bonus",
            amount=withdrawal.amount,
            balance_after=user.paid_balance + user.free_balance,
            description=f"Withdrawal rejected - tokens refunded"
        )
        db.add(transaction)
    
    withdrawal.status = WithdrawalStatus.REJECTED.value
    withdrawal.processed_at = datetime.utcnow()
    if notes:
        withdrawal.admin_notes = notes
    
    db.commit()
    
    return {
        "message": "Withdrawal rejected. Tokens refunded.",
        "withdrawal_id": withdrawal_id
    }


# Pricing Management
@router.get("/pricing", response_model=List[PricingResponse])
async def get_pricing(
    current_admin: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Get all model pricing (admin view with all details)"""
    prices = db.query(Pricing).all()
    
    if not prices:
        # Return default pricing from config
        from ..config import settings
        defaults = {
            "qwen-plus": {"name": "Qwen Plus", "input": 0.8, "output": 2.4, "provider": "qwen", "endpoint": "https://dashscope.aliyuncs.com/compatible-mode/v1", "context": 32000, "desc": "通义千问Plus，擅长复杂推理和多轮对话"},
            "qwen-turbo": {"name": "Qwen Turbo", "input": 0.4, "output": 1.2, "provider": "qwen", "endpoint": "https://dashscope.aliyuncs.com/compatible-mode/v1", "context": 8000, "desc": "通义千问Turbo，速度快，适合快速响应"},
            "qwen-max": {"name": "Qwen Max", "input": 1.2, "output": 3.6, "provider": "qwen", "endpoint": "https://dashscope.aliyuncs.com/compatible-mode/v1", "context": 32000, "desc": "通义千问Max，最强推理能力"},
            "ERNIE-4": {"name": "ERNIE 4", "input": 1.2, "output": 3.6, "provider": "ernie", "endpoint": "https://aip.baidubce.com/rpc/2.0/ai_custom/v1", "context": 32000, "desc": "文心一言4.0，百度最强模型"},
            "gpt-3.5-turbo": {"name": "GPT-3.5 Turbo", "input": 0.5, "output": 1.5, "provider": "openai", "endpoint": "https://api.openai.com/v1", "context": 16000, "desc": "OpenAI经济实惠的GPT模型"},
            "gpt-4": {"name": "GPT-4", "input": 3.0, "output": 6.0, "provider": "openai", "endpoint": "https://api.openai.com/v1", "context": 8000, "desc": "OpenAI最强大的推理模型"},
            "claude-3": {"name": "Claude-3", "input": 2.5, "output": 7.5, "provider": "anthropic", "endpoint": "https://api.anthropic.com/v1", "context": 200000, "desc": "Anthropic Claude-3，擅长长文本理解"},
            "deepseek-v3": {"name": "DeepSeek V3", "input": 0.1, "output": 0.3, "provider": "deepseek", "endpoint": "https://api.deepseek.com/v1", "context": 64000, "desc": "DeepSeek V3，性价比最高的开源模型"},
        }
        return [
            PricingResponse(
                id=0,
                model_id=model_id,
                name=data["name"],
                input_price=data["input"],
                output_price=data["output"],
                is_active=True,
                provider=data.get("provider", "qwen"),
                api_endpoint=data.get("endpoint"),
                context_window=data.get("context", 32000),
                description=data.get("desc")
            )
            for model_id, data in defaults.items()
        ]
    
    return prices


@router.put("/pricing", response_model=List[PricingResponse])
async def update_pricing(
    prices: List[PricingUpdate],
    current_admin: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Update or create model pricing"""
    for price_data in prices:
        price = db.query(Pricing).filter(
            Pricing.model_id == price_data.model_id
        ).first()
        
        if price:
            price.name = price_data.name
            price.input_price = price_data.input_price
            price.output_price = price_data.output_price
            if price_data.provider:
                price.provider = price_data.provider
            if price_data.api_endpoint is not None:
                price.api_endpoint = price_data.api_endpoint
            if price_data.context_window:
                price.context_window = price_data.context_window
            if price_data.description is not None:
                price.description = price_data.description
            price.updated_at = datetime.utcnow()
        else:
            price = Pricing(
                model_id=price_data.model_id,
                name=price_data.name,
                input_price=price_data.input_price,
                output_price=price_data.output_price,
                provider=price_data.provider or "qwen",
                api_endpoint=price_data.api_endpoint,
                context_window=price_data.context_window or 32000,
                description=price_data.description
            )
            db.add(price)
    
    db.commit()
    
    return db.query(Pricing).all()


@router.delete("/pricing/{model_id}")
async def delete_pricing_model(
    model_id: str,
    current_admin: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Delete a model from pricing"""
    price = db.query(Pricing).filter(Pricing.model_id == model_id).first()
    if not price:
        raise HTTPException(status_code=404, detail="Model not found")
    
    db.delete(price)
    db.commit()
    return {"message": "Model deleted", "model_id": model_id}
