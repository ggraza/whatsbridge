# Copyright (c) 2026, G2Virtu.com and contributors
# For license information, please see license.txt

"""Client for the Zender 5 REST API (``/api/v1``)."""

import json
import mimetypes
import os
import re
from urllib.parse import unquote, urlsplit
from uuid import uuid4

import frappe
import requests
from frappe import _
from requests.utils import requote_uri

API_PREFIX = "/api/v1"
TIMEOUT = 60

# Zender message status -> WhatsBridge Message Log status.
# The API answers 202 as soon as a message is queued, before it is delivered.
LOG_STATUS = {
    "pending": "Queued",
    "queued": "Queued",
    "scheduled": "Queued",
    "sent": "Sent",
    "delivered": "Sent",
    "read": "Sent",
}


class ZenderError(Exception):
    """A request Zender refused, or that could not be made at all."""

    def __init__(self, message, response_text="", status_code=None):
        super().__init__(message)
        self.response_text = response_text
        self.status_code = status_code


class ZenderClient:
    def __init__(self, base_url, token, account=None, default_country_code=None):
        base_url = (base_url or "").strip().rstrip("/").removesuffix(API_PREFIX)
        token = (token or "").strip()

        if not base_url or not token:
            raise ZenderError(_("Please set the URL and Token in WhatsBridge Settings."))

        self.base_url = base_url + API_PREFIX
        self.token = token
        self.account = account
        self.default_country_code = default_country_code

    @classmethod
    def from_settings(cls, settings=None, account=None):
        settings = settings or frappe.get_single("WhatsBridge Settings")
        return cls(
            settings.message_url,
            settings.token,
            account=account or settings.account,
            default_country_code=settings.get("default_country_code"),
        )

    def get_accounts(self):
        """Return every linked WhatsApp account."""
        return self._get_all("/whatsapp/accounts")

    def get_groups(self):
        """Return every WhatsApp group known to the selected account."""
        return self._get_all(f"/whatsapp/accounts/{parse_account_id(self.account)}/groups")

    def _get_all(self, path):
        """Return the records of every page, following cursor pagination."""
        records = []
        cursor = None

        while True:
            params = {"limit": 100}
            if cursor:
                params["cursor"] = cursor
            page = self._request("GET", path, params=params)
            records += page.get("data") or []

            next_cursor = (page.get("meta") or {}).get("next_cursor")
            if not next_cursor or next_cursor == cursor:
                return records
            cursor = next_cursor

    def get_account(self, account):
        return self._request("GET", f"/whatsapp/accounts/{parse_account_id(account)}")["data"]

    def send(self, recipient, message_type, **content):
        """Queue a WhatsApp message and return the message Zender created.

        ``recipient`` is a phone number, a group JID (``...@g.us``) or a channel
        JID (``...@newsletter``). ``message_type`` is text, media, location or
        contact, and ``content`` holds the other body fields of
        ``POST /messages/whatsapp`` (body, media_url, location, contact,
        send_at, reference, fallback, ...).
        """
        return self._send(
            get_target(recipient, self.default_country_code), message_type, content
        )

    def upload_media(self, filename, content):
        """Upload a file and return the media_path to send it with."""
        mime_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        result = self._request(
            "POST", "/whatsapp/media", files={"file": (filename, content, mime_type)}
        )
        return result["media_path"]

    def get_message(self, message_id):
        """Return a sent message with its current status. Needs wa.read."""
        return self._request("GET", f"/messages/{int(message_id)}")["data"]

    def send_status(self, message_type, **content):
        """Post to the Status of the selected account."""
        return self._send({"status": True}, message_type, content)

    def _send(self, target, message_type, content):
        payload = {
            **target,
            "wa_account_id": parse_account_id(self.account),
            "type": message_type,
            **{key: value for key, value in content.items() if value is not None},
        }
        result = self._request(
            "POST",
            "/messages/whatsapp",
            json=payload,
            headers={"Idempotency-Key": str(uuid4())},
        )
        return result.get("data") or {}

    def _request(self, method, path, headers=None, **kwargs):
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/json",
            **(headers or {}),
        }

        # Retrying once is safe: a repeated send carries the same Idempotency-Key.
        for attempt in range(2):
            try:
                response = requests.request(
                    method, self.base_url + path, headers=headers, timeout=TIMEOUT, **kwargs
                )
                break
            except (requests.ConnectionError, requests.Timeout) as e:
                if attempt:
                    raise ZenderError(_("Could not reach {0}: {1}").format(self.base_url, e)) from e
            except requests.RequestException as e:
                raise ZenderError(_("Invalid request to {0}: {1}").format(self.base_url, e)) from e

        try:
            result = response.json()
        except ValueError:
            result = None

        if not response.ok:
            raise ZenderError(get_error_message(response.status_code, result), response.text, response.status_code)

        if not isinstance(result, dict):
            raise ZenderError(
                _("{0} did not return a valid API response. Please check the URL.").format(self.base_url),
                response.text,
            )

        return result


