import frappe
from frappe import _
#from frappe.email.doctype.notification.notification import Notification, get_context, json
#from frappe.core.doctype.role.role import get_info_based_on_role, get_user_info
import json
from frappe.utils import now
from frappe.utils import now_datetime
from requests.utils import requote_uri

# to send Whatsapp Message and document using zender
from frappe.email.doctype.notification.notification import (
    Notification,
    json as notification_json
)
from frappe.core.doctype.role.role import (
    get_info_based_on_role,
    get_user_info
)
from frappe.utils.jinja import validate_template

from whatsbridge.zender import ZenderClient, ZenderError, get_log_status


class WhatsBridgeNotificationMixin:
    """WhatsBridge behaviour for the Notification doctype.

    On Frappe v16+ this mixin is applied with the ``extend_doctype_class``
    hook, so the core Notification class (and its upstream fixes) stays in
    place. On older versions it is combined with Notification in
    ``G2VirtuNotification`` below and applied via ``override_doctype_class``.
    """

    def validate(self):
        super().validate()

        if self.channel == "WhatsBridge" and self.message:
            # Reject unsafe / invalid Jinja before it can ever be rendered
            validate_template(self.message)

    def render_whatsapp_message(self, context):
        """Render the Notification message for WhatsApp.

        Security review (frappe-ssti): ``self.message`` is the template of a
        Notification document, which only System Managers can create/edit.
        It is validated with ``validate_template`` on save and rendered with
        Frappe's sandboxed Jinja environment - the same way core Notification
        renders email/SMS messages.
        """
        return frappe.render_template(self.message, context)  # nosemgrep

    def get_settings(self):
        return frappe.get_single("WhatsBridge Settings")

    def create_pdf_file(self, doc):
        """Generate PDF and return public URL"""

        pdf_content = frappe.get_print(
            doc.doctype,
            doc.name,
            self.print_format,
            as_pdf=True
        )

        filename = f"{doc.name}_{now_datetime().strftime('%Y%m%d_%H%M%S')}.pdf"

        file_doc = frappe.get_doc({
            "doctype": "File",
#            "file_name": f"{doc.name}.pdf",
            "file_name": filename,
            "content": pdf_content,
            "is_private": 0,
            "attached_to_doctype": doc.doctype,
            "attached_to_name": doc.name
        })

        file_doc.insert(ignore_permissions=True)
        frappe.msgprint(file_doc.file_name)
        frappe.msgprint(file_doc.file_url)

        return frappe.utils.get_url(file_doc.file_url)

    def create_log(
        self,
        doc,
        recipient,
        status,
        message_type,
        message="",
        response="",
        document_url=None,
        document_type=None,
        account=None
    ):

        try:
            frappe.get_doc({
                "doctype": "WhatsBridge Message Log",
                "account": account,
                "recipient": recipient,
                "reference_doctype": doc.doctype,
                "reference_name": doc.name,
                "status": status,
                "message_type": message_type,
                "sent_on": now(),
                "message": message,
                "document_url": document_url,
                "document_type": document_type,
                "response": response
            }).insert(ignore_permissions=True)

        except Exception:
            frappe.log_error(
                frappe.get_traceback(),
                "WhatsBridge Log Creation Error"
            )

    def send_whatsapp_without_pdf(self, doc, context):

        self.send_to_recipients(doc, context, "text")

    def send_whatsapp_with_pdf(self, doc, context):

        # Zender only fetches media over HTTPS, while get_url() can return
        # http:// in background jobs when host_name is not configured.
        document_url = requote_uri(self.create_pdf_file(doc))
        if document_url.startswith("http://"):
            document_url = "https://" + document_url[len("http://"):]

        self.send_to_recipients(doc, context, "document", document_url)

    def send_to_recipients(self, doc, context, message_type, document_url=None):

        settings = self.get_settings()
        message = self.render_whatsapp_message(context)

        log = {
            "doc": doc,
            "message_type": message_type,
            "message": message,
            "document_url": document_url,
            "document_type": "pdf" if document_url else None,
            "account": settings.account
        }

        for recipient in self.get_receiver_list(doc, context):

            try:

                client = ZenderClient.from_settings(settings)

                if document_url:
                    result = client.send(
                        recipient,
                        "media",
                        media_url=document_url,
                        body=message or None
                    )
                else:
                    result = client.send(recipient, "text", body=message)

                status = get_log_status(result)
                response = json.dumps(result, indent=2)

            except ZenderError as e:

                status = "Failed"
                response = f"{e}\n\n{e.response_text}".strip()

            except Exception:

                status = "Failed"
                response = frappe.get_traceback()
                frappe.log_error(response, "WhatsBridge Message Error")

            self.create_log(
                recipient=recipient,
                status=status,
                response=response,
                **log
            )

    def send(self, doc):

        # Process only when enabled = 0
        if not self.enabled:
            return

        context = {
            "doc": doc,
            "alert": self,
            "comments": None
        }

        if doc.get("_comments"):
            context["comments"] = notification_json.loads(
                doc.get("_comments")
            )

        if self.is_standard:
            self.load_standard_properties(context)

        try:

            if self.channel == "WhatsBridge":

                if self.attach_print or self.print_format:

                    frappe.enqueue(
                        method=self.send_whatsapp_with_pdf,
                        queue="short",
                        timeout=300,
                        doc=doc,
                        context=context
                    )

                else:

                    frappe.enqueue(
                        method=self.send_whatsapp_without_pdf,
                        queue="short",
                        timeout=300,
                        doc=doc,
                        context=context
                    )

        except Exception:

            frappe.log_error(
                frappe.get_traceback(),
                "WhatsBridge Notification Error"
            )

        super().send(doc)

    def get_receiver_list(self, doc, context):
        """Return recipients from Notification"""

        receiver_list = []

        for recipient in self.recipients:

            if recipient.condition:
                if not frappe.safe_eval(
                    recipient.condition,
                    None,
                    context
                ):
                    continue

            if recipient.receiver_by_document_field:

                fields = recipient.receiver_by_document_field.split(",")

                if len(fields) > 1:

                    child_field = fields[0]
                    child_table = fields[1]

                    for row in doc.get(child_table):
                        phone = row.get(child_field)

                        if phone:
                            receiver_list.append(phone)

            if recipient.receiver_by_document_field == "owner":

                receiver_list += get_user_info(
                    [dict(user_name=doc.owner)],
                    "mobile_no"
                )

            elif recipient.receiver_by_document_field:

                phone = doc.get(
                    recipient.receiver_by_document_field
                )

                if phone:
                    receiver_list.append(phone)

            if recipient.receiver_by_role:

                receiver_list += get_info_based_on_role(
                    recipient.receiver_by_role,
                    "mobile_no"
                )

        receiver_list = list(set(receiver_list))

        return [
            d for d in receiver_list
            if d
        ]


class G2VirtuNotification(WhatsBridgeNotificationMixin, Notification):
    """Full class override used only on Frappe < v16 (see hooks.py)."""

    pass
