from fastapi import APIRouter, Depends, HTTPException, status, Request, Query
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from typing import Optional
import httpx
from urllib.parse import urlencode

from ..database import get_db
from ..models import User, Recharge, RechargeStatus
from ..schemas import PayPalOrderResponse, RechargeResponse
from ..auth import get_current_active_user
from ..config import settings

router = APIRouter(prefix="/api/paypal", tags=["PayPal"])

# PayPal access token cache
paypal_access_token = {"token": None, "expires_at": 0}


async def get_paypal_access_token() -> str:
    """Get PayPal access token with caching"""
    import time
    
    # Check if we have a valid cached token
    if paypal_access_token["token"] and paypal_access_token["expires_at"] > time.time():
        return paypal_access_token["token"]
    
    if not settings.PAYPAL_CLIENT_ID or not settings.PAYPAL_CLIENT_SECRET:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="PayPal not configured"
        )
    
    # Get new token
    async with httpx.AsyncClient() as client:
        response = await client.post(
            f"{settings.PAYPAL_BASE_URL}/v1/oauth2/token",
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Authorization": f"Basic {settings.PAYPAL_CLIENT_ID}:{settings.PAYPAL_CLIENT_SECRET}".encode('ascii').decode('base64').strip()
            },
            data={"grant_type": "client_credentials"}
        )
        
        if response.status_code != 200:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"PayPal auth failed: {response.text}"
            )
        
        data = response.json()
        paypal_access_token["token"] = data["access_token"]
        paypal_access_token["expires_at"] = time.time() + data["expires_in"] - 60  # Refresh 1 min early
        
        return data["access_token"]


@router.post("/create-order", response_model=PayPalOrderResponse)
async def create_paypal_order(
    tokens: int = Query(..., gt=0),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Create a PayPal order for token purchase.
    Returns the PayPal checkout URL.
    """
    if not settings.PAYPAL_CLIENT_ID:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="PayPal not configured"
        )
    
    # Calculate USD amount (1 USD = 1,000,000 tokens)
    usd_amount = round(tokens / settings.TOKEN_USD_RATE, 2)
    
    # Create recharge record first
    recharge = Recharge(
        user_id=current_user.id,
        amount=tokens,
        usd_amount=usd_amount,
        status=RechargeStatus.PENDING.value
    )
    db.add(recharge)
    db.commit()
    db.refresh(recharge)
    
    # Get PayPal access token
    access_token = await get_paypal_access_token()
    
    # Create PayPal order
    async with httpx.AsyncClient() as client:
        response = await client.post(
            f"{settings.PAYPAL_BASE_URL}/v2/checkout/orders",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json"
            },
            json={
                "intent": "CAPTURE",
                "purchase_units": [{
                    "amount": {
                        "currency_code": "USD",
                        "value": str(usd_amount)
                    },
                    "description": f"TokenHub - {tokens:,} Tokens",
                    "custom_id": str(recharge.id)
                }]
            }
        )
        
        if response.status_code != 201:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"PayPal order creation failed: {response.text}"
            )
        
        data = response.json()
        
        # Store PayPal order ID
        recharge.paypal_order_id = data["id"]
        db.commit()
        
        # Find approval URL
        approval_url = None
        for link in data.get("links", []):
            if link.get("rel") == "approve":
                approval_url = link.get("href")
                break
        
        if not approval_url:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Could not get PayPal approval URL"
            )
        
        return PayPalOrderResponse(
            order_id=data["id"],
            approval_url=approval_url
        )


@router.get("/success")
async def paypal_success(
    token: str = Query(...),  # PayPal order ID
    db: Session = Depends(get_db)
):
    """
    Handle PayPal payment success.
    This is called after user approves the PayPal payment.
    In production, you should verify with PayPal webhook instead.
    """
    access_token = await get_paypal_access_token()
    
    # Capture the order
    async with httpx.AsyncClient() as client:
        response = await client.post(
            f"{settings.PAYPAL_BASE_URL}/v2/checkout/orders/{token}/capture",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json"
            }
        )
        
        if response.status_code != 201:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Payment capture failed: {response.text}"
            )
        
        capture_data = response.json()
        
        # Find the recharge by PayPal order ID
        recharge = db.query(Recharge).filter(
            Recharge.paypal_order_id == token,
            Recharge.status == RechargeStatus.PENDING.value
        ).first()
        
        if not recharge:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Recharge order not found"
            )
        
        # Update recharge
        from datetime import datetime
        recharge.status = RechargeStatus.COMPLETED.value
        recharge.completed_at = datetime.utcnow()
        
        # Get capture ID
        for capture in capture_data.get("purchase_units", []):
            for payment in capture.get("payments", {}).get("captures", []):
                recharge.paypal_capture_id = payment.get("id")
        
        # Update user balance
        user = db.query(User).filter(User.id == recharge.user_id).first()
        if user:
            user.paid_balance += recharge.amount
            
            # Create transaction record
            from ..models import Transaction
            transaction = Transaction(
                user_id=user.id,
                type="recharge",
                amount=recharge.amount,
                balance_after=user.paid_balance + user.free_balance,
                description=f"Recharge via PayPal - ${recharge.usd_amount}"
            )
            db.add(transaction)
        
        db.commit()
        
        return {
            "message": "Payment successful! Tokens have been credited.",
            "recharge_id": recharge.id,
            "tokens": recharge.amount,
            "usd_amount": recharge.usd_amount
        }


@router.get("/cancel")
async def paypal_cancel(token: str = Query(...)):
    """Handle PayPal payment cancellation"""
    return {
        "message": "Payment was cancelled. Your tokens have not been charged."
    }


@router.post("/webhook")
async def paypal_webhook(request: Request, db: Session = Depends(get_db)):
    """
    Handle PayPal webhooks.
    In production, verify webhook signature.
    """
    import json
    body = await request.json()
    
    event_type = body.get("event_type")
    
    if event_type == "CHECKOUT.ORDER.APPROVED":
        # Order was approved
        pass
    
    elif event_type == "PAYMENT.CAPTURE.COMPLETED":
        # Payment completed - credit tokens
        pass
    
    elif event_type == "PAYMENT.CAPTURE.DENIED":
        # Payment denied
        pass
    
    return {"status": "received"}
