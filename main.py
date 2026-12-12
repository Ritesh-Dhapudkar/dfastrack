import os
import secrets
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi import FastAPI, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from database import SessionLocal, engine, Base
from pathlib import Path
import models
import schemas

# Create all the tables in village.db (if they don't exist yet)
Base.metadata.create_all(bind=engine)

app = FastAPI(title="DFastrack")

security = HTTPBasic()
ADMIN_USER = "admin"
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "shop123")  # change this before going online

def require_admin(credentials: HTTPBasicCredentials = Depends(security)):
    user_ok = secrets.compare_digest(credentials.username, ADMIN_USER)
    pass_ok = secrets.compare_digest(credentials.password, ADMIN_PASSWORD)
    if not (user_ok and pass_ok):
        raise HTTPException(401, "Wrong username or password", headers={"WWW-Authenticate": "Basic"})
    return True


# Gives each request its own database connection, then closes it
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@app.get("/")
def home():
    return FileResponse(Path(__file__).parent / "index.html")

@app.get("/admin", dependencies=[Depends(require_admin)])
def admin():
    return FileResponse(Path(__file__).parent / "admin.html")

# ---------- PRODUCTS ----------

@app.post("/products", dependencies=[Depends(require_admin)])
def add_product(p: schemas.ProductCreate, db: Session = Depends(get_db)):
    product = models.Product(**p.model_dump())
    db.add(product)
    db.commit()
    db.refresh(product)
    return product


@app.get("/products")
def list_products(db: Session = Depends(get_db)):
    return db.query(models.Product).all()

@app.put("/products/{product_id}", dependencies=[Depends(require_admin)])
def update_product(product_id: int, p: schemas.ProductCreate, db: Session = Depends(get_db)):
    product = db.query(models.Product).filter(models.Product.id == product_id).first()
    if not product:
        raise HTTPException(404, "Product not found")
    product.name = p.name
    product.price = p.price
    product.stock = p.stock
    product.unit = p.unit
    db.commit()
    db.refresh(product)
    return product

@app.delete("/products/{product_id}", dependencies=[Depends(require_admin)])
def delete_product(product_id: int, db: Session = Depends(get_db)):
    product = db.query(models.Product).filter(models.Product.id == product_id).first()
    if not product:
        raise HTTPException(404, "Product not found")
    used = db.query(models.OrderItem).filter(models.OrderItem.product_id == product_id).first()
    if used:
        raise HTTPException(400, "This product is in past orders. Set its stock to 0 instead.")
    db.delete(product)
    db.commit()
    return {"deleted": product_id}

# ---------- ORDERS ----------

@app.post("/orders")
def place_order(o: schemas.OrderCreate, db: Session = Depends(get_db)):
    order = models.Order(customer_name=o.customer_name, phone=o.phone, address=o.address)
    db.add(order)
    db.flush()  # gives the order an id without saving the whole thing yet

    total = 0
    for item in o.items:
        product = db.query(models.Product).filter(models.Product.id == item.product_id).first()
        if not product:
            raise HTTPException(404, f"Product {item.product_id} not found")
        if product.stock < item.quantity:
            raise HTTPException(400, f"Not enough stock for {product.name}")

        product.stock -= item.quantity
        total += product.price * item.quantity
        db.add(models.OrderItem(order_id=order.id, product_id=product.id,
                                quantity=item.quantity, price=product.price))

    order.total = total
    db.commit()
    return {"order_id": order.id, "total": total, "status": order.status}


@app.get("/orders", dependencies=[Depends(require_admin)])
def list_orders(db: Session = Depends(get_db)):
    orders = db.query(models.Order).order_by(models.Order.id.desc()).all()
    result = []
    for o in orders:
        rows = (
            db.query(models.OrderItem, models.Product)
            .join(models.Product, models.Product.id == models.OrderItem.product_id)
            .filter(models.OrderItem.order_id == o.id)
            .all()
        )
        result.append({
            "id": o.id,
            "customer_name": o.customer_name,
            "phone": o.phone,
            "address": o.address,
            "total": o.total,
            "status": o.status,
            "created_at": str(o.created_at),
            "items": [
                {"name": p.name, "quantity": oi.quantity, "price": oi.price}
                for oi, p in rows
            ],
        })
    return result


@app.put("/orders/{order_id}/status", dependencies=[Depends(require_admin)])
def update_status(order_id: int, s: schemas.StatusUpdate, db: Session = Depends(get_db)):
    order = db.query(models.Order).filter(models.Order.id == order_id).first()
    if not order:
        raise HTTPException(404, "Order not found")
    order.status = s.status
    db.commit()
    return {"order_id": order.id, "status": order.status}
