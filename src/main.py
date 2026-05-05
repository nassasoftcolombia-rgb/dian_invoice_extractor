from __future__ import annotations

import argparse
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import ensure_directories, load_config
from .duplicate_checker import DuplicateChecker, DuplicateDecision
from .email_reader import DownloadedAttachment, EmailReader
from .logger import setup_logger
from .output_writer import OutputDuplicateError, OutputWriter
from .rar_extractor import RarExtractor
from .storage import Storage
from .supabase_writer import SupabaseSyncError, SupabaseWriter
from .utils import choose_best_pdf, current_timestamp, list_archive_files
from .xml_parser import parse_invoice_xml


@dataclass
class RarSource:
    archive_path: Path
    message_id: str = ""
    remitente: str = ""
    asunto: str = ""
    filename: str = ""
    cleanup_archive: bool = True


@dataclass
class CycleSummary:
    archivos_comprimidos_procesados: int = 0
    xml_encontrados: int = 0
    nuevas: int = 0
    duplicadas: int = 0
    errores: int = 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Extractor de facturas DIAN desde correo y archivos comprimidos.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--once", action="store_true", help="Ejecuta una sola revision de correo.")
    mode.add_argument("--watch", action="store_true", help="Ejecuta monitoreo continuo.")
    mode.add_argument("--local-folder", type=str, help="Procesa archivos .rar y .zip desde una carpeta local.")
    mode.add_argument(
        "--rebuild-db-from-csv",
        action="store_true",
        help="Reconstruye SQLite a partir de facturas_consolidadas.csv.",
    )
    parser.add_argument("--interval", type=int, default=None, help="Intervalo entre ciclos en segundos.")
    parser.add_argument("--env-file", type=str, default=None, help="Ruta opcional a un archivo .env.")
    return parser


