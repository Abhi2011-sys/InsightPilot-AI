"""Environment-backed application settings."""

from pathlib import Path
from decimal import Decimal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_ROOT.parent


class Settings(BaseSettings):
    app_name: str = "InsightPilot AI API"
    app_env: str = "development"
    database_url: str = "sqlite:///data/insightpilot.db"
    frontend_origin: str = "http://localhost:3000"
    max_upload_size_mb: int = 50
    ai_enabled: bool = False
    ai_provider: str = ""
    ai_api_key: str = ""
    ai_model: str = ""

    # Configurable heuristics; these are not universal business benchmarks.
    insight_revenue_decline: Decimal = Field(default=Decimal("0.10"), gt=0, le=1)
    insight_significant_revenue_decline: Decimal = Field(default=Decimal("0.25"), gt=0, le=1)
    insight_revenue_growth: Decimal = Field(default=Decimal("0.15"), gt=0, le=10)
    insight_gross_profit_decline: Decimal = Field(default=Decimal("0.10"), gt=0, le=1)
    insight_margin_deterioration_pp: Decimal = Field(default=Decimal("0.05"), gt=0, le=1)
    insight_low_product_margin: Decimal = Field(default=Decimal("0.15"), ge=0, lt=1)
    insight_high_product_margin: Decimal = Field(default=Decimal("0.40"), gt=0, le=10)
    insight_single_product_concentration: Decimal = Field(default=Decimal("0.30"), gt=0, le=1)
    insight_top_three_concentration: Decimal = Field(default=Decimal("0.60"), gt=0, le=1)
    insight_category_decline: Decimal = Field(default=Decimal("0.15"), gt=0, le=1)
    insight_regional_growth: Decimal = Field(default=Decimal("0.20"), gt=0, le=10)
    insight_aov_change: Decimal = Field(default=Decimal("0.10"), gt=0, le=10)
    insight_data_quality_warning_rate: Decimal = Field(default=Decimal("0.05"), gt=0, le=1)
    insight_minimum_period_orders: int = Field(default=30, ge=1)
    insight_minimum_segment_records: int = Field(default=10, ge=1)

    @model_validator(mode="after")
    def validate_insight_threshold_relationships(self):
        if self.insight_significant_revenue_decline < self.insight_revenue_decline:
            raise ValueError("INSIGHT_SIGNIFICANT_REVENUE_DECLINE must be at least INSIGHT_REVENUE_DECLINE")
        if self.insight_high_product_margin <= self.insight_low_product_margin:
            raise ValueError("INSIGHT_HIGH_PRODUCT_MARGIN must exceed INSIGHT_LOW_PRODUCT_MARGIN")
        if self.insight_top_three_concentration < self.insight_single_product_concentration:
            raise ValueError("INSIGHT_TOP_THREE_CONCENTRATION must be at least INSIGHT_SINGLE_PRODUCT_CONCENTRATION")
        return self

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )


settings = Settings()

if settings.max_upload_size_mb < 1:
    raise ValueError("MAX_UPLOAD_SIZE_MB must be at least 1")
