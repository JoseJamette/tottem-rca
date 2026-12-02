# Imagen única para los tres servicios; SERVICE elige el módulo (gateway, orders, inventory).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY common/ /app/common/
ENV PYTHONPATH=/app/common
ARG SERVICE
COPY ${SERVICE}/ /app/service/

RUN useradd --uid 10001 --no-create-home app
USER 10001
EXPOSE 8000
# Un único worker: el escenario E3 depende de que la saturación sea observable por pod.
CMD ["uvicorn", "service.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--log-level", "warning"]
