"""Servicio A (pasarela): punto de entrada del flujo de compra.

Genera el identificador de correlación si la petición no lo trae e invoca al
servicio de pedidos.
"""

import os

from fastapi import Request
from pydantic import BaseModel, Field

from tottem_common import create_app

ORDERS_URL = os.getenv("ORDERS_URL", "http://orders:8000")

app = create_app("gateway", generates_correlation_id=True)


class CheckoutRequest(BaseModel):
    product_id: str = Field(..., examples=["sku-001"])
    quantity: int = Field(1, ge=1, le=10)


@app.post("/checkout")
async def checkout(body: CheckoutRequest, request: Request):
    response = await request.app.state.upstream.request(
        "orders", "POST", f"{ORDERS_URL}/orders", json=body.model_dump())
    return response.json()
