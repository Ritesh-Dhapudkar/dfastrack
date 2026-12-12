from pydantic import BaseModel
from typing import List


class ProductCreate(BaseModel):
    name: str
    price: float
    stock: int
    unit: str = "piece"


class OrderItemCreate(BaseModel):
    product_id: int
    quantity: int


class OrderCreate(BaseModel):
    customer_name: str
    phone: str
    address: str
    items: List[OrderItemCreate]


class StatusUpdate(BaseModel):
    status: str
