from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from server.database import init_db
from server.routes import session, agents, tasks, activity, context, episodes, artifacts

app = FastAPI(title="SCTX Shared Context Backend", version="0.3.0")

# Setup CORS middleware to allow local UI development connections
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("startup")
def startup_event():
    init_db()

# Include routers
app.include_router(session.router)
app.include_router(agents.router)
app.include_router(tasks.router)
app.include_router(activity.router)
app.include_router(context.router)
app.include_router(episodes.router)
app.include_router(artifacts.router)

@app.get("/")
def read_root():
    return {"message": "SCTX Shared Context API Backend is running"}
