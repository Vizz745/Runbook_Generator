from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.0-flash"
    gemini_embedding_model: str = "text-embedding-004"
    chroma_persist_dir: str = "./data/chroma_store"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
