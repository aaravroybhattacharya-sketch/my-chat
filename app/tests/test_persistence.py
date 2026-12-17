"""Focused tests for contact/message persistence and legacy migration."""
from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

# Stub the MQTT dependency when tests are run without network packages installed.
if importlib.util.find_spec("paho") is None:
    paho = types.ModuleType("paho")
    paho.__path__ = []
    paho_mqtt = types.ModuleType("paho.mqtt")
    paho_mqtt.__path__ = []
    paho_client = types.ModuleType("paho.mqtt.client")
    paho.mqtt = paho_mqtt
    paho_mqtt.client = paho_client
    sys.modules.update({
        "paho": paho,
        "paho.mqtt": paho_mqtt,
        "paho.mqtt.client": paho_client,
    })

APP_DIR = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("my_chat_under_test", APP_DIR / "my_chat.py")
my_chat = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = my_chat
assert spec.loader is not None
spec.loader.exec_module(my_chat)


def make_store(monkeypatch, tmp_path: Path, contacts: list[str]):
    data_dir = tmp_path / "MyChat"
    monkeypatch.setattr(my_chat, "DATA_DIR", data_dir)
    monkeypatch.setattr(my_chat, "MESSAGE_DB", data_dir / "messages.db")
    monkeypatch.setattr(my_chat, "ATTACHMENTS_DIR", data_dir / "attachments")
    app = my_chat.MyChatApp.__new__(my_chat.MyChatApp)
    app.contacts = contacts[:]
    app.chat_history = {}
    app.has_older_messages = {}
    app.message_db = None
    app.status_label = None
    return app


def test_legacy_history_migrates_and_new_messages_survive_reopen(monkeypatch, tmp_path):
    app = make_store(monkeypatch, tmp_path, ["Alex"])
    legacy = {
        "Alex": [
            {"sender": "Alex", "type": "text", "content": "Old message", "time": "10:00"}
        ]
    }
    app._open_message_store(legacy)
    assert app.chat_history["Alex"][0]["content"] == "Old message"

    new_record = {"sender": "Me", "type": "text", "content": "New message"}
    assert app._persist_message("Alex", new_record) is True
    assert app._persist_message("Alex", new_record) is False  # duplicate ID is ignored
    app.message_db.close()

    reopened = make_store(monkeypatch, tmp_path, [])
    reopened._open_message_store({})
    assert "Alex" in reopened.contacts
    assert [m["content"] for m in reopened.chat_history["Alex"]] == [
        "Old message", "New message"
    ]
    reopened.message_db.close()


def test_contact_with_no_messages_is_kept_in_profile_list(monkeypatch, tmp_path):
    app = make_store(monkeypatch, tmp_path, ["Jordan"])
    app._open_message_store({})
    assert app.contacts == ["Jordan"]
    assert app.chat_history["Jordan"] == []
    app.message_db.close()
