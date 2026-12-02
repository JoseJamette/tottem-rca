"""Servicio B (pedidos): valida el pedido y consulta disponibilidad al inventario.

Es el servicio con más lógica y el que tiene asociado el HPA (escenario E3). Cada
pedido consume CPU de forma controlada (``CPU_WORK_ITERATIONS``) para que, con un
límite de CPU bajo, el servicio se sature al aumentar la carga.
"""

import hashlib
import os
import uuid

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field

from tottem_common import create_app

INVENTORY_URL = os.getenv("INVENTORY_URL", "http://inventory:8000")
CPU_WORK_ITERATIONS = int(os.getenv("CPU_WORK_ITERATIONS", "3000"))

app = create_app("orders")


class OrderRequest(BaseModel):
    product_id: str
    quantity: int = Field(1, ge=1, le=10)


def validate_order(order: OrderRequest) -> str:
    """Trabajo de CPU sintético que representa la validación y el cálculo del pedido."""
    digest = f"{order.product_id}:{order.quantity}".encode()
    for _ in range(CPU_WORK_ITERATIONS):
        digest = hashlib.sha256(digest).digest()
    return digest.hex()[:16]


@app.post("/orders")
async def create_order(order: OrderRequest, request: Request):
    fingerprint = validate_order(order)
    response = await request.app.state.upstream.request(
        "inventory", "GET", f"{INVENTORY_URL}/stock/{order.product_id}")
    stock = response.json()
    if response.status_code == 404:
        raise HTTPException(status_code=404, detail="unknown product")
    accepted = stock["available"] >= order.quantity
    return {"order_id": f"o-{uuid.uuid4().hex[:8]}", "accepted": accepted,
            "available": stock["available"], "fingerprint": fingerprint}
