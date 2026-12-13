from app.core import create_app
from app.routes import internal, router

app = create_app("catalog")
app.include_router(router)
app.include_router(internal)
