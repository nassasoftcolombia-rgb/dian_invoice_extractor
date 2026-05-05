from __future__ import annotations

import shutil
import subprocess
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:
    import rarfile
except ImportError:  # pragma: no cover
    rarfile = None

from .utils import safe_filename_component


@dataclass
class ExtractionResult:
    archive_path: Path
    extraction_dir: Path
    xml_files: list[Path] = field(default_factory=list)
    pdf_files: list[Path] = field(default_factory=list)
    extracted_files: list[Path] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


class RarExtractor:
    def __init__(self, extracted_root: Path, logger: Any | None = None) -> None:
        self.extracted_root = extracted_root
        self.logger = logger

    def extract(self, archive_path: str | Path) -> ExtractionResult:
        archive_path = Path(archive_path)
        target_dir = self._build_target_dir(archive_path)
        target_dir.mkdir(parents=True, exist_ok=True)
        result = ExtractionResult(archive_path=archive_path, extraction_dir=target_dir)

        extracted = False
        extraction_errors: list[str] = []
        suffix = archive_path.suffix.lower()

        if suffix == ".zip":
            try:
                with zipfile.ZipFile(archive_path) as archive:
                    archive.extractall(path=target_dir)
                extracted = True
            except Exception as exc:
                extraction_errors.append(f"zipfile fallo: {exc}")
        elif rarfile is not None:
            try:
                with rarfile.RarFile(archive_path) as archive:
                    archive.extractall(path=target_dir)
                extracted = True
            except Exception as exc:  # pragma: no cover
                extraction_errors.append(f"rarfile fallo: {exc}")

        if not extracted and suffix == ".rar":
            tool_errors = self._extract_with_external_tools(archive_path, target_dir)
            extraction_errors.extend(tool_errors)
            extracted = not tool_errors

        if not extracted:
            result.errors.extend(extraction_errors or [f"No se pudo extraer el archivo {suffix or 'comprimido'}."])
            return result

        result.extracted_files = [path for path in target_dir.rglob("*") if path.is_file()]
        result.xml_files = sorted(path for path in result.extracted_files if path.suffix.lower() == ".xml")
        result.pdf_files = sorted(path for path in result.extracted_files if path.suffix.lower() == ".pdf")

        if not result.xml_files:
            result.errors.append("El archivo comprimido no contiene archivos XML.")
        return result

    def _build_target_dir(self, archive_path: Path) -> Path:
        base_name = safe_filename_component(archive_path.stem)
        candidate = self.extracted_root / base_name
        counter = 1
        while candidate.exists() and any(candidate.iterdir()):
            counter += 1
            candidate = self.extracted_root / f"{base_name}_{counter}"
        return candidate

    def _extract_with_external_tools(self, archive_path: Path, target_dir: Path) -> list[str]:
        candidates = [
            shutil.which("7z"),
            shutil.which("7z.exe"),
            shutil.which("unrar"),
            shutil.which("unrar.exe"),
            r"C:\Program Files\7-Zip\7z.exe",
            r"C:\Program Files (x86)\7-Zip\7z.exe",
        ]

        errors: list[str] = []
        for candidate in candidates:
            if not candidate:
                continue
            tool_path = Path(candidate)
            if not tool_path.exists():
                continue

            commands = []
            if tool_path.name.lower().startswith("7z"):
                commands.append([str(tool_path), "x", "-y", f"-o{target_dir}", str(archive_path)])
            else:
                commands.append([str(tool_path), "x", "-o+", str(archive_path), str(target_dir)])

            for command in commands:
                completed = subprocess.run(
                    command,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if completed.returncode == 0:
                    return []
                errors.append((completed.stderr or completed.stdout or "Error sin detalle").strip())
        if not errors:
            errors.append("No se encontro una herramienta compatible para extraer RAR (7-Zip/UnRAR).")
        return errors
