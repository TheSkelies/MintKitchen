from app.routers.auth import router as auth_router
from app.routers.products import router as products_router
from app.routers.ingredients import router as ingredients_router
from app.routers.recipes import router as recipes_router
from app.routers.favorites import router as favorites_router
from app.routers.system import router as system_router
from app.routers.videos import router as videos_router
from app.routers.submissions import router as submissions_router
from app.routers.shopping import router as shopping_router

__all__ = [
    "auth_router",
    "products_router",
    "ingredients_router",
    "recipes_router",
    "favorites_router",
    "system_router",
    "videos_router",
    "submissions_router",
    "shopping_router",
]