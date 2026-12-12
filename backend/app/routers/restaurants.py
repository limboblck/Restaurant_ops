from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user
from app.models import Restaurant, User
from app.schemas import RestaurantOut

router = APIRouter(prefix="/api/restaurants", tags=["Restaurants"])


@router.get("/current", response_model=RestaurantOut)
def current_restaurant(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return db.get(Restaurant, current_user.restaurant_id)
