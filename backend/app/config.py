from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql://prixproche:prixproche@localhost:5432/prixproche"
    redis_url: str = "redis://localhost:6379/0"
    gemini_api_key: str = ""
    google_maps_api_key: str = ""
    secret_key: str = "change_me"
    default_radius_km: int = 5
    max_radius_km: int = 20

    class Config:
        env_file = ".env"


settings = Settings()
