from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_version: str = "0.1.0-rc.1"
    app_env: str = "development"
    cors_allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    llm_provider: str = "openai_compatible"
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    llm_vision_model: str = ""
    llm_timeout_seconds: float = 60.0
    llm_json_mode: str = "auto"
    llm_protocol: str = "auto"
    llm_audit_thinking: str = "auto"
    llm_polish_thinking: str = "auto"
    llm_adapt_thinking: str = "auto"
    llm_repair_thinking: str = "off"
    llm_max_concurrency: int = 2
    llm_queue_timeout_seconds: float = 5.0
    use_mock_llm: bool = True
    max_content_chars: int = 20000

    # 第八轮B：文档导入与长文分段
    max_upload_bytes: int = 20 * 1024 * 1024
    max_document_chars: int = 2_000_000
    llm_context_window_tokens: int = 1_000_000
    llm_input_safety_ratio: float = 0.75
    audit_single_request_max_tokens: int = 100_000
    audit_chunk_target_tokens: int = 50_000
    audit_chunk_overlap_tokens: int = 500
    audit_job_ttl_seconds: float = 3600.0
    audit_job_max_count: int = 20

    # 第九轮：提示词 Profile 与模型管理
    prompt_profile: str = "tv_enterprise_v1"
    model_admin_enabled: bool = False
    model_admin_token: str = ""

    # 第十轮：长文上下文压缩（Document Context Compaction）
    context_compression_enabled: bool = True
    long_document_threshold_tokens: int = 80000
    global_context_max_tokens: int = 6000
    longform_chunk_target_tokens: int = 30000
    longform_chunk_overlap_tokens: int = 800
    boundary_context_tokens: int = 1200
    longform_audit_concurrency: int = 2
    longform_rewrite_concurrency: int = 1
    context_safety_margin_ratio: float = 0.12
    soft_threshold_ratio: float = 0.70
    hard_threshold_ratio: float = 0.85
    reserved_output_tokens: int = 4000
    reserved_repair_tokens: int = 2000

    # 第十一轮：统一 DeepSeek 官方（DEEPSEEK_* 优先；LLM_* 仅兼容读取）
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_api_key: str = ""
    deepseek_model: str = "deepseek-v4-flash"
    deepseek_json_mode: str = "auto"
    deepseek_timeout_seconds: float = 60.0
    deepseek_audit_thinking: str = "auto"
    deepseek_polish_thinking: str = "off"
    deepseek_adapt_thinking: str = "off"
    deepseek_repair_thinking: str = "off"
    deepseek_longform_audit_thinking: str = "auto"
    deepseek_longform_rewrite_thinking: str = "off"

    # 第十二轮：阿里百炼作为可配置备用供应商（凭据与 DeepSeek 完全隔离）
    bailian_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    bailian_api_key: str = ""
    bailian_model: str = ""
    # 默认关闭自动跨供应商故障转移（数据合规/费用/一致性）
    model_auto_failover_enabled: bool = False

    # 提示词管理（默认关闭）
    prompt_admin_enabled: bool = False
    prompt_admin_token: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
