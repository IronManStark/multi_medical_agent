"""全局配置中心：所有连接信息 / 模型配置均从 backend/.env 读取。"""
import json
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class ModelEndpoint(BaseModel):
    """一个可调用的 OpenAI 兼容模型端点（可指向本地模型服务）。"""

    name: str
    model: str
    base_url: str
    api_key: str = ""
    temperature: float = 0.2


class AppSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # 服务
    app_name: str = "医疗健康Multi-Agent智能体平台"
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    cors_origins: str = "http://localhost:5173"

    # 认证 / JWT
    jwt_secret: str = "dev-secret-change-me-in-prod"
    jwt_expire_minutes: int = 720
    admin_initial_username: str = "admin"
    admin_initial_password: str = "admin123"

    # MySQL
    mysql_host: str = "10.211.55.4"
    mysql_port: int = 3306
    mysql_user: str = "root"
    mysql_password: str = ""
    mysql_database: str = "medical_agent"
    # HIS 只读库（平台业务库与 HIS 库同一实例不同 schema）
    his_database: str = "db_emr_zhangzhou"
    # 质控引擎规则库（预置机器规则 qc_rule）
    qc_database: str = "db_quality_ctrl_test"
    # 药品知识库（kg_medicine_detail 药品说明书明细表，第三方只读）
    knowledge_database: str = "knowledge_search_center_prod"

    # Elasticsearch
    es_hosts: str = "http://10.211.55.4:9200"
    es_user: str = "elastic"
    es_password: str = ""
    es_verify_certs: bool = False

    # Redis
    redis_url: str = ""
    redis_session_ttl: int = 3600

    # 体检报告上传
    report_upload_dir: str = "uploads/physical_reports"
    report_max_mb: int = 20
    report_ocr_max_pages: int = 10

    # Milvus
    milvus_enabled: bool = False
    milvus_host: str = "10.211.55.4"
    milvus_port: int = 19530
    milvus_user: str = ""
    milvus_password: str = ""
    milvus_collection_qc_rules: str = "qc_rules"
    # 药品知识库语义集合（一药一向量，与质控规则集合物理隔离）
    milvus_collection_medicine: str = "medicine_kb"
    # 智能问诊：疾病画像集合 / 诊疗指南文档块集合
    milvus_collection_clin_disease: str = "clin_disease_kb"
    milvus_collection_clin_guideline: str = "clin_guideline_kb"
    milvus_vector_dim: int = 512

    # LLM / Embedding（LLM_MODELS 在 .env 中为 JSON 字符串）
    llm_models: str = "[]"
    llm_default_model: str = "main"
    embedding_provider: str = "local"  # local | openai
    embedding_local_model: str = "BAAI/bge-small-zh-v1.5"
    embedding_model: str = ""
    embedding_base_url: str = ""
    embedding_api_key: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def es_host_list(self) -> list[str]:
        return [h.strip() for h in self.es_hosts.split(",") if h.strip()]

    @property
    def mysql_dsn(self) -> str:
        return (
            f"mysql+aiomysql://{self.mysql_user}:{self.mysql_password}"
            f"@{self.mysql_host}:{self.mysql_port}/{self.mysql_database}?charset=utf8mb4"
        )

    @property
    def mysql_root_dsn(self) -> str:
        """建库时使用（不指定 database）。"""
        return (
            f"mysql+aiomysql://{self.mysql_user}:{self.mysql_password}"
            f"@{self.mysql_host}:{self.mysql_port}/?charset=utf8mb4"
        )

    @property
    def his_dsn(self) -> str:
        """HIS 只读库 DSN。"""
        return (
            f"mysql+aiomysql://{self.mysql_user}:{self.mysql_password}"
            f"@{self.mysql_host}:{self.mysql_port}/{self.his_database}?charset=utf8mb4"
        )

    @property
    def qc_dsn(self) -> str:
        """质控引擎规则库 DSN（只读）。"""
        return (
            f"mysql+aiomysql://{self.mysql_user}:{self.mysql_password}"
            f"@{self.mysql_host}:{self.mysql_port}/{self.qc_database}?charset=utf8mb4"
        )

    @property
    def knowledge_dsn(self) -> str:
        """药品知识库 DSN（第三方库，应用侧只读）。"""
        return (
            f"mysql+aiomysql://{self.mysql_user}:{self.mysql_password}"
            f"@{self.mysql_host}:{self.mysql_port}/{self.knowledge_database}?charset=utf8mb4"
        )

    def model_endpoints(self) -> list[ModelEndpoint]:
        try:
            raw = json.loads(self.llm_models)
        except json.JSONDecodeError:
            return []
        return [ModelEndpoint(**item) for item in raw]

    def get_endpoint(self, name: str | None = None) -> ModelEndpoint | None:
        endpoints = self.model_endpoints()
        target = name or self.llm_default_model
        for ep in endpoints:
            if ep.name == target:
                return ep
        return endpoints[0] if endpoints else None


@lru_cache
def get_settings() -> AppSettings:
    return AppSettings()


settings = get_settings()
