from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.routers import auth, branches, kitchen, customers, inventory, menu, orders, restaurants, roles, settings as settings_router, table_management, users, reports, purchasing, guest_order
from app.routers import cash, refunds, recipes, delivery, pos_completion


app = FastAPI(
    title="Restaurant POS API",
    version="0.2.0",
    description="Restaurant POS API",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(branches.router)
app.include_router(customers.router)
app.include_router(inventory.router)
app.include_router(users.router)
app.include_router(roles.router)
app.include_router(restaurants.router)
app.include_router(menu.router)
app.include_router(settings_router.router)
app.include_router(table_management.router)
app.include_router(orders.router)
app.include_router(kitchen.router)
app.include_router(reports.router)
app.include_router(purchasing.router)
app.include_router(guest_order.router)
app.include_router(cash.router)
app.include_router(refunds.router)
app.include_router(recipes.router)
app.include_router(delivery.router)
app.include_router(pos_completion.router)
UPLOAD_ROOT = Path(__file__).resolve().parent.parent / "uploads"
UPLOAD_ROOT.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=UPLOAD_ROOT), name="uploads")


@app.get("/api/health")
def health():
    return {"status": "ok"}
