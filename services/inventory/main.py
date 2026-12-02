"""Servicio C (inventario): devuelve la disponibilidad de un producto.

Los datos están en memoria. Es el servicio en el que se inyectan la caída (E1) y
la latencia (E2).
"""

from fastapi import HTTPException

from tottem_common import create_app

app = create_app("inventory")

STOCK = {f"sku-{i:03d}": 50 + (i * 7) % 100 for i in range(1, 51)}


@app.get("/stock/{product_id}")
async def get_stock(product_id: str):
    if product_id not in STOCK:
        raise HTTPException(status_code=404, detail="unknown product")
    return {"product_id": product_id, "available": STOCK[product_id]}