def process_sources(
    sources: list[RarSource],
    *,
    storage: Storage,
    checker: DuplicateChecker,
    writer: OutputWriter,
    extractor: RarExtractor,
    supabase_writer: SupabaseWriter,
    logger: Any,
) -> tuple[CycleSummary, dict[str, str]]:
    summary = CycleSummary()
    message_statuses: dict[str, str] = {}

    for source in sources:
        summary.archivos_comprimidos_procesados += 1
        if source.message_id:
            message_statuses.setdefault(source.message_id, "processed")
        extraction = None
        try:
            try:
                extraction = extractor.extract(source.archive_path)
                logger.info("Archivo comprimido extraido: %s", source.archive_path)
            except Exception as exc:  # pragma: no cover
                logger.exception("Error de extraccion al procesar %s", source.archive_path)
                writer.copy_error_artifacts([source.archive_path])
                summary.errores += 1
                if source.message_id:
                    message_statuses[source.message_id] = "error"
                continue

            if extraction.errors:
                for error in extraction.errors:
                    logger.error("Error de extraccion: %s | archivo=%s", error, source.archive_path)
                writer.copy_error_artifacts([source.archive_path])
                if not extraction.xml_files:
                    summary.errores += 1
                    if source.message_id:
                        message_statuses[source.message_id] = "error"
                    continue

            summary.xml_encontrados += len(extraction.xml_files)

            for xml_path in extraction.xml_files:
                primary_pdf, backup_pdfs = choose_best_pdf(xml_path, extraction.pdf_files)
                related_pdfs = [pdf for pdf in [primary_pdf, *backup_pdfs] if pdf]

                try:
                    invoice_data = parse_invoice_xml(str(xml_path))
                    invoice_data["archivo_xml"] = xml_path.name
                    invoice_data["archivo_pdf"] = primary_pdf.name if primary_pdf else ""
                    invoice_data["message_id"] = source.message_id
                except Exception as exc:
                    logger.exception("Error parseando XML %s", xml_path)
                    writer.copy_error_artifacts([source.archive_path, xml_path, *related_pdfs])
                    summary.errores += 1
                    if source.message_id:
                        message_statuses[source.message_id] = "error"
                    continue

                planned_paths = writer.planned_paths(invoice_data, xml_path, related_pdfs)

                csv_duplicate = writer.check_csv_duplicate(invoice_data)
                if csv_duplicate:
                    decision = DuplicateDecision(True, csv_duplicate[0], csv_duplicate[1])
                    checker.register_duplicate_event(
                        invoice_data,
                        decision=decision,
                        message_id=source.message_id,
                        remitente=source.remitente,
                        asunto=source.asunto,
                        filename=source.filename or source.archive_path.name,
                    )
                    logger.info(checker.duplicate_log_message(decision))
                    summary.duplicadas += 1
                    continue

                decision = checker.reserve_invoice(invoice_data, planned_paths)
                if decision.is_duplicate:
                    checker.register_duplicate_event(
                        invoice_data,
                        decision=decision,
                        message_id=source.message_id,
                        remitente=source.remitente,
                        asunto=source.asunto,
                        filename=source.filename or source.archive_path.name,
                    )
                    logger.info(checker.duplicate_log_message(decision))
                    summary.duplicadas += 1
                    continue

                try:
                    final_paths = writer.write_outputs(invoice_data, xml_path, related_pdfs, planned_paths)
                    if supabase_writer.enabled:
                        supabase_writer.sync_invoice(invoice_data, final_paths)
                    if not storage.register_invoice(invoice_data, final_paths):
                        raise OutputDuplicateError("HASH_XML", invoice_data.get("hash_xml", ""))
                    writer.append_csv(invoice_data, final_paths)
                    logger.info(
                        "Factura nueva registrada: %s CUFE %s",
                        invoice_data.get("numero_factura_completo", ""),
                        invoice_data.get("cufe") or invoice_data.get("hash_xml", ""),
                    )
                    summary.nuevas += 1
                except SupabaseSyncError:
                    storage.discard_invoice_reservation(invoice_data)
                    logger.exception(
                        "La factura %s no se pudo sincronizar con Supabase y se reintentara en el siguiente ciclo.",
                        invoice_data.get("numero_factura_completo", ""),
                    )
                    summary.errores += 1
                except OutputDuplicateError as exc:
                    storage.discard_invoice_reservation(invoice_data)
                    duplicate_decision = DuplicateDecision(True, exc.reason, exc.value)
                    checker.register_duplicate_event(
                        invoice_data,
                        decision=duplicate_decision,
                        message_id=source.message_id,
                        remitente=source.remitente,
                        asunto=source.asunto,
                        filename=source.filename or source.archive_path.name,
                    )
                    logger.info(checker.duplicate_log_message(duplicate_decision))
                    summary.duplicadas += 1
                except Exception as exc:
                    storage.discard_invoice_reservation(invoice_data)
                    logger.exception("Error escribiendo salidas para XML %s", xml_path)
                    writer.copy_error_artifacts([source.archive_path, xml_path, *related_pdfs])
                    summary.errores += 1
                    if source.message_id:
                        message_statuses[source.message_id] = "error"
        finally:
            if extraction is not None:
                writer.cleanup_temporary_artifacts(
                    source.archive_path,
                    extraction.extraction_dir,
                    cleanup_archive=source.cleanup_archive,
                )

    logger.info(
        "Resumen ciclo: nuevas=%s duplicadas=%s errores=%s",
        summary.nuevas,
        summary.duplicadas,
        summary.errores,
    )
    return summary, message_statuses


def process_local_folder(
    folder: Path,
    *,
    storage: Storage,
    checker: DuplicateChecker,
    writer: OutputWriter,
    extractor: RarExtractor,
    supabase_writer: SupabaseWriter,
    logger: Any,
) -> CycleSummary:
    sources = [RarSource(archive_path=path, filename=path.name, cleanup_archive=False) for path in list_archive_files(folder)]
    summary, _ = process_sources(
        sources,
        storage=storage,
        checker=checker,
        writer=writer,
        extractor=extractor,
        supabase_writer=supabase_writer,
        logger=logger,
    )
    return summary


