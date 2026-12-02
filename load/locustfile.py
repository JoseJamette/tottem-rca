"""Carga sintética para la aplicación experimental.

Cada usuario hace una compra por segundo (``constant_throughput(1)``), de modo que
el número de usuarios equivale a peticiones por segundo: 20 usuarios = 20 rps
(estado inicial) y 120 usuarios = 120 rps (escenario E3).
"""

import random

from locust import HttpUser, constant_throughput, task

PRODUCTS = [f"sku-{i:03d}" for i in range(1, 51)]


class Shopper(HttpUser):
    wait_time = constant_throughput(1)

    @task
    def checkout(self) -> None:
        payload = {"product_id": random.choice(PRODUCTS), "quantity": random.randint(1, 3)}
        # El timeout del cliente supera los reintentos internos (3 × 2 s) para observar la cascada completa.
        self.client.post("/checkout", json=payload, name="/checkout", timeout=15)
