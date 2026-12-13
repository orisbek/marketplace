from app.core import create_app
from app.routes import router

app = create_app("reviews")
app.include_router(router)