def deliver(settings, recipient, message, document_url=None):
    """Send a text, or a document with a caption, and return the status and
    response to store in WhatsBridge Message Log. Never raises."""
    try:
        client = ZenderClient.from_settings(settings)

        if document_url:
            # Uploaded when possible, so that Zender need not reach this site
            file = get_local_file(document_url)
            if file:
                media = {"media_path": client.upload_media(*file)}
            else:
                media = {"media_url": to_https(document_url)}
            result = client.send(recipient, "media", body=message or None, **media)
        else:
            result = client.send(recipient, "text", body=message)

        return get_log_status(result), json.dumps(result, indent=2)

    except ZenderError as e:
        return "Failed", f"{e}\n\n{e.response_text}".strip()

    except Exception:
        traceback = frappe.get_traceback()
        frappe.log_error(traceback, "WhatsBridge Message Error")
        return "Failed", traceback


def get_local_file(document_url):
    """Return the name and content of a file stored on this site, or None."""
    file_url = unquote(urlsplit(document_url).path)
    name = frappe.db.get_value("File", {"file_url": file_url})
    if not name:
        return None

    path = frappe.get_doc("File", name).get_full_path()
    if not os.path.isfile(path):
        return None

    with open(path, "rb") as f:
        return os.path.basename(file_url), f.read()


def to_https(url):
    """Zender only fetches media over HTTPS, while get_url() can return
    http:// in background jobs when host_name is not configured."""
    if url.startswith("http://"):
        url = "https://" + url[len("http://"):]
    return requote_uri(url)


def get_error_message(status_code, result):
    error = result.get("error") if isinstance(result, dict) else None

    if isinstance(error, dict):
        message = error.get("message") or error.get("code") or ""
        details = error.get("details")
        fields = details.get("fields") if isinstance(details, dict) else None
        if isinstance(fields, dict):
            for errors in fields.values():
                message += " " + (" ".join(map(str, errors)) if isinstance(errors, list) else str(errors))
    else:
        message = (result.get("message") if isinstance(result, dict) else None) or _("Request failed")

    if status_code == 401:
        message += " " + _("Please check the API key in WhatsBridge Settings.")

    return f"{message.strip()} (HTTP {status_code})"


def get_log_status(message):
    return LOG_STATUS.get(message.get("status"), "Failed")


def parse_account_id(account):
    """Zender 5 identifies accounts by number; Zender 3 used a long unique string."""
    account = str(account or "").strip()

    if not (account.isascii() and account.isdigit()):
        raise ZenderError(
            _("Please open WhatsBridge Settings, click Get WhatsApp Accounts and select the account again.")
        )

    return int(account)


def get_target(recipient, default_country_code=None):
    recipient = str(recipient or "").strip()

    if recipient.endswith("@g.us"):
        return {"group": recipient}
    if recipient.endswith("@newsletter"):
        return {"channel": recipient}

    return {"to": to_e164(recipient, default_country_code)}


def split_recipients(recipient):
    """Split a field holding several phone numbers, such as
    "03126955598 - 03214441022", into one entry per number.

    The value is returned whole unless every part is long enough to be a full
    number, so that shorthand like "03001234567 / 68" is refused, not guessed.
    """
    recipient = str(recipient or "").strip()

    # Up to 15 digits is a single number, and group IDs contain a hyphen
    if "@" in recipient or count_digits(recipient) <= 15:
        return [recipient]

    parts = []
    for part in re.split(r"[,;/|&\n]+|\s+-+\s+", recipient):
        if count_digits(part) > 15:
            parts += re.split(r"[\s\-]+", part.strip())
        else:
            parts.append(part)

    parts = list(dict.fromkeys(part.strip() for part in parts if part.strip()))

    if all(count_digits(part) >= 10 for part in parts):
        return parts
    return [recipient]


def count_digits(value):
    return len(re.sub(r"\D", "", value))


def to_e164(phone, default_country_code=None):
    """Convert a stored phone number to E.164, which the API requires.

    Raises rather than guessing when the country cannot be known, so that a
    message never goes to a stranger in another country.
    """
    country_code = re.sub(r"\D", "", str(default_country_code or "")).lstrip("0")
    number = re.sub(r"[\s\-().]", "", str(phone or ""))

    if number.startswith("00"):
        number = "+" + number[2:]
    elif number.startswith("0") and country_code:
        number = f"+{country_code}{number[1:]}"
    elif number and not number.startswith(("+", "0")):
        if country_code and not (number.startswith(country_code) and len(number) > 10):
            number = f"+{country_code}{number}"
        elif len(number) > 10:
            number = f"+{number}"

    if not re.fullmatch(r"\+[1-9][0-9]{6,14}", number):
        raise ZenderError(
            _(
                "{0} is not an international phone number. Use the format +923001234567, "
                "or set the Default Country Code in WhatsBridge Settings."
            ).format(phone)
        )

    return number
