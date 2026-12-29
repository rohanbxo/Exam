from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"

    # Your own model server, used instead of Groq when its address is set. Only these settings
    # choose the model, never a request. The web version always uses Groq.
    local_model_url: str = ""
    local_model: str = ""  # Empty takes the first model the server has.
    local_model_key: str = ""

    embed_model: str = "BAAI/bge-small-en-v1.5"

    host: str = "0.0.0.0"
    port: int = 7860

    # The simple version for a small free server. The search models run on Cloudflare, scans
    # can't be read, and each browser has its own space, which lasts until the server sleeps.
    web_version: bool = False
    cloudflare_account_id: str = ""
    cloudflare_api_token: str = ""

    # For a server that other people can open: each browser gets its own documents,
    # chats, notes and flashcards. Off, there is one space for everyone.
    separate_spaces: bool = False

    # Limits for those visitors. Groq's free tier allows 100 requests a day for each model,
    # so some are left for the key's owner. A follow-up question takes two.
    visitor_daily_requests: int = 10
    all_visitors_daily_requests: int = 70
    visitor_max_documents: int = 10
    # About 500 pages. Indexing more than this would keep the server busy for minutes.
    visitor_max_characters: int = 1_000_000
    visitor_unused_days: int = 30

    upload_dir: Path = Path("uploads")
    chroma_dir: Path = Path("chroma_store")
    history_db_name: str = "history.db"

    max_file_size: int = 20 * 1024 * 1024
    # Reading a scanned page takes a few seconds, so one file can't hold up the app.
    max_scanned_pages: int = 100
    max_scrape_bytes: int = 5 * 1024 * 1024
    scrape_timeout_seconds: float = 15.0

    # Chunk sizes are in tokens. The embedding model reads at most 512, so
    # anything longer would be silently cut off before it is embedded.
    chunk_size: int = 384
    chunk_overlap: int = 48

    similarity_top_k: int = 4
    hybrid_enabled: bool = True
    rerank_enabled: bool = True
    rerank_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    # Chunks taken from each search, and the number the reranker then scores.
    retrieval_candidates: int = 20

    # Kept low so a summarize request fits inside Groq's free-tier
    # token-per-minute budget; raise it on a paid tier.
    summarize_top_k: int = 10

    @model_validator(mode="after")
    def _check(self) -> "Settings":
        if self.web_version:
            self.local_model_url = ""
            self.separate_spaces = True
            self.rerank_enabled = False
            if not (self.cloudflare_account_id and self.cloudflare_api_token):
                raise ValueError(
                    "WEB_VERSION needs CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN"
                )
        if not self.local_model_url and "groq_api_key" not in self.model_fields_set:
            raise ValueError("Set GROQ_API_KEY, or LOCAL_MODEL_URL to use your own model")
        return self

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


settings = Settings()
