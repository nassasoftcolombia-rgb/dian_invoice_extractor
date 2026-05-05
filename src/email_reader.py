from __future__ import annotations

import email
import hashlib
import imaplib
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.header import decode_header
from email.message import Message
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

from .storage import Storage
from .utils import current_timestamp, safe_filename_component, sha256_for_file


@dataclass
class DownloadedAttachment:
    uid: str
    message_id: str
    fecha_correo: str
    remitente: str
    asunto: str
    filename: str
    filepath: Path
    sha256: str


class EmailReader:
    def __init__(self, config: Any, storage: Storage, logger: Any | None = None) -> None:
        self.config = config
        self.storage = storage
        self.logger = logger
        self._uid_by_message_id: dict[str, str] = {}

    def fetch_archive_attachments(self) -> list[DownloadedAttachment]:
        attachments: list[DownloadedAttachment] = []
        with self._connect() as client:
            client.select(self.config.email.folder, readonly=False)
            uids = self._search_candidate_uids(client)
            for uid in uids:
                result = self._process_message(client, uid)
                attachments.extend(result)
        return attachments

    def apply_post_actions(self, message_statuses: dict[str, str]) -> None:
        if self.config.email.safe_mode:
            return
        if not self.config.email.mark_as_seen and not self.config.email.move_processed:
            return

        with self._connect() as client:
            client.select(self.config.email.folder, readonly=False)
            for message_id, status in message_statuses.items():
                uid = self._uid_by_message_id.get(message_id)
                if not uid:
                    continue

                if status == "processed" and self.config.email.mark_as_seen:
                    client.store(uid, "+FLAGS", "\\Seen")

                if status == "processed" and self.config.email.move_processed:
                    self._move_message(client, uid, self.config.email.processed_folder)

                if status == "error" and self.config.email.error_folder:
                    self._move_message(client, uid, self.config.email.error_folder)

            client.expunge()

    def _connect(self) -> imaplib.IMAP4_SSL:
        client = imaplib.IMAP4_SSL(self.config.email.host, self.config.email.port)
        client.login(self.config.email.user, self.config.email.password)
        return client

    def _search_candidate_uids(self, client: imaplib.IMAP4_SSL) -> list[str]:
        since_date = (datetime.now() - timedelta(days=self.config.email.lookback_days)).strftime("%d-%b-%Y")
        status_unseen, unseen_data = client.search(None, "UNSEEN", "SINCE", since_date)
        status_recent, recent_data = client.search(None, "SINCE", since_date)

        uid_values: list[str] = []
        if status_unseen == "OK":
            uid_values.extend(unseen_data[0].decode().split())
        if status_recent == "OK":
            uid_values.extend(recent_data[0].decode().split())

        seen: set[str] = set()
        ordered: list[str] = []
        for uid in uid_values:
            if uid and uid not in seen:
                seen.add(uid)
                ordered.append(uid)
        return ordered

    def _process_message(self, client: imaplib.IMAP4_SSL, uid: str) -> list[DownloadedAttachment]:
        attachments: list[DownloadedAttachment] = []
        status, payload = client.fetch(uid, "(RFC822)")
        if status != "OK" or not payload:
            return attachments

        raw_message = payload[0][1]
        message = email.message_from_bytes(raw_message)
        message_id = (message.get("Message-ID") or f"<uid-{uid}>").strip()
        remitente = self._decode_header_value(message.get("From", ""))
        asunto = self._decode_header_value(message.get("Subject", ""))
        fecha_correo = self._parse_email_date(message)
        self._uid_by_message_id[message_id] = uid

        if self._is_filtered_out(remitente, asunto):
            self.storage.register_email_message(
                message_id=message_id,
                fecha_correo=fecha_correo,
                remitente=remitente,
                asunto=asunto,
                tiene_adjuntos=False,
                estado="FILTERED_OUT",
            )
            return attachments

        existing = self.storage.get_email_message(message_id)
        if existing and existing["estado"] == "PROCESSED":
            return attachments

        archive_parts = [part for part in message.walk() if self._is_supported_archive_attachment(part)]
        self.storage.register_email_message(
            message_id=message_id,
            fecha_correo=fecha_correo,
            remitente=remitente,
            asunto=asunto,
            tiene_adjuntos=bool(archive_parts),
            estado="DOWNLOADING" if archive_parts else "NO_SUPPORTED_ATTACHMENTS",
        )

        for part in archive_parts:
            filename = self._decode_header_value(part.get_filename() or "adjunto.bin")
            filepath = self._build_download_path(filename, message_id)
            payload_bytes = part.get_payload(decode=True) or b""
            filepath.write_bytes(payload_bytes)
            sha256 = sha256_for_file(filepath)
            self.storage.register_email_attachment(
                message_id=message_id,
                filename=filename,
                filepath=str(filepath),
                sha256=sha256,
                estado="DOWNLOADED",
            )
            attachments.append(
                DownloadedAttachment(
                    uid=uid,
                    message_id=message_id,
                    fecha_correo=fecha_correo,
                    remitente=remitente,
                    asunto=asunto,
                    filename=filename,
                    filepath=filepath,
                    sha256=sha256,
                )
            )

        return attachments

    def _decode_header_value(self, value: str) -> str:
        decoded_parts = decode_header(value)
        chunks: list[str] = []
        for chunk, encoding in decoded_parts:
            if isinstance(chunk, bytes):
                chunks.append(chunk.decode(encoding or "utf-8", errors="replace"))
            else:
                chunks.append(chunk)
        return "".join(chunks).strip()

    def _parse_email_date(self, message: Message) -> str:
        raw_date = message.get("Date")
        if not raw_date:
            return current_timestamp()
        try:
            return parsedate_to_datetime(raw_date).replace(microsecond=0).isoformat(sep=" ")
        except Exception:
            return current_timestamp()

    def _is_filtered_out(self, remitente: str, asunto: str) -> bool:
        from_filter = (self.config.email.from_filter or "").lower()
        subject_filter = (self.config.email.subject_filter or "").lower()
        if from_filter and from_filter not in remitente.lower():
            return True
        if subject_filter and subject_filter not in asunto.lower():
            return True
        return False

    def _is_supported_archive_attachment(self, part: Message) -> bool:
        if part.get_content_maintype() == "multipart":
            return False
        filename = part.get_filename()
        if not filename:
            return False
        decoded = self._decode_header_value(filename)
        return Path(decoded).suffix.lower() in {".rar", ".zip"}

    def _build_download_path(self, filename: str, message_id: str) -> Path:
        message_hash = hashlib.sha256(message_id.encode("utf-8")).hexdigest()[:10]
        safe_name = safe_filename_component(Path(filename).stem)
        suffix = Path(filename).suffix.lower() or ".bin"
        filepath = self.config.paths.download_dir / f"{message_hash}_{safe_name}{suffix}"
        counter = 1
        while filepath.exists():
            counter += 1
            filepath = self.config.paths.download_dir / f"{message_hash}_{safe_name}_{counter}{suffix}"
        return filepath

    def _move_message(self, client: imaplib.IMAP4_SSL, uid: str, folder_name: str) -> None:
        folder_name = folder_name.strip()
        if not folder_name:
            return
        client.create(folder_name)
        copy_status, _ = client.copy(uid, folder_name)
        if copy_status == "OK":
            client.store(uid, "+FLAGS", "\\Deleted")