def process_email_cycle(
    *,
    config: Any,
    storage: Storage,
    checker: DuplicateChecker,
    writer: OutputWriter,
    extractor: RarExtractor,
    supabase_writer: SupabaseWriter,
    logger: Any,
) -> CycleSummary:
    logger.info("Iniciando revision de correo")
    reader = EmailReader(config, storage, logger=logger)
    attachments = reader.fetch_archive_attachments()
    logger.info("Correos/adjuntos comprimidos descargados: %s", len(attachments))
    sources = [
        RarSource(
            archive_path=item.filepath,
            message_id=item.message_id,
            remitente=item.remitente,
            asunto=item.asunto,
            filename=item.filename,
        )
        for item in attachments
    ]
    summary, message_statuses = process_sources(
        sources,
        storage=storage,
        checker=checker,
        writer=writer,
        extractor=extractor,
        supabase_writer=supabase_writer,
        logger=logger,
    )
    for message_id, status in message_statuses.items():
        storage.set_email_message_status(
            message_id,
            "PROCESSED" if status == "processed" else "ERROR",
            "" if status == "processed" else "Se presentaron errores durante el procesamiento del correo.",
        )
    reader.apply_post_actions(message_statuses)
    return summary


def run_once(args: argparse.Namespace) -> int:
    config = load_config(args.env_file)
    ensure_directories(config)
    logger = setup_logger(config.paths.log_dir)
    storage = Storage(config.paths.database_path, logger=logger)
    storage.init_db()
    checker = DuplicateChecker(storage, logger=logger)
    writer = OutputWriter(config.paths, logger=logger)
    extractor = RarExtractor(config.paths.extracted_dir, logger=logger)
    supabase_writer = SupabaseWriter(config.supabase, logger=logger)

    if args.rebuild_db_from_csv:
        inserted = storage.rebuild_db_from_csv(config.paths.csv_path)
        logger.info("Reconstruccion desde CSV completada. Registros agregados: %s", inserted)
        return 0

    if args.local_folder:
        folder = Path(args.local_folder)
        logger.info("Modo usado: local-folder")
        process_local_folder(
            folder,
            storage=storage,
            checker=checker,
            writer=writer,
            extractor=extractor,
            supabase_writer=supabase_writer,
            logger=logger,
        )
        return 0

    logger.info("Modo usado: %s", "watch" if args.watch else "once")
    process_email_cycle(
        config=config,
        storage=storage,
        checker=checker,
        writer=writer,
        extractor=extractor,
        supabase_writer=supabase_writer,
        logger=logger,
    )
    return 0


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if not args.watch:
        return run_once(args)

    config = load_config(args.env_file)
    ensure_directories(config)
    logger = setup_logger(config.paths.log_dir)
    storage = Storage(config.paths.database_path, logger=logger)
    storage.init_db()
    checker = DuplicateChecker(storage, logger=logger)
    writer = OutputWriter(config.paths, logger=logger)
    extractor = RarExtractor(config.paths.extracted_dir, logger=logger)
    supabase_writer = SupabaseWriter(config.supabase, logger=logger)

    interval = args.interval or config.runtime.watch_interval_seconds
    logger.info("Modo usado: watch")

    try:
        while True:
            logger.info("Inicio de ciclo de monitoreo")
            process_email_cycle(
                config=config,
                storage=storage,
                checker=checker,
                writer=writer,
                extractor=extractor,
                supabase_writer=supabase_writer,
                logger=logger,
            )
            next_run = time.time() + interval
            logger.info(
                "Proxima revision programada para: %s",
                time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(next_run)),
            )
            time.sleep(interval)
    except KeyboardInterrupt:
        logger.info("Monitoreo detenido manualmente.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
