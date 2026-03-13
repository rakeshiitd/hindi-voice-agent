from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    # Deepgram ASR (Hindi)
    deepgram_api_key: str
    deepgram_language: str = "hi"
    deepgram_model: str = "nova-2"
    deepgram_sample_rate: int = 16000
    deepgram_channels: int = 1

    # LLM (OpenAI-compatible — works with Groq, Baseten, OpenAI, etc.)
    llm_api_key: str
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_model: str = "llama-3.3-70b-versatile"

    # Edge TTS (FREE — no API key needed!)
    tts_voice: str = "hi-IN-SwaraNeural"
    tts_sample_rate: int = 48000


settings = Settings()
