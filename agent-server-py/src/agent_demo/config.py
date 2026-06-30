from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PYTHON_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = PYTHON_ROOT.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    openai_api_key: str = Field(default="", alias="OPENAI_API_KEY")
    openai_base_url: str = Field(
        default="https://api.openai.com/v1",
        alias="OPENAI_BASE_URL",
    )
    default_model: str = Field(default="gpt-4o-mini", alias="DEFAULT_MODEL")

    host: str = Field(default="0.0.0.0", alias="HOST")
    port: int = Field(default=8888, alias="PORT")
    api_key: str = Field(default="", alias="API_KEY")

    max_tool_rounds: int = Field(default=10, alias="MAX_TOOL_ROUNDS")
    skills_dir: str = Field(default="skills", alias="SKILLS_DIR")
    enable_builtin_tools: bool = Field(default=True, alias="ENABLE_BUILTIN_TOOLS")

    enable_mcp_client: bool = Field(default=True, alias="ENABLE_MCP_CLIENT")
    mcp_servers_config: str = Field(default="mcp_servers.json", alias="MCP_SERVERS_CONFIG")
    enable_mcp_server: bool = Field(default=True, alias="ENABLE_MCP_SERVER")
    mcp_server_path: str = Field(default="/mcp", alias="MCP_SERVER_PATH")

    http_tool_timeout: float = Field(default=30.0, alias="HTTP_TOOL_TIMEOUT")
    http_tool_max_response_bytes: int = Field(
        default=1_048_576,
        alias="HTTP_TOOL_MAX_RESPONSE_BYTES",
    )
    http_tool_allowed_hosts: str = Field(default="", alias="HTTP_TOOL_ALLOWED_HOSTS")
    http_tool_enforce_allowed_hosts: bool = Field(
        default=True,
        alias="HTTP_TOOL_ENFORCE_ALLOWED_HOSTS",
    )
    http_tool_block_private_hosts: bool = Field(
        default=True,
        alias="HTTP_TOOL_BLOCK_PRIVATE_HOSTS",
    )

    file_tool_allowed_dirs: str = Field(default=".", alias="FILE_TOOL_ALLOWED_DIRS")
    file_tool_default_read_bytes: int = Field(
        default=65_536,
        alias="FILE_TOOL_DEFAULT_READ_BYTES",
    )
    file_tool_max_read_bytes: int = Field(
        default=524_288,
        alias="FILE_TOOL_MAX_READ_BYTES",
    )
    file_tool_default_max_lines: int = Field(
        default=200,
        alias="FILE_TOOL_DEFAULT_MAX_LINES",
    )
    file_tool_max_lines: int = Field(
        default=2_000,
        alias="FILE_TOOL_MAX_LINES",
    )
    file_tool_max_glob_results: int = Field(
        default=500,
        alias="FILE_TOOL_MAX_GLOB_RESULTS",
    )
    file_tool_max_list_entries: int = Field(
        default=5_000,
        alias="FILE_TOOL_MAX_LIST_ENTRIES",
    )
    file_tool_max_write_bytes: int = Field(
        default=524_288,
        alias="FILE_TOOL_MAX_WRITE_BYTES",
    )

    python_tool_timeout: float = Field(default=30.0, alias="PYTHON_TOOL_TIMEOUT")
    python_tool_max_output_bytes: int = Field(
        default=65_536,
        alias="PYTHON_TOOL_MAX_OUTPUT_BYTES",
    )

    shell_tool_timeout: float = Field(default=120.0, alias="SHELL_TOOL_TIMEOUT")
    shell_tool_max_timeout: float = Field(default=600.0, alias="SHELL_TOOL_MAX_TIMEOUT")
    shell_tool_max_output_bytes: int = Field(
        default=65_536,
        alias="SHELL_TOOL_MAX_OUTPUT_BYTES",
    )
    shell_tool_block_dangerous: bool = Field(
        default=True,
        alias="SHELL_TOOL_BLOCK_DANGEROUS",
    )

    grep_tool_timeout: float = Field(default=30.0, alias="GREP_TOOL_TIMEOUT")
    grep_tool_default_max_results: int = Field(
        default=200,
        alias="GREP_TOOL_DEFAULT_MAX_RESULTS",
    )
    grep_tool_max_results: int = Field(
        default=1_000,
        alias="GREP_TOOL_MAX_RESULTS",
    )
    grep_tool_max_context: int = Field(default=5, alias="GREP_TOOL_MAX_CONTEXT")

    git_tool_timeout: float = Field(default=30.0, alias="GIT_TOOL_TIMEOUT")
    git_tool_max_output_bytes: int = Field(
        default=65_536,
        alias="GIT_TOOL_MAX_OUTPUT_BYTES",
    )
    git_tool_default_log_count: int = Field(default=20, alias="GIT_TOOL_DEFAULT_LOG_COUNT")
    git_tool_max_log_count: int = Field(default=100, alias="GIT_TOOL_MAX_LOG_COUNT")

    browser_tool_timeout: float = Field(default=30.0, alias="BROWSER_TOOL_TIMEOUT")
    browser_tool_max_result_bytes: int = Field(
        default=65_536,
        alias="BROWSER_TOOL_MAX_RESULT_BYTES",
    )
    browser_tool_headless: bool = Field(default=True, alias="BROWSER_TOOL_HEADLESS")
    browser_tool_wait_until: str = Field(default="load", alias="BROWSER_TOOL_WAIT_UNTIL")
    browser_tool_wait_ms: int = Field(default=0, alias="BROWSER_TOOL_WAIT_MS")
    browser_tool_max_wait_ms: int = Field(default=10_000, alias="BROWSER_TOOL_MAX_WAIT_MS")
    browser_tool_mode: str = Field(default="auto", alias="BROWSER_TOOL_MODE")
    browser_tool_cdp_url: str = Field(default="", alias="BROWSER_TOOL_CDP_URL")
    browser_tool_cdp_new_tab: bool = Field(default=True, alias="BROWSER_TOOL_CDP_NEW_TAB")
    browser_tool_cdp_close_page: bool = Field(default=True, alias="BROWSER_TOOL_CDP_CLOSE_PAGE")
    browser_tool_cdp_hidden: bool = Field(default=True, alias="BROWSER_TOOL_CDP_HIDDEN")
    browser_tool_cdp_allow_remote: bool = Field(
        default=False,
        alias="BROWSER_TOOL_CDP_ALLOW_REMOTE",
    )

    document_tool_default_rows: int = Field(default=100, alias="DOCUMENT_TOOL_DEFAULT_ROWS")
    document_tool_max_rows: int = Field(default=500, alias="DOCUMENT_TOOL_MAX_ROWS")
    document_tool_default_pages: int = Field(default=10, alias="DOCUMENT_TOOL_DEFAULT_PAGES")
    document_tool_max_pages: int = Field(default=50, alias="DOCUMENT_TOOL_MAX_PAGES")
    document_tool_default_chars: int = Field(default=16_384, alias="DOCUMENT_TOOL_DEFAULT_CHARS")
    document_tool_max_chars: int = Field(default=100_000, alias="DOCUMENT_TOOL_MAX_CHARS")
    document_tool_default_paragraphs: int = Field(
        default=50,
        alias="DOCUMENT_TOOL_DEFAULT_PARAGRAPHS",
    )
    document_tool_max_paragraphs: int = Field(
        default=500,
        alias="DOCUMENT_TOOL_MAX_PARAGRAPHS",
    )

    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    model_log_enabled: bool = Field(default=True, alias="MODEL_LOG_ENABLED")
    model_log_max_chars: int = Field(default=8000, alias="MODEL_LOG_MAX_CHARS")

    @property
    def skills_path(self) -> Path:
        path = Path(self.skills_dir)
        if path.is_absolute():
            return path.resolve()
        return (REPO_ROOT / path).resolve()

    @property
    def mcp_servers_config_path(self) -> Path:
        path = Path(self.mcp_servers_config)
        if path.is_absolute():
            return path.resolve()
        return (PYTHON_ROOT / path).resolve()


settings = Settings()
