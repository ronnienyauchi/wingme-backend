from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import os

from database import engine, Base, IS_SQLITE
import models
from sqlalchemy import text, inspect as sa_inspect

# Create all tables (new tables only)
Base.metadata.create_all(bind=engine)

# SQLite-only: safely add columns added after initial migration
# (PostgreSQL gets a clean schema from create_all above)
if IS_SQLITE:
    def _add_column_if_missing(table, column, col_type):
        try:
            with engine.connect() as conn:
                cols = [c["name"] for c in sa_inspect(engine).get_columns(table)]
                if column not in cols:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}"))
                    conn.commit()
        except Exception:
            pass

    _add_column_if_missing("activities", "auto_accept", "BOOLEAN DEFAULT 0")
    _add_column_if_missing("wing_requests", "note", "TEXT")

# Import routers
from routers import auth, users, activities, wings, ratings, chat, admin

app = FastAPI(
    title="Wing Me API",
    description="Social hangout app — post activities, find your crew.",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

# CORS — open for mobile app (React Native sends no Origin header)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve uploaded files
os.makedirs("uploads", exist_ok=True)
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")

# Include routers
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(activities.router)
app.include_router(wings.router)
app.include_router(ratings.router)
app.include_router(chat.router)
app.include_router(admin.router)


@app.get("/")
def root():
    return {
        "app": "Wing Me",
        "version": "1.0.0",
        "message": "Your mission, should you choose to accept it...",
        "docs": "/docs",
    }


@app.get("/health")
def health():
    return {"status": "operational"}
