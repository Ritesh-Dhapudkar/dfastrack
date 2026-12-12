from typing import List
from pydantic import BaseModel


class ProductCreate(BaseModel):
    name: str
    price: float
    stock: float
    unit: str


class OrderItemCreate(BaseModel):
    product_id: int
    quantity: float          # amount the customer typed, e.g. 250
    unit: str = "Kg"         # unit chosen: Kg, gr, or the product's own unit


class OrderCreate(BaseModel):
    customer_name: str
    phone: str
    address: str
    items: List[OrderItemCreate]


class StatusUpdate(BaseModel):
    status: str
