"""My Chat - desktop chat client with persistent contacts and messages."""
from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import shutil
import sqlite3
import sys
import threading
import time
import uuid
import importlib
from pathlib import Path
from typing import Any
import tkinter as tk
from tkinter import filedialog, messagebox

# Audio dependencies are loaded on first use, not during app startup.
# This materially reduces startup time for users who mostly send text messages.
np = None
sd = None

try:
    import paho.mqtt.client as mqtt
except ImportError:
    mqtt = None

SAMPLE_RATE = 16000
CHANNELS = 1
MQTT_BROKER = "broker.hivemq.com"
MQTT_PORT = 1883
MQTT_KEEPALIVE = 60
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5 MiB per attachment.
RECENT_MESSAGES_LIMIT = 100
OLDER_MESSAGES_BATCH = 100

APP_NAME = "MyChat"
LEGACY_APP_NAME = "RobloxChatHub"
if os.name == "nt":
    _base_dir = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
else:
    _base_dir = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
DATA_DIR = _base_dir / APP_NAME
ATTACHMENTS_DIR = DATA_DIR / "attachments"
CONFIG_FILE = DATA_DIR / "app_config.json"
MESSAGE_DB = DATA_DIR / "messages.db"


def _safe_filename(name: str) -> str:
    """Return a plain filename with path components and unsafe characters removed."""
    name = str(name or "attachment")
    name = name.replace("\\", "/").split("/")[-1].strip()
    name = re.sub(r"[^A-Za-z0-9._() -]", "_", name)
    name = name.strip(" .")
    return (name or "attachment")[:140]


class MyChatApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("My Chat")
        self.root.geometry("960x660")
        self.root.minsize(780, 540)
        self.root.configure(bg="#111b21")
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        saved_config = self.load_app_config()
        self.my_username = str(saved_config.get("my_username", "") or "")
        self.contacts = [str(c) for c in saved_config.get("contacts", []) if str(c).strip()]
        raw_history = saved_config.get("chat_history", {})
        self.active_friend: str | None = None
        self.is_recording = False
        self.recorded_chunks: list[Any] = []
        self.recording_thread: threading.Thread | None = None
        self.mqtt_client = None
        self.closing = False
        self.mqtt_device_id = str(saved_config.get("mqtt_device_id") or uuid.uuid4().hex)
        self.message_db: sqlite3.Connection | None = None
        self.chat_history: dict[str, list[dict[str, Any]]] = {}
        self.has_older_messages: dict[str, bool] = {}
        self._open_message_store(raw_history)

        self.build_gui()
        self.save_app_config()
        self.load_saved_profile_ui()

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------
    @staticmethod
    def _legacy_config_paths() -> list[Path]:
        candidates = [
            _base_dir / LEGACY_APP_NAME / "app_config.json",
            Path.cwd() / "app_config.json",
        ]
        try:
            candidates.append(Path(__file__).resolve().parent / "app_config.json")
        except Exception:
            pass
        if getattr(sys, "frozen", False):
            candidates.append(Path(sys.executable).resolve().parent / "app_config.json")
        unique: list[Path] = []
        seen = set()
        for candidate in candidates:
            try:
                resolved = candidate.resolve()
                if resolved != CONFIG_FILE.resolve() and resolved not in seen:
                    unique.append(resolved)
                    seen.add(resolved)
            except Exception:
                continue
        return unique

    def load_app_config(self) -> dict[str, Any]:
        """Load current settings and migrate data from the previous app folder."""
        paths = [CONFIG_FILE, *self._legacy_config_paths()]
        legacy_config = (_base_dir / LEGACY_APP_NAME / "app_config.json").resolve()
        for path in paths:
            try:
                if path.is_file():
                    with path.open("r", encoding="utf-8") as file:
                        data = json.load(file)
                    if isinstance(data, dict):
                        # Preserve locally stored attachments referenced by the old chat history.
                        if path.resolve() == legacy_config:
                            old_attachments = _base_dir / LEGACY_APP_NAME / "attachments"
                            if old_attachments.is_dir():
                                ATTACHMENTS_DIR.mkdir(parents=True, exist_ok=True)
                                shutil.copytree(old_attachments, ATTACHMENTS_DIR, dirs_exist_ok=True)
                        return data
            except (OSError, json.JSONDecodeError, UnicodeDecodeError):
                continue
        return {}

    def save_app_config(self) -> None:
        """Persist only small profile data; messages are stored incrementally in SQLite."""
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            config_data = {
                "my_username": self.my_username,
                "contacts": self.contacts,
                "mqtt_device_id": self.mqtt_device_id,
                "version": 3,
            }
            temp_file = CONFIG_FILE.with_suffix(".json.tmp")
            with temp_file.open("w", encoding="utf-8") as file:
                json.dump(config_data, file, ensure_ascii=False, separators=(",", ":"))
                file.flush()
            os.replace(temp_file, CONFIG_FILE)
        except (OSError, TypeError, ValueError) as exc:
            try:
                self.status_label.config(text=f"Save error: {exc}", fg="#ff7777")
            except Exception:
                pass

    def _open_message_store(self, legacy_history: Any) -> None:
        """Open a fast local message database and migrate history from older builds."""
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        self.message_db = sqlite3.connect(str(MESSAGE_DB), timeout=5.0)
        self.message_db.execute("PRAGMA journal_mode=WAL")
        self.message_db.execute("PRAGMA synchronous=NORMAL")
        self.message_db.execute("PRAGMA temp_store=MEMORY")
        self.message_db.execute(
            "CREATE TABLE IF NOT EXISTS messages ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "contact TEXT NOT NULL COLLATE NOCASE, "
            "message_id TEXT NOT NULL UNIQUE, "
            "payload TEXT NOT NULL)"
        )
        self.message_db.execute(
            "CREATE INDEX IF NOT EXISTS idx_messages_contact_id "
            "ON messages(contact COLLATE NOCASE, id DESC)"
        )
        existing = self.message_db.execute("SELECT 1 FROM messages LIMIT 1").fetchone()
        if existing is None and isinstance(legacy_history, dict):
            # One-time migration from the earlier JSON format. Subsequent sends only
            # insert one row instead of rewriting the complete conversation history.
            for contact, records in legacy_history.items():
                if not isinstance(contact, str) or not isinstance(records, list):
                    continue
                for old_record in records:
                    if not isinstance(old_record, dict):
                        continue
                    record = dict(old_record)
                    record.pop("_db_id", None)
                    message_id = str(record.get("message_id") or uuid.uuid4().hex)
                    record["message_id"] = message_id
                    try:
                        payload = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
                        self.message_db.execute(
                            "INSERT OR IGNORE INTO messages(contact, message_id, payload) VALUES (?, ?, ?)",
                            (contact, message_id, payload),
                        )
                    except (TypeError, ValueError, sqlite3.Error):
                        continue
            self.message_db.commit()

        # Include contacts discovered in the database (for example, if the app was
        # closed immediately after receiving a first message).
        database_contacts = [row[0] for row in self.message_db.execute(
            "SELECT DISTINCT contact FROM messages ORDER BY contact COLLATE NOCASE"
        ).fetchall()]
        for contact in database_contacts:
            if not any(existing.casefold() == contact.casefold() for existing in self.contacts):
                self.contacts.append(contact)

        self.chat_history = {}
        self.has_older_messages = {}
        for contact in self.contacts:
            rows = self.message_db.execute(
                "SELECT id, payload FROM messages WHERE contact = ? "
                "ORDER BY id DESC LIMIT ?",
                (contact, RECENT_MESSAGES_LIMIT + 1),
            ).fetchall()
            self.has_older_messages[contact] = len(rows) > RECENT_MESSAGES_LIMIT
            records = []
            for row_id, payload in reversed(rows[:RECENT_MESSAGES_LIMIT]):
                try:
                    record = json.loads(payload)
                    if isinstance(record, dict):
                        record["_db_id"] = row_id
                        records.append(record)
                except (json.JSONDecodeError, TypeError):
                    continue
            self.chat_history[contact] = records

    def _message_exists(self, message_id: str) -> bool:
        if not message_id or self.message_db is None:
            return False
        row = self.message_db.execute(
            "SELECT 1 FROM messages WHERE message_id = ? LIMIT 1", (str(message_id),)
        ).fetchone()
        return row is not None

    def _persist_message(self, contact: str, record: dict[str, Any]) -> bool:
        """Append one message in O(1) time without serializing all prior messages."""
        if self.message_db is None:
            return False
        stored_record = dict(record)
        stored_record.pop("_db_id", None)
        message_id = str(stored_record.get("message_id") or uuid.uuid4().hex)
        stored_record["message_id"] = message_id
        try:
            payload = json.dumps(stored_record, ensure_ascii=False, separators=(",", ":"))
            cursor = self.message_db.execute(
                "INSERT OR IGNORE INTO messages(contact, message_id, payload) VALUES (?, ?, ?)",
                (contact, message_id, payload),
            )
            if cursor.rowcount == 0:
                return False
            self.message_db.commit()
            record["message_id"] = message_id
            record["_db_id"] = cursor.lastrowid
            cache = self.chat_history.setdefault(contact, [])
            cache.append(record)
            if len(cache) > RECENT_MESSAGES_LIMIT:
                del cache[:-RECENT_MESSAGES_LIMIT]
                self.has_older_messages[contact] = True
            return True
        except (sqlite3.Error, TypeError, ValueError) as exc:
            try:
                self.status_label.config(text=f"Message save failed: {exc}", fg="#ff7777")
            except Exception:
                pass
            return False

    def load_older_messages(self) -> None:
        """Load the next older page without rendering the entire chat at once."""
        if not self.active_friend or self.message_db is None:
            return
        cache = self.chat_history.setdefault(self.active_friend, [])
        oldest_id = cache[0].get("_db_id") if cache else None
        if not oldest_id:
            self.load_older_btn.pack_forget()
            return
        rows = self.message_db.execute(
            "SELECT id, payload FROM messages WHERE contact = ? AND id < ? "
            "ORDER BY id DESC LIMIT ?",
            (self.active_friend, oldest_id, OLDER_MESSAGES_BATCH + 1),
        ).fetchall()
        self.has_older_messages[self.active_friend] = len(rows) > OLDER_MESSAGES_BATCH
        older = []
        for row_id, payload in reversed(rows[:OLDER_MESSAGES_BATCH]):
            try:
                record = json.loads(payload)
                if isinstance(record, dict):
                    record["_db_id"] = row_id
                    older.append(record)
            except (json.JSONDecodeError, TypeError):
                continue
        if older:
            cache[:0] = older
        self.refresh_chat_display(scroll_to_bottom=False)

    @staticmethod
    def _ensure_audio_modules() -> bool:
        """Load optional audio libraries only when a voice feature is actually used."""
        global np, sd
        try:
            if np is None:
                np = importlib.import_module("numpy")
            if sd is None:
                sd = importlib.import_module("sounddevice")
            return True
        except ImportError:
            return False

    def _store_attachment(self, raw_data: bytes, filename: str) -> str:
        ATTACHMENTS_DIR.mkdir(parents=True, exist_ok=True)
        attachment_name = f"{uuid.uuid4().hex}_{_safe_filename(filename)}"
        destination = ATTACHMENTS_DIR / attachment_name
        with destination.open("wb") as file:
            file.write(raw_data)
        return attachment_name

    def _attachment_path(self, stored_name: str) -> Path | None:
        if not stored_name:
            return None
        # Only allow files located directly inside this app's attachment directory.
        safe_name = os.path.basename(str(stored_name).replace("\\", "/"))
        path = ATTACHMENTS_DIR / safe_name
        try:
            if path.resolve().parent == ATTACHMENTS_DIR.resolve() and path.is_file():
                return path
        except OSError:
            return None
        return None

    # ------------------------------------------------------------------
    # User interface
    # ------------------------------------------------------------------
    def build_gui(self) -> None:
        self.header = tk.Frame(self.root, bg="#202c33", height=58)
        self.header.pack(fill="x", side="top")
        self.header.pack_propagate(False)

        tk.Label(
            self.header, text="Your Username:", fg="#ffffff", bg="#202c33",
            font=("Helvetica", 10),
        ).pack(side="left", padx=(14, 6))
        self.user_entry = tk.Entry(
            self.header, bg="#2a3942", fg="#ffffff", insertbackground="white",
            bd=0, width=18, font=("Helvetica", 10),
        )
        self.user_entry.pack(side="left", padx=5, pady=10, ipady=5)
        self.profile_btn = tk.Button(
            self.header, text="Set & Go Online", bg="#00a884", fg="white", bd=0,
            font=("Helvetica", 9, "bold"), command=self.set_profile,
            activebackground="#008f70", activeforeground="white", padx=12,
        )
        self.profile_btn.pack(side="left", padx=6)
        self.status_label = tk.Label(
            self.header, text="Offline", fg="#aebac1", bg="#202c33",
            font=("Helvetica", 9),
        )
        self.status_label.pack(side="right", padx=14)

        main_split = tk.Frame(self.root, bg="#111b21")
        main_split.pack(fill="both", expand=True)

        sidebar = tk.Frame(main_split, bg="#202c33", width=255)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        add_contact_row = tk.Frame(sidebar, bg="#202c33")
        add_contact_row.pack(fill="x", padx=10, pady=(14, 10))
        self.new_contact_entry = tk.Entry(
            add_contact_row, bg="#2a3942", fg="white", insertbackground="white",
            bd=0, font=("Helvetica", 10),
        )
        self.new_contact_entry.pack(side="left", fill="x", expand=True, ipady=7, padx=(0, 6))
        self.new_contact_entry.bind("<Return>", lambda _event: self.add_contact())
        tk.Button(
            add_contact_row, text="Add", bg="#00a884", fg="white", bd=0,
            font=("Helvetica", 9, "bold"), command=self.add_contact, padx=12,
        ).pack(side="right", ipady=4)

        tk.Label(
            sidebar, text="CHATS", fg="#8696a0", bg="#202c33",
            font=("Helvetica", 9, "bold"), anchor="w",
        ).pack(fill="x", padx=12, pady=(5, 8))
        self.contacts_list = tk.Listbox(
            sidebar, bg="#202c33", fg="#e9edef", selectbackground="#2a3942",
            selectforeground="white", bd=0, highlightthickness=0,
            font=("Helvetica", 10), activestyle="none",
        )
        self.contacts_list.pack(fill="both", expand=True, padx=5, pady=(0, 8))
        self.contacts_list.bind("<<ListboxSelect>>", self.on_contact_selected)
        for contact in self.contacts:
            self.contacts_list.insert(tk.END, contact)

        chat_panel = tk.Frame(main_split, bg="#0b141a")
        chat_panel.pack(side="right", fill="both", expand=True)
        self.chat_title = tk.Label(
            chat_panel, text="Select a friend to begin chatting", fg="#e9edef",
            bg="#202c33", font=("Helvetica", 12, "bold"), anchor="w", padx=16,
        )
        self.chat_title.pack(fill="x", side="top", ipady=14)
        self.load_older_btn = tk.Button(
            chat_panel, text="Load older messages", bg="#263740", fg="#cfe3e8",
            bd=0, font=("Helvetica", 9), command=self.load_older_messages, padx=8, pady=5,
        )

        display_frame = tk.Frame(chat_panel, bg="#0b141a")
        display_frame.pack(fill="both", expand=True, padx=12, pady=10)
        scrollbar = tk.Scrollbar(display_frame)
        scrollbar.pack(side="right", fill="y")
        self.chat_display = tk.Text(
            display_frame, bg="#0b141a", fg="#e9edef", bd=0,
            highlightthickness=0, font=("Helvetica", 10), state="disabled",
            wrap="word", yscrollcommand=scrollbar.set, padx=8, pady=8,
        )
        self.chat_display.pack(side="left", fill="both", expand=True)
        scrollbar.config(command=self.chat_display.yview)

        input_bar = tk.Frame(chat_panel, bg="#202c33")
        input_bar.pack(fill="x", side="bottom", padx=10, pady=(0, 10))
        self.msg_entry = tk.Entry(
            input_bar, bg="#2a3942", fg="white", insertbackground="white",
            bd=0, font=("Helvetica", 11),
        )
        self.msg_entry.pack(side="left", fill="x", expand=True, padx=(0, 7), ipady=10)
        self.msg_entry.bind("<Return>", lambda _event: self.send_text_message())
        tk.Button(
            input_bar, text="Send", bg="#00a884", fg="white", bd=0,
            font=("Helvetica", 10, "bold"), width=7,
            command=self.send_text_message,
        ).pack(side="left", padx=(0, 6), ipady=8)
        tk.Button(
            input_bar, text="📎 Add File", bg="#3b4a54", fg="white", bd=0,
            font=("Helvetica", 9, "bold"), command=self.add_file,
            padx=10,
        ).pack(side="left", padx=(0, 6), ipady=8)
        self.voice_btn = tk.Button(
            input_bar, text="🎤 Hold to Rec", bg="#3b4a54", fg="white", bd=0,
            font=("Helvetica", 9, "bold"), width=12,
        )
        self.voice_btn.pack(side="left", ipady=8)
        self.voice_btn.bind("<ButtonPress-1>", self.start_voice_recording)
        self.voice_btn.bind("<ButtonRelease-1>", self.stop_voice_recording)

    def set_profile(self) -> None:
        username = self.user_entry.get().strip()
        if not username:
            messagebox.showwarning("Warning", "Please input your username to go online!")
            return
        self.my_username = username
        self.user_entry.config(state="disabled")
        self.profile_btn.config(text="Online", state="disabled")
        self.save_app_config()
        self.status_label.config(text=f"Profile active as: {username}", fg="#00d9a5")
        self.connect_to_mqtt()

    def add_contact(self) -> None:
        contact = self.new_contact_entry.get().strip()
        if not contact:
            return
        if not self.sanitize_username(contact):
            messagebox.showwarning("Invalid contact", "Please enter a valid contact username.")
            return
        if self.my_username and contact.casefold() == self.my_username.casefold():
            messagebox.showwarning("Invalid contact", "You cannot add yourself as a contact.")
            return
        if any(existing.casefold() == contact.casefold() for existing in self.contacts):
            self.new_contact_entry.delete(0, tk.END)
            return
        self.contacts.append(contact)
        self.contacts_list.insert(tk.END, contact)
        self.chat_history.setdefault(contact, [])
        self.new_contact_entry.delete(0, tk.END)
        self.save_app_config()

    def on_contact_selected(self, _event: Any = None) -> None:
        selection = self.contacts_list.curselection()
        if not selection:
            return
        self.active_friend = self.contacts_list.get(selection[0])
        self.chat_title.config(text=f"Chatting with: {self.active_friend}")
        self.chat_history.setdefault(self.active_friend, [])
        self.refresh_chat_display()

    # ------------------------------------------------------------------
    # MQTT messaging
    # ------------------------------------------------------------------
    @staticmethod
    def sanitize_username(username: str) -> str:
        sanitized = re.sub(r"[^a-zA-Z0-9]+", "_", str(username).strip().lower()).strip("_")
        return sanitized or "guest"

    def build_inbox_topic(self, username: str) -> str:
        return f"roblox_chat_hub/{self.sanitize_username(username)}/inbox"

    def connect_to_mqtt(self) -> None:
        if not self.my_username:
            return
        if mqtt is None:
            messagebox.showwarning("MQTT Error", "The paho-mqtt package is not installed.")
            return
        if self.mqtt_client is not None:
            try:
                if self.mqtt_client.is_connected():
                    return
            except Exception:
                pass
        client_id = (
            f"roblox_chat_hub_{self.sanitize_username(self.my_username)}_"
            f"{self.mqtt_device_id[:12]}"
        )
        try:
            self.mqtt_client = mqtt.Client(
                callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
                client_id=client_id,
                clean_session=False,
                protocol=mqtt.MQTTv311,
            )
            self.mqtt_client.on_connect = self.on_mqtt_connect
            self.mqtt_client.on_connect_fail = self.on_mqtt_connect_fail
            self.mqtt_client.on_message = self.on_mqtt_message
            # connect_async avoids freezing the Tk event loop during DNS/network waits.
            self.mqtt_client.connect_async(MQTT_BROKER, MQTT_PORT, MQTT_KEEPALIVE)
            self.mqtt_client.loop_start()
            self.status_label.config(text="Connecting…", fg="#f0c674")
        except Exception as exc:
            self.status_label.config(text="Offline", fg="#ff7777")
            messagebox.showwarning("MQTT Error", f"Unable to connect to MQTT broker: {exc}")

    def on_mqtt_connect(self, client, userdata, flags, reason_code, properties=None) -> None:
        try:
            successful = int(reason_code) == 0
        except (TypeError, ValueError):
            successful = not bool(getattr(reason_code, "is_failure", False))
        if not successful:
            self.root.after(0, lambda: self.status_label.config(text=f"Connection failed ({reason_code})", fg="#ff7777"))
            return
        result, _mid = client.subscribe(self.build_inbox_topic(self.my_username), qos=1)
        if result == mqtt.MQTT_ERR_SUCCESS:
            self.root.after(0, lambda: self.status_label.config(text="Connected", fg="#00d9a5"))
        else:
            self.root.after(0, lambda: self.status_label.config(text="Subscribe failed", fg="#ff7777"))

    def on_mqtt_connect_fail(self, client, userdata) -> None:
        if self.closing:
            return
        try:
            self.root.after(0, lambda: self.status_label.config(
                text="Network unavailable; retrying…", fg="#f0c674"
            ))
        except Exception:
            pass

    def on_mqtt_message(self, client, userdata, message) -> None:
        try:
            payload = json.loads(message.payload.decode("utf-8", errors="replace"))
            if not isinstance(payload, dict):
                return
            self.root.after(0, self.handle_incoming_message, payload)
        except (json.JSONDecodeError, UnicodeDecodeError, RuntimeError):
            return
        except Exception:
            return

    def handle_incoming_message(self, data: dict[str, Any]) -> None:
        sender = str(data.get("sender", "")).strip()
        msg_type = str(data.get("type", "text"))
        if not sender or (self.my_username and sender.casefold() == self.my_username.casefold()):
            return
        existing_contact = next(
            (existing for existing in self.contacts if existing.casefold() == sender.casefold()),
            None,
        )
        if existing_contact is None:
            self.contacts.append(sender)
            self.contacts_list.insert(tk.END, sender)
            contact_key = sender
        else:
            contact_key = existing_contact
        self.chat_history.setdefault(contact_key, [])
        message_id = str(data.get("message_id") or "")
        if message_id and self._message_exists(message_id):
            return  # QoS 1 may redeliver a packet after reconnect; don't show it twice.
        record: dict[str, Any] = {
            "sender": sender,
            "type": msg_type,
            "time": time.strftime("%H:%M"),
        }
        if message_id:
            record["message_id"] = str(message_id)
        if msg_type == "file":
            try:
                encoded = data.get("content", "")
                if not isinstance(encoded, str):
                    raise ValueError("Invalid file payload")
                raw_data = base64.b64decode(encoded, validate=True)
                if len(raw_data) > MAX_FILE_SIZE:
                    raise ValueError("Attachment exceeds the size limit")
                declared_size = data.get("size")
                if declared_size is not None and int(declared_size) != len(raw_data):
                    raise ValueError("Attachment size check failed")
                filename = _safe_filename(data.get("filename", "attachment"))
                record.update({
                    "filename": filename,
                    "mime_type": str(data.get("mime_type") or mimetypes.guess_type(filename)[0] or "application/octet-stream"),
                    "size": len(raw_data),
                    "attachment_file": self._store_attachment(raw_data, filename),
                })
            except Exception as exc:
                messagebox.showwarning("File attachment", f"Could not receive file from {sender}: {exc}")
                return
        else:
            record["content"] = data.get("content", data.get("text", ""))
        if not self._persist_message(contact_key, record):
            return
        if existing_contact is None:
            self.save_app_config()
        if self.active_friend and self.active_friend.casefold() == contact_key.casefold():
            self.refresh_chat_display()

    def publish_mqtt(self, data: dict[str, Any]) -> bool:
        if self.mqtt_client is None or not self.mqtt_client.is_connected():
            messagebox.showwarning(
                "MQTT Error",
                "You are not connected to the chat broker. Please reconnect and try again.",
            )
            self.connect_to_mqtt()
            return False
        try:
            topic = self.build_inbox_topic(self.active_friend or "")
            info = self.mqtt_client.publish(topic, json.dumps(data, ensure_ascii=False), qos=1)
            if info.rc != mqtt.MQTT_ERR_SUCCESS:
                messagebox.showwarning("MQTT Error", "The message could not be queued for delivery.")
                return False
            return True
        except Exception as exc:
            messagebox.showwarning("MQTT Error", f"Unable to send message: {exc}")
            return False

    # ------------------------------------------------------------------
    # Text and file messages
    # ------------------------------------------------------------------
    def append_message_record(self, sender: str, msg_type: str, content: str, extra: dict[str, Any] | None = None) -> None:
        if not self.active_friend:
            return
        record: dict[str, Any] = {
            "sender": sender,
            "type": msg_type,
            "content": content,
            "time": time.strftime("%H:%M"),
        }
        if extra:
            record.update(extra)
        self._persist_message(self.active_friend, record)

    def send_text_message(self) -> None:
        if not self.my_username or not self.active_friend:
            messagebox.showwarning("Warning", "Set your username and choose a friend before sending a chat message.")
            return
        text = self.msg_entry.get().strip()
        if not text:
            return
        message_id = uuid.uuid4().hex
        data = {"sender": self.my_username, "type": "text", "content": text, "message_id": message_id}
        if self.publish_mqtt(data):
            self.append_message_record(self.my_username, "text", text, {"message_id": message_id})
            self.msg_entry.delete(0, tk.END)
            self.refresh_chat_display()

    def add_file(self) -> None:
        if not self.my_username or not self.active_friend:
            messagebox.showwarning("Warning", "Set your username and choose a friend before sending a file.")
            return
        selected = filedialog.askopenfilename(title="Choose a file to send")
        if not selected:
            return
        try:
            path = Path(selected)
            size = path.stat().st_size
            if size > MAX_FILE_SIZE:
                messagebox.showwarning(
                    "File too large",
                    f"Please choose a file smaller than 5 MiB. This file is {size / (1024 * 1024):.1f} MiB.",
                )
                return
            raw_data = path.read_bytes()
            filename = _safe_filename(path.name)
            attachment_file = self._store_attachment(raw_data, filename)
            mime_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
            data = {
                "sender": self.my_username,
                "type": "file",
                "filename": filename,
                "mime_type": mime_type,
                "size": len(raw_data),
                "content": base64.b64encode(raw_data).decode("ascii"),
                "message_id": uuid.uuid4().hex,
            }
            if not self.publish_mqtt(data):
                try:
                    (ATTACHMENTS_DIR / attachment_file).unlink(missing_ok=True)
                except OSError:
                    pass
                return
            self.append_message_record(
                self.my_username,
                "file",
                "",
                {
                    "filename": filename,
                    "mime_type": mime_type,
                    "size": len(raw_data),
                    "attachment_file": attachment_file,
                    "message_id": data["message_id"],
                },
            )
            self.refresh_chat_display()
        except OSError as exc:
            messagebox.showwarning("File attachment", f"Could not open this file: {exc}")

    def export_attachment(self, attachment_file: str, filename: str) -> None:
        source = self._attachment_path(attachment_file)
        if source is None:
            messagebox.showwarning("File unavailable", "This attachment is no longer available on this device.")
            return
        destination = filedialog.asksaveasfilename(
            title="Save attachment",
            initialfile=_safe_filename(filename),
            defaultextension=Path(filename).suffix,
        )
        if not destination:
            return
        try:
            shutil.copy2(source, destination)
        except OSError as exc:
            messagebox.showwarning("Save failed", f"Could not save the attachment: {exc}")

    # ------------------------------------------------------------------
    # Voice notes
    # ------------------------------------------------------------------
    def audio_rec_callback(self, indata, frames, time_info, status) -> None:
        if self.is_recording:
            self.recorded_chunks.append(indata.copy())

    def start_voice_recording(self, _event=None) -> None:
        if not self._ensure_audio_modules():
            messagebox.showwarning("Voice notes", "Voice notes need the optional audio packages. Rebuild or reinstall My Chat with audio support.")
            return
        if not self.my_username or not self.active_friend:
            messagebox.showwarning("Voice notes", "Set your username and choose a friend before recording.")
            return
        if self.is_recording:
            return
        self.is_recording = True
        self.recorded_chunks = []
        self.voice_btn.config(text="🔴 RECORDING…", bg="#ea0038")

        def rec_worker() -> None:
            try:
                with sd.InputStream(
                    samplerate=SAMPLE_RATE,
                    channels=CHANNELS,
                    dtype="float32",
                    callback=self.audio_rec_callback,
                ):
                    while self.is_recording and not self.closing:
                        time.sleep(0.08)
            except Exception as exc:
                self.is_recording = False
                if not self.closing:
                    try:
                        self.root.after(0, self._voice_recording_error, str(exc))
                    except Exception:
                        pass

        self.recording_thread = threading.Thread(target=rec_worker, daemon=True)
        self.recording_thread.start()

    def _voice_recording_error(self, error: str) -> None:
        self.voice_btn.config(text="🎤 Hold to Rec", bg="#3b4a54")
        messagebox.showwarning("Recording error", f"Unable to record audio: {error}")

    def stop_voice_recording(self, _event=None) -> None:
        if not self.is_recording:
            return
        self.is_recording = False
        self.voice_btn.config(text="🎤 Hold to Rec", bg="#3b4a54")
        if self.recording_thread and self.recording_thread.is_alive():
            self.recording_thread.join(timeout=1.0)
        if not self.recorded_chunks or np is None:
            return
        try:
            audio_data = np.concatenate(self.recorded_chunks, axis=0)
            voice_data = audio_data.astype(np.float32, copy=False).tobytes().hex()
            message_id = uuid.uuid4().hex
            data = {
                "sender": self.my_username,
                "type": "voice",
                "content": voice_data,
                "message_id": message_id,
            }
            if self.publish_mqtt(data):
                self.append_message_record(self.my_username, "voice", voice_data, {"message_id": message_id})
                self.refresh_chat_display()
        except Exception as exc:
            messagebox.showwarning("Voice note", f"Unable to process the recording: {exc}")
        finally:
            self.recorded_chunks = []

    def play_voice_note(self, voice_data: str) -> None:
        if not self._ensure_audio_modules():
            messagebox.showwarning("Voice notes", "Voice notes need the optional audio packages. Rebuild or reinstall My Chat with audio support.")
            return

        def play_worker() -> None:
            try:
                audio_array = np.frombuffer(bytes.fromhex(voice_data), dtype=np.float32)
                if audio_array.size:
                    sd.play(audio_array, SAMPLE_RATE)
                    sd.wait()
            except Exception as exc:
                try:
                    self.root.after(0, lambda: messagebox.showwarning("Voice note", f"Unable to play voice note: {exc}"))
                except Exception:
                    pass

        threading.Thread(target=play_worker, daemon=True).start()

    # ------------------------------------------------------------------
    # Conversation rendering and shutdown
    # ------------------------------------------------------------------
    def refresh_chat_display(self, scroll_to_bottom: bool = True) -> None:
        self.chat_display.config(state="normal")
        self.chat_display.delete("1.0", tk.END)
        if not self.active_friend:
            self.load_older_btn.pack_forget()
            self.chat_display.config(state="disabled")
            return
        if self.has_older_messages.get(self.active_friend, False):
            self.load_older_btn.pack(fill="x", padx=12, pady=(6, 0), before=self.chat_display.master)
        else:
            self.load_older_btn.pack_forget()
        for message in self.chat_history.get(self.active_friend, []):
            sender = str(message.get("sender", "Unknown"))
            display_sender = "You" if sender.casefold() == self.my_username.casefold() else sender
            timestamp = str(message.get("time", ""))
            prefix = f"[{timestamp}] {display_sender}: " if timestamp else f"{display_sender}: "
            msg_type = message.get("type", "text")
            if msg_type == "voice":
                self.chat_display.insert(tk.END, prefix + "Voice message  ")
                voice_data = str(message.get("content", ""))
                button = tk.Button(
                    self.chat_display, text="▶ Play Voice Note", bg="#2a3942", fg="#00d9a5",
                    bd=0, padx=8, command=lambda content=voice_data: self.play_voice_note(content),
                )
                self.chat_display.window_create(tk.END, window=button)
                self.chat_display.insert(tk.END, "\n\n")
            elif msg_type == "file":
                filename = _safe_filename(message.get("filename", "attachment"))
                size = int(message.get("size", 0) or 0)
                size_text = f" ({size / 1024:.1f} KB)" if size >= 1024 else f" ({size} bytes)"
                self.chat_display.insert(tk.END, prefix + f"📎 {filename}{size_text}  ")
                attachment_file = str(message.get("attachment_file", ""))
                button = tk.Button(
                    self.chat_display, text="Save File", bg="#2a3942", fg="#00d9a5",
                    bd=0, padx=8,
                    command=lambda stored=attachment_file, name=filename: self.export_attachment(stored, name),
                )
                self.chat_display.window_create(tk.END, window=button)
                self.chat_display.insert(tk.END, "\n\n")
            else:
                content = str(message.get("content", ""))
                self.chat_display.insert(tk.END, prefix + content + "\n\n")
        if scroll_to_bottom:
            self.chat_display.see(tk.END)
        self.chat_display.config(state="disabled")

    def load_saved_profile_ui(self) -> None:
        if self.my_username:
            self.user_entry.insert(0, self.my_username)
            self.user_entry.config(state="disabled")
            self.profile_btn.config(text="Online", state="disabled")
            self.status_label.config(text=f"Profile active as: {self.my_username}", fg="#00d9a5")
            self.connect_to_mqtt()

    def on_close(self) -> None:
        if self.closing:
            return
        self.closing = True
        self.is_recording = False
        # Conversation rows are already committed to SQLite; only the profile needs saving.
        self.save_app_config()
        if self.mqtt_client is not None:
            try:
                self.mqtt_client.disconnect()
                self.mqtt_client.loop_stop()
            except Exception:
                pass
            self.mqtt_client = None
        if self.message_db is not None:
            try:
                self.message_db.commit()
                self.message_db.close()
            except sqlite3.Error:
                pass
            self.message_db = None
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    root.title("My Chat")
    try:
        resource_base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
        root.iconbitmap(str(resource_base / "my_chat.ico"))
    except Exception:
        pass
    MyChatApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
