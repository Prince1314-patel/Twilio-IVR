"""
FastAPI Main Application
=======================

This is the main FastAPI application that serves as the backend for the
Healthcare AI Assistant. It serves the appointment REST API and the tool endpoints that the
Sarvam Voice Agent calls during phone calls (/api/sarvam/tools/*).

Features:
- Appointment and availability REST API
- Sarvam voice-agent tool API (bearer-token protected)

Author: Advanced AI Systems Team
Last Modified: 2025-01-28
"""

import os
import time
import uuid
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy import text
import uvicorn

from app.apis import availability, appointments, sarvam_tools
from app.core.config import settings
from app.database.session import engine, ensure_schema
from app.core.logger_config import setup_logging, get_application_logger, get_error_logger

# Initialize logging system
environment = os.getenv("ENVIRONMENT", "development")
setup_logging(environment=environment)

# Get loggers
logger = get_application_logger()
error_logger = get_error_logger()

# Log application startup
logger.info("Healthcare AI Assistant API starting up", extra={
    'environment': environment,
    'version': '2.0.0',
    'startup': True
}) 

# Initialize FastAPI app
app = FastAPI(
    title="Healthcare AI Assistant API",
    description="FastAPI backend for the Healthcare voice assistant (Sarvam Voice Agents)",
    version="2.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

# Add CORS middleware
cors_origins = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://localhost:5173").split(",")
cors_methods = os.getenv("CORS_ALLOW_METHODS", "GET,POST,PUT,DELETE,OPTIONS").split(",")
cors_headers = os.getenv("CORS_ALLOW_HEADERS", "*").split(",")
cors_credentials = os.getenv("CORS_ALLOW_CREDENTIALS", "true").lower() == "true"

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=cors_credentials,
    allow_methods=cors_methods,
    allow_headers=cors_headers,
)

# Logging middleware for request/response tracking
@app.middleware("http")
async def logging_middleware(request: Request, call_next):
    """
    Middleware to log HTTP requests and responses with timing information.
    
    This middleware logs all incoming HTTP requests with method, path, and timing.
    It also logs response status codes and handles any errors that occur during processing.
    """
    start_time = time.time()
    request_id = f"req_{int(start_time * 1000)}_{uuid.uuid4().hex[:8]}"
    
    # Extract client information
    client_host = getattr(request.client, 'host', 'unknown') if request.client else 'unknown'
    user_agent = request.headers.get('user-agent', 'unknown')
    
    # Log incoming request
    logger.info(f"Incoming {request.method} request to {request.url.path}", extra={
        'request_id': request_id,
        'method': request.method,
        'path': str(request.url.path),
        'query_params': str(request.query_params) if request.query_params else None,
        'client_host': client_host,
        'user_agent': user_agent,
        'request_start': True
    })
    
    try:
        # Process the request
        response = await call_next(request)
        
        # Calculate processing time
        process_time = time.time() - start_time
        duration_ms = int(process_time * 1000)
        
        # Log successful response
        logger.info(f"Request completed: {request.method} {request.url.path} -> {response.status_code}", extra={
            'request_id': request_id,
            'method': request.method,
            'path': str(request.url.path),
            'status_code': response.status_code,
            'duration_ms': duration_ms,
            'request_complete': True
        })
        
        # Add timing header
        response.headers["X-Process-Time"] = str(process_time)
        response.headers["X-Request-ID"] = request_id
        
        return response
        
    except Exception as e:
        # Calculate processing time for error case
        process_time = time.time() - start_time
        duration_ms = int(process_time * 1000)
        
        # Log error
        error_logger.error(f"Request failed: {request.method} {request.url.path}", extra={
            'request_id': request_id,
            'method': request.method,
            'path': str(request.url.path),
            'duration_ms': duration_ms,
            'error_type': type(e).__name__,
            'error_message': str(e),
            'request_error': True
        }, exc_info=True)
        
        # Re-raise the exception to let FastAPI handle it
        raise

# Include routers
app.include_router(availability.router, prefix="/api/availability", tags=["availability"])
app.include_router(appointments.router, prefix="/api/appointments", tags=["appointments"])
app.include_router(sarvam_tools.router, prefix="/api/sarvam/tools", tags=["sarvam"])

@app.get("/", response_class=HTMLResponse)
async def root():
    """
    Root endpoint that returns a simple HTML page indicating the server is running.
    
    Returns:
        HTMLResponse: Simple HTML page with server status
    """
    logger.info("Root endpoint accessed")
    
    return HTMLResponse("""
    <html>
        <head>
            <title>Healthcare AI Assistant API</title>
        </head>
        <body>
            <h1>🏥 Healthcare AI Assistant API</h1>
            <p>Server is running successfully!</p>
            <p><a href="/docs">API Documentation</a></p>
        </body>
    </html>
    """)

@app.get("/health")
async def health_check():
    """
    Health check endpoint for monitoring and load balancers.
    
    Returns:
        dict: Server health status
    """
    logger.info("Health check endpoint accessed")
    
    return {
        "status": "healthy",
        "service": "Healthcare AI Assistant API",
        "version": "2.0.0",
        "timestamp": time.time()
    }

@app.get("/health/db")
async def health_db():
    """Check database connectivity. Returns 503 without error details on failure."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as e:
        error_logger.error("Database health check failed", extra={'error_type': type(e).__name__})
        return JSONResponse(status_code=503, content={"database": "unavailable"})
    return {"database": "ok"}

# Application startup event
@app.on_event("startup")
async def startup_event():
    """
    Application startup event handler.
    
    Logs application startup and performs any necessary initialization.
    """
    # Create missing tables so a fresh database (e.g. a new Neon branch) works.
    # A database outage must not take the whole app down: log it and keep
    # serving, so /health stays up and /health/db reports the problem.
    try:
        ensure_schema(engine)
    except Exception as e:
        error_logger.error("Schema bootstrap failed", extra={'error_type': type(e).__name__})

    logger.info("Healthcare AI Assistant API started successfully", extra={
        'environment': environment,
        'version': '2.0.0',
        'startup_complete': True,
        'host': settings.HOST,
        'port': settings.PORT
    })

# Application shutdown event
@app.on_event("shutdown")
async def shutdown_event():
    """
    Application shutdown event handler.
    
    Logs application shutdown and performs cleanup.
    """
    logger.info("Healthcare AI Assistant API shutting down", extra={
        'environment': environment,
        'version': '2.0.0',
        'shutdown': True
    })

if __name__ == "__main__":
    # Log server startup
    logger.info("Starting uvicorn server", extra={
        'host': "0.0.0.0",
        'port': 8000,
        'reload': True,
        'log_level': "info",
        'server_startup': True
    })
    
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info"
    )


