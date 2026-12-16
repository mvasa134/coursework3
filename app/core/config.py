
from functools import lru_cache
from typing import Optional
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, model_validator
from urllib.parse import quote_plus

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_env: str = Field(default="development", alias="APP_ENV")
    app_host: str = Field(default="0.0.0.0", alias="APP_HOST")
    app_port: int = Field(default=8000, alias="APP_PORT")
    app_workers: int = Field(default=1, alias="APP_WORKERS")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    enable_docs: Optional[bool] = Field(default=None, alias="ENABLE_DOCS")
    cors_origins: str = Field(default="", alias="CORS_ORIGINS")

    secret_key: str = Field(alias="SECRET_KEY")
    algorithm: str = Field(default="HS256", alias="ALGORITHM")
    access_token_expire_minutes: int = Field(default=60, alias="ACCESS_TOKEN_EXPIRE_MINUTES")
    refresh_token_expire_days: int = Field(default=7, alias="REFRESH_TOKEN_EXPIRE_DAYS")

    mssql_connection_string: Optional[str] = Field(default=None, alias="MSSQL_CONNECTION_STRING")

    mssql_server: Optional[str] = Field(default=None, alias="MSSQL_SERVER")
    mssql_port: int = Field(default=1433, alias="MSSQL_PORT")
    mssql_database: Optional[str] = Field(default=None, alias="MSSQL_DATABASE")
    mssql_user: Optional[str] = Field(default=None, alias="MSSQL_USER")
    mssql_password: Optional[str] = Field(default=None, alias="MSSQL_PASSWORD")
    mssql_driver: str = Field(default="ODBC Driver 18 for SQL Server", alias="MSSQL_DRIVER")
    mssql_encrypt: str = Field(default="yes", alias="MSSQL_ENCRYPT")
    mssql_trust_server_certificate: str = Field(default="no", alias="MSSQL_TRUST_SERVER_CERTIFICATE")

    mqtt_enabled: bool = Field(default=True, alias="MQTT_ENABLED")
    mqtt_broker_host: str = Field(default="localhost", alias="MQTT_BROKER_HOST")
    mqtt_broker_port: int = Field(default=1883, alias="MQTT_BROKER_PORT")
    mqtt_username: Optional[str] = Field(default=None, alias="MQTT_USERNAME")
    mqtt_password: Optional[str] = Field(default=None, alias="MQTT_PASSWORD")
    mqtt_client_id: str = Field(default="street-lighting-api", alias="MQTT_CLIENT_ID")
    mqtt_tls_enabled: bool = Field(default=False, alias="MQTT_TLS_ENABLED")
    mqtt_tls_ca_certs: Optional[str] = Field(default=None, alias="MQTT_TLS_CA_CERTS")
    mqtt_tls_certfile: Optional[str] = Field(default=None, alias="MQTT_TLS_CERTFILE")
    mqtt_tls_keyfile: Optional[str] = Field(default=None, alias="MQTT_TLS_KEYFILE")
    mqtt_topic_register: str = Field(default="lighting/+/register", alias="MQTT_TOPIC_REGISTER")
    mqtt_workers: int = Field(default=4, ge=1, le=16, alias="MQTT_WORKERS")
    mqtt_auto_register: bool = Field(default=True, alias="MQTT_AUTO_REGISTER")

    mqtt_topic_telemetry: str = Field(default="lighting/+/telemetry", alias="MQTT_TOPIC_TELEMETRY")
    mqtt_topic_command: str = Field(default="lighting/{device_id}/command", alias="MQTT_TOPIC_COMMAND")
    mqtt_topic_status: str = Field(default="lighting/+/status", alias="MQTT_TOPIC_STATUS")
    mqtt_health_enabled: bool = Field(default=True, alias="MQTT_HEALTH_ENABLED")
    mqtt_topic_ping: str = Field(default="lighting/{device_id}/ping", alias="MQTT_TOPIC_PING")
    mqtt_ping_interval_sec: int = Field(default=60, ge=5, alias="MQTT_PING_INTERVAL_SEC")
    mqtt_ping_timeout_sec: int = Field(default=15, ge=1, alias="MQTT_PING_TIMEOUT_SEC")
    incident_verify_samples: int = Field(default=3, ge=1, le=50, alias="INCIDENT_VERIFY_SAMPLES")
    incident_verify_timeout_hours: float = Field(default=24.0, gt=0, alias="INCIDENT_VERIFY_TIMEOUT_HOURS")
    work_order_group_by_controller: bool = Field(default=True, alias="WORK_ORDER_GROUP_BY_CONTROLLER")
    no_link_incident_after_hours: float = Field(default=12.0, ge=0, alias="NO_LINK_INCIDENT_AFTER_HOURS")

    telegram_bot_token: Optional[str] = Field(default=None, alias="TELEGRAM_BOT_TOKEN")
    telegram_chat_id: Optional[str] = Field(default=None, alias="TELEGRAM_CHAT_ID")
    telegram_polling: bool = Field(default=True, alias="TELEGRAM_POLLING")
    telegram_api_base: str = Field(default="https://api.telegram.org", alias="TELEGRAM_API_BASE")
    telegram_link_minutes: int = Field(default=15, ge=1, le=1440, alias="TELEGRAM_LINK_MINUTES")
    web_push_vapid_public_key: Optional[str] = Field(default=None, alias="WEB_PUSH_VAPID_PUBLIC_KEY")
    web_push_vapid_private_key: Optional[str] = Field(default=None, alias="WEB_PUSH_VAPID_PRIVATE_KEY")
    web_push_vapid_claims_sub: str = Field(default="mailto:admin@example.com", alias="WEB_PUSH_VAPID_CLAIMS_SUB")
    smtp_host: Optional[str] = Field(default=None, alias="SMTP_HOST")
    smtp_port: int = Field(default=587, alias="SMTP_PORT")
    smtp_user: Optional[str] = Field(default=None, alias="SMTP_USER")
    smtp_password: Optional[str] = Field(default=None, alias="SMTP_PASSWORD")
    smtp_from: str = Field(default="noreply@streetlighting.local", alias="SMTP_FROM")
    smtp_from_name: str = Field(default="Вуличне освітлення", alias="SMTP_FROM_NAME")
    smtp_security: str = Field(default="starttls", alias="SMTP_SECURITY")

    app_public_url: str = Field(default="http://localhost:8000", alias="APP_PUBLIC_URL")
    email_activation_required: bool = Field(default=True, alias="EMAIL_ACTIVATION_REQUIRED")
    activation_token_hours: int = Field(default=72, alias="ACTIVATION_TOKEN_HOURS")
    password_reset_token_minutes: int = Field(default=60, alias="PASSWORD_RESET_TOKEN_MINUTES")
    password_reset_resend_seconds: int = Field(default=60, alias="PASSWORD_RESET_RESEND_SECONDS")

    co2_emission_factor_kg_per_kwh: float = Field(default=0.45, alias="CO2_EMISSION_FACTOR_KG_PER_KWH")

    lockout_threshold: int = Field(default=5, alias="LOCKOUT_THRESHOLD")
    lockout_duration_minutes: int = Field(default=30, alias="LOCKOUT_DURATION_MINUTES")

    curfew_brightness_pct: int = Field(default=100, alias="CURFEW_BRIGHTNESS_PCT")
    holiday_brightness_pct: int = Field(default=100, alias="HOLIDAY_BRIGHTNESS_PCT")

    brightness_change_cooldown_minutes: int = Field(
        default=5, alias="BRIGHTNESS_CHANGE_COOLDOWN_MINUTES"
    )

    manual_override_minutes: int = Field(default=30, ge=1, alias="MANUAL_OVERRIDE_MINUTES")
    manual_command_min_interval_sec: int = Field(default=3, ge=0, alias="MANUAL_COMMAND_MIN_INTERVAL_SEC")
    brightness_ramp_step_pct: int = Field(default=20, ge=1, le=100, alias="BRIGHTNESS_RAMP_STEP_PCT")
    brightness_deadband_pct: int = Field(default=3, ge=0, le=50, alias="BRIGHTNESS_DEADBAND_PCT")

    light_sensor_on_lux: float = Field(default=50.0, ge=0, alias="LIGHT_SENSOR_ON_LUX")
    light_sensor_off_lux: float = Field(default=1000.0, gt=0, alias="LIGHT_SENSOR_OFF_LUX")
    light_sensor_max_age_minutes: int = Field(default=10, ge=1, alias="LIGHT_SENSOR_MAX_AGE_MINUTES")

    wave_default_count: int = Field(default=3, ge=1, le=10, alias="WAVE_DEFAULT_COUNT")
    wave_step_delay_ms: int = Field(default=300, ge=0, le=2000, alias="WAVE_STEP_DELAY_MS")
    wave_direction_window_sec: int = Field(default=15, ge=1, alias="WAVE_DIRECTION_WINDOW_SEC")

    default_min_brightness_pct: int = Field(default=10, alias="DEFAULT_MIN_BRIGHTNESS_PCT")

    local_timezone: str = Field(default="Europe/Kyiv", alias="LOCAL_TIMEZONE")

    telemetry_poll_interval_minutes: int = Field(default=5, ge=1, le=15, alias="TELEMETRY_POLL_INTERVAL_MINUTES")
    no_response_periods: int = Field(default=3, ge=1, alias="NO_RESPONSE_PERIODS")
    voltage_nominal_v: float = Field(default=230.0, alias="VOLTAGE_NOMINAL_V")
    voltage_min_v: float = Field(default=207.0, alias="VOLTAGE_MIN_V")
    voltage_max_v: float = Field(default=253.0, alias="VOLTAGE_MAX_V")
    voltage_fault_duration_sec: int = Field(default=60, ge=0, alias="VOLTAGE_FAULT_DURATION_SEC")
    phase_loss_voltage_v: float = Field(default=50.0, alias="PHASE_LOSS_VOLTAGE_V")
    short_circuit_current_ratio: float = Field(default=1.5, alias="SHORT_CIRCUIT_CURRENT_RATIO")
    led_failure_power_ratio: float = Field(default=0.5, alias="LED_FAILURE_POWER_RATIO")

    telemetry_retention_months: int = Field(default=12, ge=1, alias="TELEMETRY_RETENTION_MONTHS")
    sensor_events_retention_days: int = Field(default=90, ge=1, alias="SENSOR_EVENTS_RETENTION_DAYS")
    backup_enabled: bool = Field(default=False, alias="BACKUP_ENABLED")
    backup_hour_utc: int = Field(default=1, ge=0, le=23, alias="BACKUP_HOUR_UTC")

    @model_validator(mode="after")
    def _check_production_secrets(self) -> "Settings":
        if self.app_env.lower() == "production":
            weak = self.secret_key.lower().startswith(("change-me", "your-", "secret")) or len(self.secret_key) < 32
            if weak:
                raise ValueError(
                    "SECRET_KEY у production має бути випадковим рядком довжиною ≥ 32 символи "
                    "(згенеруйте: python -c \"import secrets; print(secrets.token_urlsafe(48))\")"
                )
        return self

    @property
    def docs_enabled(self) -> bool:
        return self.is_development if self.enable_docs is None else self.enable_docs

    @property
    def cors_origin_list(self) -> list[str]:
        if self.is_development and not self.cors_origins:
            return ["*"]
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def stale_controller_timeout_seconds(self) -> int:
        return self.telemetry_poll_interval_minutes * 60 * self.no_response_periods

    @property
    def is_development(self) -> bool:
        return self.app_env.lower() == "development"

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"

    @property
    def database_url(self) -> str:
        return "mssql+pyodbc:///?odbc_connect=" + quote_plus(self.build_connection_string())
    def build_connection_string(self) -> str:
        if self.mssql_connection_string:
            return self.mssql_connection_string

        parts = [
            f"Driver={{{self.mssql_driver}}}",
            f"Server=tcp:{self.mssql_server},{self.mssql_port}",
            f"Database={self.mssql_database}",
            f"Uid={self.mssql_user}",
            f"Pwd={self.mssql_password}",
            f"Encrypt={self.mssql_encrypt}",
            f"TrustServerCertificate={self.mssql_trust_server_certificate}",
            "Connection Timeout=30",
            "autotranslate=no",
        ]
        return ";".join(parts)


@lru_cache
def get_settings() -> Settings:
    """Синглтон для отримання налаштувань (кешується)."""
    return Settings()