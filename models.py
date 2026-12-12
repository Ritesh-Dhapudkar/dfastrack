from datetime import datetime
from sqlalchemy import Column, Integer, String, Float, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from database import Base


class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    price = Column(Float, nullable=False)   # price per base unit (per kg or per litre)
    stock = Column(Float, nullable=False, default=0)  # stock in base unit (kg or litre)
    unit = Column(String, nullable=False, default="piece")


class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, index=True)
    customer_name = Column(String, nullable=False)
    phone = Column(String, nullable=False)
    address = Column(String, nullable=False)
    total = Column(Float, default=0)
    status = Column(String, default="placed")
    created_at = Column(DateTime, default=datetime.now)

    items = relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")


class OrderItem(Base):
    __tablename__ = "order_items"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    quantity = Column(Float, nullable=False)     # amount in base unit (kg or litre), used for stock
    unit = Column(String, nullable=False)        # unit the customer chose: Kg, gr, Litre
    display_qty = Column(Float, nullable=False)  # amount as the customer typed it, e.g. 250 for 250 gr
    price = Column(Float, nullable=False)        # line total in rupees

    order = relationship("Order", back_populates="items")
    product = relationship("Product")
