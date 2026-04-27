from fastapi import APIRouter, Depends, HTTPException, status, Header, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from typing import Optional, List, Dict, Any
import httpx
import json
from datetime import datetime

from ..database import get_db
from ..models import User, ApiKey, UserApiKey, Pricing, UsageLog, Transaction
from ..auth import get_current_active_user, get_password_hash, verify_password
from ..config import settings

router = APIRouter(prefix="/api/proxy", tags=["LLM Proxy"])


def get_pricing(db: Session) -> Dict[str, Dict]:
    """Get current pricing from database or defaults"""
    prices = db.query(Pricing).filter(Pricing.is_active == True).all()
    
    if prices:
        return {p.model_id: {"input": p.input_price, "output": p.output_price} for p in prices}
    
    return settings.DEFAULT_PRICING


def calculate_cost(model: str, input_tokens: int, output_tokens: int, db: Session) -> int:
    """Calculate token cost based on model pricing"""
    pricing = get_pricing(db)
    
    if model not in pricing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown model: {model}"
        )
    
    model_pricing = pricing[model]
    # Price is per 1M tokens, so divide by 1M
    input_cost = int(input_tokens * model_pricing["input"] / 1_000_000)
    output_cost = int(output_tokens * model_pricing["output"] / 1_000_000)
    
    return input_cost + output_cost


def deduct_balance(user: User, cost: int, db: Session) -> bool:
    """Deduct tokens from user balance (prefer free balance)"""
    total_balance = user.free_balance + user.paid_balance
    
    if total_balance < cost:
        return False
    
    # Use free balance first
    if user.free_balance >= cost:
        user.free_balance -= cost
    else:
        remaining = cost - user.free_balance
        user.free_balance = 0
        user.paid_balance -= remaining
    
    return True


async def call_qwen_api(
    messages: List[Dict],
    model: str,
    temperature: float,
    max_tokens: int,
    api_key: str,
    stream: bool = False
) -> Dict:
    """Call Qwen API"""
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Qwen API key not configured"
        )
    
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }
    
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": stream
    }
    
    async with httpx.AsyncClient(timeout=120.0) as client:
        response = await client.post(
            f"{settings.QWEN_API_BASE}/chat/completions",
            headers=headers,
            json=payload
        )
        
        if response.status_code != 200:
            error_detail = response.text
            try:
                error_data = response.json()
                error_detail = error_data.get("error", {}).get("message", error_detail)
            except:
                pass
            
            raise HTTPException(
                status_code=response.status_code,
                detail=f"Qwen API error: {error_detail}"
            )
        
        return response.json()


@router.post("/chat")
async def chat_completion(
    request: Request,
    model: str = "qwen-plus",
    temperature: float = 0.7,
    max_tokens: int = 2000,
    stream: bool = False,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Proxy endpoint for LLM API calls.
    Uses the admin-configured Qwen API key or user's own key.
    """
    # Get request body
    body = await request.json()
    messages = body.get("messages", [])
    
    if not messages:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Messages are required"
        )
    
    # Determine which API key to use
    api_key = current_user.qwen_api_key or settings.QWEN_API_KEY
    
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Qwen API key not configured. Please contact admin or add your own key in settings."
        )
    
    # Get pricing for this model
    pricing = get_pricing(db)
    
    if model not in pricing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown model: {model}. Available models: {list(pricing.keys())}"
        )
    
    # For non-streaming, process normally
    if not stream:
        response = await call_qwen_api(
            messages=messages,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            api_key=api_key,
            stream=False
        )
        
        # Extract token usage
        usage = response.get("usage", {})
        input_tokens = usage.get("prompt_tokens", 0)
        output_tokens = usage.get("completion_tokens", 0)
        
        # Calculate cost
        cost = calculate_cost(model, input_tokens, output_tokens, db)
        
        # Deduct balance
        if not deduct_balance(current_user, cost, db):
            raise HTTPException(
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
                detail=f"Insufficient balance. Required: {cost} tokens, Available: {current_user.free_balance + current_user.paid_balance}"
            )
        
        # Create transaction record
        transaction = Transaction(
            user_id=current_user.id,
            type="usage",
            amount=-cost,
            balance_after=current_user.free_balance + current_user.paid_balance,
            description=f"API call - {model}",
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens
        )
        db.add(transaction)
        
        # Create usage log
        usage_log = UsageLog(
            api_key_id=None,  # No specific key used
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost=cost,
            request_data=json.dumps({"messages": len(messages), "model": model}),
            response_data=json.dumps({"choices": len(response.get("choices", []))})
        )
        db.add(usage_log)
        
        db.commit()
        
        return response
    else:
        # For streaming, return a streaming response
        async def generate():
            async with httpx.AsyncClient(timeout=120.0) as client:
                async with client.stream(
                    "POST",
                    f"{settings.QWEN_API_BASE}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json"
                    },
                    json={
                        "model": model,
                        "messages": messages,
                        "temperature": temperature,
                        "max_tokens": max_tokens,
                        "stream": True
                    }
                ) as response:
                    if response.status_code != 200:
                        error = f"API error: {response.text}"
                        yield f"data: {json.dumps({'error': error})}\n\n"
                        return
                    
                    total_output = 0
                    async for line in response.aiter_lines():
                        if line.startswith("data: "):
                            data = line[6:]
                            if data == "[DONE]":
                                yield "data: [DONE]\n\n"
                            else:
                                yield line + "\n\n"
                                # Try to count output tokens
                                try:
                                    chunk = json.loads(data)
                                    if "choices" in chunk:
                                        delta = chunk["choices"][0].get("delta", {})
                                        if "content" in delta:
                                            total_output += len(delta["content"])
                                except:
                                    pass
                    
                    # Estimate input tokens (rough approximation)
                    input_tokens = sum(len(str(m.get("content", ""))) for m in messages) // 4
                    estimated_cost = calculate_cost(model, input_tokens, total_output, db)
                    
                    # Note: For streaming, we can't easily track exact usage
                    # In production, you'd want to handle this differently
                    if current_user.free_balance + current_user.paid_balance < estimated_cost:
                        # Warning: user might run out of balance
                        pass
        
        return StreamingResponse(
            generate(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
            }
        )


@router.get("/models")
async def list_models(db: Session = Depends(get_db)):
    """List available models and their pricing"""
    pricing = get_pricing(db)
    
    models = []
    for model_id, prices in pricing.items():
        models.append({
            "id": model_id,
            "name": prices.get("name", model_id),
            "input_price": prices["input"],
            "output_price": prices["output"]
        })
    
    return {"models": models}


@router.get("/estimate")
async def estimate_cost(
    model: str,
    input_tokens: int = 0,
    output_tokens: int = 0,
    db: Session = Depends(get_db)
):
    """Estimate cost for a given usage"""
    cost = calculate_cost(model, input_tokens, output_tokens, db)
    
    return {
        "model": model,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "estimated_cost": cost,
        "estimated_usd": round(cost / settings.TOKEN_USD_RATE, 4)
    }
