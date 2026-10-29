import os
from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache

class Settings(BaseSettings):
    # App Config
    env: str = "dev"  # dev, staging, prod, production
    environment: str = "dev"
    app_name: str = "Servly API"

    @property
    def is_production(self) -> bool:
        return self.env.lower() in ("prod", "production") or self.environment.lower() in ("prod", "production")

    
    # Supabase Config
    supabase_url: str = ""
    supabase_key: str = ""

    # ML Config
    model_path: str = "ml/eta_model.pkl"
    
    # Rate Limiting
    rate_limit_enabled: bool = True

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

@lru_cache()
def get_settings():
    return Settings()
