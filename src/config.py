from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "y", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return int(raw)


def _env_path(name: str, default: str) -> Path:
    raw = os.getenv(name, default).strip()
    return Path(raw)


@dataclass(frozen=True)
class EmailSettings:
    host: str
    port: int
    user: str
    password: str
    folder: str
    from_filter: str
    subject_filter: str
    lookback_days: int
    safe_mode: bool
    mark_as_seen: bool
    move_processed: bool
    processed_folder: str
    error_folder: str


@dataclass(frozen=True)
class PathSettings:
    base_dir: Path
    input_dir: Path
    download_dir: Path
    extracted_dir: Path
    processed_dir: Path
    error_dir: Path
    output_dir: Path
    log_dir: Path
    database_path: Path

    @property
    def csv_path(self) -> Path:
        return self.output_dir / "facturas_consolidadas.csv"

    def all_directories(self) -> list[Path]:
        return [
            self.base_dir,
            self.input_dir,
            self.download_dir,
            self.extracted_dir,
            self.processed_dir,
            self.error_dir,
            self.output_dir,
            self.log_dir,
        ]


@dataclass(frozen=True)
class RuntimeSettings:
    watch_interval_seconds: int


@dataclass(frozen=True)
class SupabaseSettings:
    enabled: bool
    url: str
    service_role_key: str
    table: str


@dataclass(frozen=True)
class AppConfig:
    email: EmailSettings
    paths: PathSettings
    runtime: RuntimeSettings
    supabase: SupabaseSettings
    project_root: Path = PROJECT_ROOT


def load_config(env_file: str | Path | None = None) -> AppConfig:
    target = Path(env_file) if env_file else PROJECT_ROOT / ".env"
    load_dotenv(target, override=False)

    email = EmailSettings(
        host=os.getenv("EMAIL_HOST", "imap.gmail.com"),
        port=_env_int("EMAIL_PORT", 993),
        user=os.getenv("EMAIL_USER", "").strip(),
        password=os.getenv("EMAIL_PASSWORD", "").strip(),
        folder=os.getenv("EMAIL_FOLDER", "INBOX").strip() or "INBOX",
        from_filter=os.getenv("EMAIL_FROM_FILTER", "").strip(),
        subject_filter=os.getenv("EMAIL_SUBJECT_FILTER", "").strip(),
        lookback_days=_env_int("EMAIL_LOOKBACK_DAYS", 7),
        safe_mode=_env_bool("EMAIL_SAFE_MODE", True),
        mark_as_seen=_env_bool("EMAIL_MARK_AS_SEEN", False),
        move_processed=_env_bool("EMAIL_MOVE_PROCESSED", False),
        processed_folder=os.getenv("EMAIL_PROCESSED_FOLDER", "Procesadas").strip() or "Procesadas",
        error_folder=os.getenv("EMAIL_ERROR_FOLDER", "Errores").strip() or "Errores",
    )

    paths = PathSettings(
        base_dir=_env_path("BASE_DIR", r"C:\FacturasDIAN"),
        input_dir=_env_path("INPUT_DIR", r"C:\FacturasDIAN\entrada_manual"),
        download_dir=_env_path("DOWNLOAD_DIR", r"C:\FacturasDIAN\downloads"),
        extracted_dir=_env_path("EXTRACTED_DIR", r"C:\FacturasDIAN\extracted"),
        processed_dir=_env_path("PROCESSED_DIR", r"C:\FacturasDIAN\processed"),
        error_dir=_env_path("ERROR_DIR", r"C:\FacturasDIAN\errors"),
        output_dir=_env_path("OUTPUT_DIR", r"C:\FacturasDIAN\salida"),
        log_dir=_env_path("LOG_DIR", r"C:\FacturasDIAN\logs"),
        database_path=_env_path("DATABASE_PATH", r"C:\FacturasDIAN\facturas.sqlite"),
    )

    runtime = RuntimeSettings(
        watch_interval_seconds=_env_int("WATCH_INTERVAL_SECONDS", 300),
    )

    supabase = SupabaseSettings(
        enabled=_env_bool("SUPABASE_ENABLED", False),
        url=os.getenv("SUPABASE_URL", "").strip(),
        service_role_key=os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip(),
        table=os.getenv("SUPABASE_TABLE", "facturas_dian").strip() or "facturas_dian",
    )

    return AppConfig(email=email, paths=paths, runtime=runtime, supabase=supabase)


def ensure_directories(config: AppConfig) -> None:
    for directory in config.paths.all_directories():
        directory.mkdir(parents=True, exist_ok=True)
