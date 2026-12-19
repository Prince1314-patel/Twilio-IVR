"""
Application Configuration
========================

This module contains all application configuration settings including
environment variables and application constants.

Author: Advanced AI Systems Team
Last Modified: 2025-01-27
"""

import os
from dotenv import load_dotenv
from typing import Optional, Union

# Load environment variables
load_dotenv()

class Settings:
    """
    Application settings class that manages all configuration variables.
    
    This class centralizes all application settings including API keys,
    database configurations, and feature flags.
    """
    
    # Sarvam Voice Agent tool API: shared bearer token the Sarvam agent sends
    SARVAM_TOOL_TOKEN: str = os.getenv("SARVAM_TOOL_TOKEN", "")

    # Application Settings
    APP_NAME: str = "Healthcare AI Assistant"
    APP_VERSION: str = "2.0.0"
    DEBUG: bool = os.getenv("DEBUG", "False").lower() == "true"
    
    # Server Settings
    HOST: str = os.getenv("HOST", "0.0.0.0")
    PORT: int = int(os.getenv("PORT", "8000"))
    
    # Database Settings
    DATABASE_URL: str = os.getenv("DATABASE_URL", "")
    
    # Timezone Settings
    TIMEZONE: str = os.getenv("TIMEZONE", "Asia/Kolkata")
    
    # Business Hours
    BUSINESS_START_HOUR: int = int(os.getenv("BUSINESS_START_HOUR", "9"))
    BUSINESS_END_HOUR: int = int(os.getenv("BUSINESS_END_HOUR", "17"))


# Create global settings instance
settings = Settings()
