import os
import secrets
from pathlib import Path

from fastapi import FastAPI, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from database import SessionLocal, engine, Base
import models
import schemas

# Create all the tables in village.db (if they don't exist yet)
Base.metadata.create_all(bind=engine)

app = FastAPI(title="DFastrack")

ADMIN_USER = "admin"
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "shop123")  # set this on Render
SESSION_COOKIE = "admin_session"
SESSION_SECONDS = 60 * 60 * 8  # 8 hours
ADMIN_SESSIONS = set()  # valid login tokens (cleared when the server restarts)


class LoginRequest(BaseModel):
    username: str
    password: str


def require_admin(request: Request):
    token = request.cookies.get(SESSION_COOKIE)
    if not token or token not in ADMIN_SESSIONS:
        raise HTTPException(401, "Please log in as admin")
    return True


# Gives each request its own database connection, then closes it
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Converts the customer's quantity into the product's stock unit (Kg or Litre)
# 1 Kg = 1000 Gr
def to_base_quantity(product, qty, unit):
    if qty <= 0:
        raise HTTPException(400, f"Quantity for {product.name} must be more than 0")

    base = product.unit.strip().lower()
    chosen = unit.strip().lower()

    if chosen == base:
        factor = 1
    elif base == "kg" and chosen == "gr":
        factor = 0.001
    else:
        raise HTTPException(400, f"{product.name} cannot be ordered in {unit}")

    return round(qty * factor, 6)


@app.get("/")
def home():
    return FileResponse(Path(__file__).parent / "index.html")


# The admin page itself is public. It shows a login form until you log in,
# and the data routes below stay protected.
@app.get("/admin")
def admin():
    return FileResponse(Path(__file__).parent / "admin.html")


# ---------- ADMIN LOGIN ----------

@app.get("/admin/session")
def admin_session(request: Request):
    token = request.cookies.get(SESSION_COOKIE)
    return {"logged_in": bool(token and token in ADMIN_SESSIONS)}


@app.post("/admin/login")
def admin_login(data: LoginRequest, response: Response):
    user_ok = secrets.compare_digest(data.username, ADMIN_USER)
    pass_ok = secrets.compare_digest(data.password, ADMIN_PASSWORD)
    if not (user_ok and pass_ok):
        raise HTTPException(401, "Wrong username or password")

    token = secrets.token_urlsafe(32)
    ADMIN_SESSIONS.add(token)
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        max_age=SESSION_SECONDS,
        httponly=True,    # JavaScript on the page cannot read it
        secure=True,      # sent over HTTPS only (Render uses HTTPS)
        samesite="lax",
    )
    return {"logged_in": True}


@app.post("/admin/logout")
def admin_logout(request: Request, response: Response):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        ADMIN_SESSIONS.discard(token)
    response.delete_cookie(SESSION_COOKIE)
    return {"logged_in": False}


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
    if not o.items:
        raise HTTPException(400, "Please add at least one product")

    order = models.Order(customer_name=o.customer_name, phone=o.phone, address=o.address)
    db.add(order)
    db.flush()  # gives the order an id without saving everything yet

    total = 0.0
    bill = []

    for item in o.items:
        product = db.query(models.Product).filter(models.Product.id == item.product_id).first()
        if not product:
            raise HTTPException(404, f"Product {item.product_id} not found")

        base_qty = to_base_quantity(product, item.quantity, item.unit)

        if product.stock < base_qty:
            raise HTTPException(400, f"Not enough stock for {product.name}")

        product.stock = round(product.stock - base_qty, 6)
        line_total = round(product.price * base_qty, 2)
        total += line_total

        db.add(models.OrderItem(
            order_id=order.id,
            product_id=product.id,
            quantity=base_qty,
            unit=item.unit,
            display_qty=item.quantity,
            price=line_total,
        ))

        bill.append({
            "name": product.name,
            "quantity": item.quantity,
            "unit": item.unit,
            "price": line_total,
        })

    order.total = round(total, 2)
    db.commit()

    return {
        "order_id": order.id,
        "total": order.total,
        "status": order.status,
        "bill": bill,
    }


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
                {
                    "name": p.name,
                    "quantity": oi.display_qty,
                    "unit": oi.unit,
                    "price": oi.price,
                }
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
