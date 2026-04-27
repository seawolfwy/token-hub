from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List
from datetime import datetime

from ..database import get_db
from ..models import User, Recharge, Withdrawal, Transaction, RechargeStatus, WithdrawalStatus
from ..schemas import (
    RechargeCreate, RechargeResponse, WithdrawalCreate, WithdrawalResponse,
    UserBalance, TransactionResponse
)
from ..auth import get_current_active_user
from ..config import settings

router = APIRouter(prefix="/api/tokens", tags=["Tokens"])


@router.get("/balance", response_model=UserBalance)
async def get_balance(
    current_user: User = Depends(get_current_active_user)
):
    """Get user's token balance"""
    return {
        "free_balance": current_user.free_balance,
        "paid_balance": current_user.paid_balance,
        "total": current_user.free_balance + current_user.paid_balance
    }


@router.post("/recharge", response_model=RechargeResponse)
async def create_recharge_order(
    recharge_data: RechargeCreate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Create a recharge order.
    In production, this would integrate with PayPal to create a payment order.
    For now, it creates a pending order that can be approved after PayPal confirmation.
    """
    if recharge_data.tokens < 1000:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Minimum recharge is 1000 tokens"
        )
    
    # Create recharge order
    recharge = Recharge(
        user_id=current_user.id,
        amount=recharge_data.tokens,
        usd_amount=recharge_data.usd_amount,
        status=RechargeStatus.PENDING.value
    )
    db.add(recharge)
    db.commit()
    db.refresh(recharge)
    
    return recharge


@router.post("/recharge/complete/{order_id}")
async def complete_recharge(
    order_id: str,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Complete a recharge after PayPal payment is confirmed.
    This endpoint should be called by the PayPal webhook or after successful payment.
    """
    recharge = db.query(Recharge).filter(
        Recharge.id == order_id,
        Recharge.user_id == current_user.id
    ).first()
    
    if not recharge:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Recharge order not found"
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
    current_user.paid_balance += recharge.amount
    
    # Create transaction record
    transaction = Transaction(
        user_id=current_user.id,
        type="recharge",
        amount=recharge.amount,
        balance_after=current_user.paid_balance + current_user.free_balance,
        description=f"Recharge via PayPal - ${recharge.usd_amount}"
    )
    db.add(transaction)
    db.commit()
    db.refresh(recharge)
    
    return recharge


@router.get("/recharges", response_model=List[RechargeResponse])
async def get_recharges(
    skip: int = 0,
    limit: int = 20,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Get user's recharge history"""
    recharges = db.query(Recharge).filter(
        Recharge.user_id == current_user.id
    ).order_by(Recharge.created_at.desc()).offset(skip).limit(limit).all()
    return recharges


@router.post("/withdraw", response_model=WithdrawalResponse)
async def create_withdrawal(
    withdrawal_data: WithdrawalCreate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Create a withdrawal request.
    Withdrawal converts tokens to USD and sends to PayPal.
    Subject to admin approval.
    """
    # Check balance
    if current_user.paid_balance < withdrawal_data.amount:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Insufficient balance"
        )
    
    # Calculate USD amount and fee
    usd_amount = withdrawal_data.amount / settings.TOKEN_USD_RATE
    fee = usd_amount * (settings.WITHDRAWAL_FEE_PERCENT / 100)
    net_amount = usd_amount - fee
    
    if net_amount < 0.01:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Amount too small after fees"
        )
    
    # Create withdrawal request
    withdrawal = Withdrawal(
        user_id=current_user.id,
        amount=withdrawal_data.amount,
        usd_amount=net_amount,
        fee=fee,
        paypal_email=withdrawal_data.paypal_email,
        status=WithdrawalStatus.PENDING.value
    )
    db.add(withdrawal)
    
    # Deduct from balance
    current_user.paid_balance -= withdrawal_data.amount
    
    # Create transaction record
    transaction = Transaction(
        user_id=current_user.id,
        type="withdrawal",
        amount=-withdrawal_data.amount,
        balance_after=current_user.paid_balance + current_user.free_balance,
        description=f"Withdrawal request - ${net_amount:.2f} to {withdrawal_data.paypal_email}"
    )
    db.add(transaction)
    
    db.commit()
    db.refresh(withdrawal)
    
    return withdrawal


@router.get("/withdrawals", response_model=List[WithdrawalResponse])
async def get_withdrawals(
    skip: int = 0,
    limit: int = 20,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Get user's withdrawal history"""
    withdrawals = db.query(Withdrawal).filter(
        Withdrawal.user_id == current_user.id
    ).order_by(Withdrawal.created_at.desc()).offset(skip).limit(limit).all()
    return withdrawals


@router.get("/history", response_model=List[TransactionResponse])
async def get_transaction_history(
    skip: int = 0,
    limit: int = 50,
    transaction_type: str = None,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Get user's transaction history"""
    query = db.query(Transaction).filter(Transaction.user_id == current_user.id)
    
    if transaction_type:
        query = query.filter(Transaction.type == transaction_type)
    
    transactions = query.order_by(Transaction.created_at.desc()).offset(skip).limit(limit).all()
    return transactions
