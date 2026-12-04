# backend/omnichannel.py
import json
import re
import uuid
from datetime import datetime
from backend.database import db_connection
from backend.self_learning import self_learning_engine


VALID_CHANNELS = {"web_widget", "whatsapp", "email", "sms", "instagram", "slack", "mobile_sdk", "api"}


class OmnichannelEngine:
    """
    Unified Omnichannel Gateway, Cross-Channel Identity Stitching & Outbound Delivery Engine.
    Connects Web Widget, WhatsApp Business, Support Email, SMS/Twilio, Instagram DM, and Slack
    directly into the foundational Arch Agentic Proactive Harness.
    """

    def _gen_id(self, prefix: str) -> str:
        return f"{prefix}-{uuid.uuid4().hex[:6].upper()}"

    def _normalize_phone(self, raw: str) -> str:
        if not raw:
            return ""
        digits = re.sub(r"[^\d+]", "", str(raw).strip())
        return digits if len(re.sub(r"\D", "", digits)) >= 7 else ""

    def _normalize_email(self, raw: str) -> str:
        if not raw:
            return ""
        m = re.search(r"[\w\.-]+@[\w\.-]+\.\w+", str(raw).strip())
        return m.group(0).lower() if m else ""

    # ------------------------------------------------------------------
    # Channel Connectors Registry
    # ------------------------------------------------------------------
    def list_connectors(self) -> list:
        with db_connection() as conn:
            rows = conn.execute("SELECT * FROM channel_connectors ORDER BY channel ASC").fetchall()
        result = []
        for r in rows:
            d = dict(r)
            try:
                d["config"] = json.loads(d.get("config_json") or "{}")
            except Exception:
                d["config"] = {}
            result.append(d)
        # Keep preferred presentation order
        order = ["web_widget", "whatsapp", "email", "sms", "instagram", "slack"]
        result.sort(key=lambda x: order.index(x["channel"]) if x["channel"] in order else 99)
        return result

    def get_connector(self, channel: str):
        with db_connection() as conn:
            row = conn.execute("SELECT * FROM channel_connectors WHERE channel = ?", (channel,)).fetchone()
        if not row:
            return None
        d = dict(row)
        try:
            d["config"] = json.loads(d.get("config_json") or "{}")
        except Exception:
            d["config"] = {}
        return d

    def update_connector(self, channel: str, updates: dict) -> dict:
        with db_connection(commit=True) as conn:
            existing = conn.execute("SELECT * FROM channel_connectors WHERE channel = ?", (channel,)).fetchone()
            if not existing:
                return {"success": False, "error": f"Channel connector '{channel}' not found."}

            fields = []
            values = []
            if "enabled" in updates and updates["enabled"] is not None:
                fields.append("enabled = ?")
                values.append(1 if updates["enabled"] else 0)
            if "sender_address" in updates and updates["sender_address"] is not None:
                fields.append("sender_address = ?")
                values.append(str(updates["sender_address"]).strip())
            if "verify_token" in updates and updates["verify_token"] is not None:
                fields.append("verify_token = ?")
                values.append(str(updates["verify_token"]).strip())
            if "provider" in updates and updates["provider"] is not None:
                fields.append("provider = ?")
                values.append(str(updates["provider"]).strip())
            if "config" in updates and isinstance(updates["config"], dict):
                merged = json.loads(existing["config_json"] or "{}")
                merged.update(updates["config"])
                fields.append("config_json = ?")
                values.append(json.dumps(merged))

            if fields:
                values.append(channel)
                conn.execute(
                    f"UPDATE channel_connectors SET {', '.join(fields)}, updated_at = CURRENT_TIMESTAMP WHERE channel = ?",
                    tuple(values),
                )
        return {"success": True, "connector": self.get_connector(channel)}

    # ------------------------------------------------------------------
    # Cross-Channel Identity Stitching (Unified Customer 360)
    # ------------------------------------------------------------------
    def resolve_or_create_customer(
        self,
        channel: str,
        external_handle: str,
        name: str = None,
        email: str = None,
        phone: str = None,
    ) -> dict:
        """
        Resolves any channel handle (WhatsApp phone, email address, IG username, Slack user ID,
        SMS number, web session) into ONE unified customer profile, stitching identities across channels.
        """
        clean_channel = (channel or "web_widget").strip().lower()
        handle = (external_handle or "").strip()
        norm_email = self._normalize_email(email or (handle if "@" in handle else ""))
        norm_phone = self._normalize_phone(phone or (handle if clean_channel in ("whatsapp", "sms") else ""))

        if not handle:
            handle = norm_email or norm_phone or f"anon-{uuid.uuid4().hex[:6]}"

        customer = None
        stitched_new_channel = False

        with db_connection(commit=True) as conn:
            cursor = conn.cursor()

            # 1. Exact channel + handle lookup
            ident = cursor.execute(
                "SELECT customer_id FROM channel_identities WHERE channel = ? AND LOWER(external_handle) = LOWER(?)",
                (clean_channel, handle),
            ).fetchone()
            if ident:
                row = cursor.execute("SELECT * FROM customers WHERE id = ?", (ident["customer_id"],)).fetchone()
                if row:
                    customer = dict(row)

            # 2. Cross-channel match by email
            if not customer and norm_email:
                row = cursor.execute(
                    "SELECT * FROM customers WHERE LOWER(primary_email) = LOWER(?)",
                    (norm_email,),
                ).fetchone()
                if row:
                    customer = dict(row)
                    stitched_new_channel = True

            # 3. Cross-channel match by phone
            if not customer and norm_phone:
                row = cursor.execute(
                    "SELECT * FROM customers WHERE primary_phone = ?",
                    (norm_phone,),
                ).fetchone()
                if row:
                    customer = dict(row)
                    stitched_new_channel = True

            # 4. Create new unified customer if none found
            if not customer:
                cust_id = self._gen_id("CUST")
                display_name = (name or "").strip() or (norm_email.split("@")[0].replace(".", " ").title() if norm_email else handle)
                cursor.execute(
                    """
                    INSERT INTO customers (
                        id, primary_name, primary_email, primary_phone, preferred_channel,
                        tags_json, total_conversations, last_seen_channel
                    ) VALUES (?, ?, ?, ?, ?, '[]', 0, ?)
                    """,
                    (cust_id, display_name, norm_email, norm_phone, clean_channel, clean_channel),
                )
                customer = dict(cursor.execute("SELECT * FROM customers WHERE id = ?", (cust_id,)).fetchone())
                stitched_new_channel = True
            else:
                # Enrich missing profile fields & update last_seen_channel
                upd_email = customer.get("primary_email") or norm_email
                upd_phone = customer.get("primary_phone") or norm_phone
                upd_name = customer.get("primary_name")
                if name and (not upd_name or upd_name.startswith("Guest") or upd_name == handle):
                    upd_name = name.strip()
                cursor.execute(
                    """
                    UPDATE customers
                    SET primary_name = ?, primary_email = ?, primary_phone = ?,
                        last_seen_channel = ?, last_seen_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (upd_name, upd_email, upd_phone, clean_channel, customer["id"]),
                )
                customer = dict(cursor.execute("SELECT * FROM customers WHERE id = ?", (customer["id"],)).fetchone())

            # Link channel identity (idempotent)
            cursor.execute(
                """
                INSERT OR IGNORE INTO channel_identities (customer_id, channel, external_handle, verified)
                VALUES (?, ?, ?, 1)
                """,
                (customer["id"], clean_channel, handle),
            )
            # Also link email identity if supplied alongside another channel
            if norm_email and clean_channel != "email":
                cursor.execute(
                    """
                    INSERT OR IGNORE INTO channel_identities (customer_id, channel, external_handle, verified)
                    VALUES (?, 'email', ?, 1)
                    """,
                    (customer["id"], norm_email),
                )

            linked_rows = cursor.execute(
                "SELECT channel, external_handle FROM channel_identities WHERE customer_id = ? ORDER BY created_at ASC",
                (customer["id"],),
            ).fetchall()
            linked_identities = [dict(r) for r in linked_rows]

        customer["identities"] = linked_identities
        customer["cross_channel_linked"] = len({i["channel"] for i in linked_identities}) > 1

        if stitched_new_channel and customer["cross_channel_linked"]:
            channels_str = ", ".join(sorted({i["channel"] for i in linked_identities}))
            self_learning_engine.store_memory(
                scope="customer",
                subject_key=customer.get("primary_email") or customer["id"],
                content=f"Omnichannel customer {customer['primary_name']} is unified across channels: {channels_str}.",
                confidence=0.94,
            )

        return customer

    # ------------------------------------------------------------------
    # Channel-Native Outbound Formatting & Dispatch
    # ------------------------------------------------------------------
    def format_for_channel(self, channel: str, content: str, recipient_handle: str = "", subject: str = None, sender_address: str = "") -> dict:
        ch = (channel or "web_widget").strip().lower()
        text = (content or "").strip()

        if ch == "whatsapp":
            wa_text = re.sub(r"\*\*(.+?)\*\*", r"*\1*", text)
            return {
                "formatted_text": wa_text,
                "payload": {
                    "messaging_product": "whatsapp",
                    "to": recipient_handle,
                    "type": "text",
                    "text": {"preview_url": False, "body": wa_text},
                },
            }

        if ch == "email":
            subj = subject or "Re: Your Arch Support Inquiry"
            plain = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
            plain_with_sig = f"{plain}\n\n— Archie · Arch Agent Support Concierge"
            html_body = "<p>" + plain.replace("\n\n", "</p><p>").replace("\n", "<br/>") + "</p>"
            return {
                "formatted_text": plain_with_sig,
                "payload": {
                    "from": sender_address or "support@archai.io",
                    "to": recipient_handle,
                    "subject": subj,
                    "text": plain_with_sig,
                    "html": html_body,
                },
            }

        if ch == "sms":
            sms_text = re.sub(r"[*_`#]", "", text)
            sms_text = re.sub(r"\s+", " ", sms_text).strip()
            if len(sms_text) > 300:
                sms_text = sms_text[:297].rstrip() + "..."
            return {
                "formatted_text": sms_text,
                "payload": {
                    "From": sender_address or "+1-415-555-0199",
                    "To": recipient_handle,
                    "Body": sms_text,
                },
            }

        if ch == "instagram":
            ig_text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
            return {
                "formatted_text": ig_text,
                "payload": {
                    "recipient": {"id": recipient_handle},
                    "message": {"text": ig_text[:1000]},
                },
            }

        if ch == "slack":
            sl_text = re.sub(r"\*\*(.+?)\*\*", r"*\1*", text)
            return {
                "formatted_text": sl_text,
                "payload": {
                    "channel": recipient_handle or sender_address or "#arch-vip-support",
                    "text": sl_text,
                    "mrkdwn": True,
                },
            }

        return {
            "formatted_text": text,
            "payload": {"channel": ch, "to": recipient_handle, "body": text},
        }

    def dispatch_outbound(
        self,
        channel: str,
        recipient_handle: str,
        content: str,
        conversation_id: str = None,
        customer_id: str = None,
        subject: str = None,
    ) -> dict:
        ch = (channel or "web_widget").strip().lower()
        if ch == "in_chat":
            ch = "web_widget"
        elif ch == "email_log":
            ch = "email"
        elif ch == "sms_log":
            ch = "sms"

        connector = self.get_connector(ch)
        sender_addr = connector.get("sender_address", "") if connector else ""
        formatted = self.format_for_channel(ch, content, recipient_handle=recipient_handle, subject=subject, sender_address=sender_addr)

        delivery_id = self._gen_id("DLV")
        provider = connector.get("provider", "arch_native") if connector else "arch_native"
        provider_resp = f"200 OK ({provider} transport accepted)"

        with db_connection(commit=True) as conn:
            conn.execute(
                """
                INSERT INTO channel_deliveries (
                    id, channel, conversation_id, customer_id, recipient_handle,
                    subject, content, formatted_payload_json, status, provider_response
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'delivered', ?)
                """,
                (
                    delivery_id,
                    ch,
                    conversation_id,
                    customer_id,
                    recipient_handle or "web-session",
                    subject or "",
                    formatted["formatted_text"],
                    json.dumps(formatted["payload"]),
                    provider_resp,
                ),
            )
            if connector:
                conn.execute(
                    "UPDATE channel_connectors SET outbound_count = outbound_count + 1, last_event_at = CURRENT_TIMESTAMP WHERE channel = ?",
                    (ch,),
                )
            row = dict(conn.execute("SELECT * FROM channel_deliveries WHERE id = ?", (delivery_id,)).fetchone())
        row["formatted_payload"] = formatted["payload"]
        return {"success": True, "delivery": row}

    # ------------------------------------------------------------------
    # Unified Omnichannel Inbound Router -> Agentic Proactive Harness
    # ------------------------------------------------------------------
    def ingest_inbound_message(
        self,
        channel: str,
        external_handle: str,
        message: str,
        customer_name: str = None,
        customer_email: str = None,
        customer_phone: str = None,
        subject: str = None,
        conversation_id: str = None,
        external_message_id: str = None,
    ) -> dict:
        ch = (channel or "web_widget").strip().lower()
        connector = self.get_connector(ch)
        if connector and not connector.get("enabled"):
            return {"success": False, "error": f"Channel '{ch}' is currently paused in Omnichannel Hub."}

        customer = self.resolve_or_create_customer(
            channel=ch,
            external_handle=external_handle,
            name=customer_name,
            email=customer_email,
            phone=customer_phone,
        )

        # Find existing active conversation on this channel for this customer, or create one
        cid = conversation_id
        with db_connection(commit=True) as conn:
            cursor = conn.cursor()
            if not cid:
                existing = cursor.execute(
                    """
                    SELECT id FROM conversations
                    WHERE unified_customer_id = ? AND channel = ? AND status != 'closed'
                    ORDER BY updated_at DESC LIMIT 1
                    """,
                    (customer["id"], ch),
                ).fetchone()
                if existing:
                    cid = existing["id"]
                else:
                    cid = f"omni-{ch[:2]}-{uuid.uuid4().hex[:8]}"

            conv_exists = cursor.execute("SELECT id FROM conversations WHERE id = ?", (cid,)).fetchone()
            if not conv_exists:
                cursor.execute(
                    """
                    INSERT INTO conversations (
                        id, customer_id, unified_customer_id, customer_name, customer_email,
                        external_handle, subject, channel, status, resolution_state
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'autonomous', 'unresolved')
                    """,
                    (
                        cid,
                        customer["id"],
                        customer["id"],
                        customer["primary_name"],
                        customer.get("primary_email", ""),
                        external_handle or customer.get("primary_email") or customer.get("primary_phone") or cid,
                        subject or "",
                        ch,
                    ),
                )
                cursor.execute(
                    "UPDATE customers SET total_conversations = total_conversations + 1 WHERE id = ?",
                    (customer["id"],),
                )
            else:
                cursor.execute(
                    """
                    UPDATE conversations
                    SET unified_customer_id = COALESCE(unified_customer_id, ?),
                        external_handle = COALESCE(NULLIF(external_handle, ''), ?),
                        subject = COALESCE(NULLIF(subject, ''), ?),
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (customer["id"], external_handle, subject or "", cid),
                )

            if connector:
                cursor.execute(
                    "UPDATE channel_connectors SET inbound_count = inbound_count + 1, last_event_at = CURRENT_TIMESTAMP WHERE channel = ?",
                    (ch,),
                )

        # Route through the Foundational Agentic Proactive Harness (agent_core)
        from backend.agent_core import agent_core
        agent_res = agent_core.process_message(
            conversation_id=cid,
            message=message,
            customer_info={
                "id": customer["id"],
                "unified_customer_id": customer["id"],
                "name": customer["primary_name"],
                "email": customer.get("primary_email", ""),
                "phone": customer.get("primary_phone", ""),
                "channel": ch,
                "external_handle": external_handle,
                "subject": subject or "",
            },
        )

        # Stamp channel & direction on the latest inbound + outbound messages in this thread
        with db_connection(commit=True) as conn:
            conn.execute(
                """
                UPDATE messages SET channel = ?, direction = 'inbound', external_message_id = COALESCE(external_message_id, ?)
                WHERE id = (SELECT id FROM messages WHERE conversation_id = ? AND sender = 'customer' ORDER BY id DESC LIMIT 1)
                """,
                (ch, external_message_id, cid),
            )
            conn.execute(
                """
                UPDATE messages SET channel = ?, direction = 'outbound'
                WHERE id = (SELECT id FROM messages WHERE conversation_id = ? AND sender = 'ai_agent' ORDER BY id DESC LIMIT 1)
                """,
                (ch, cid),
            )

        # Dispatch channel-formatted reply back to originating channel
        recipient = external_handle or customer.get("primary_email") or customer.get("primary_phone") or cid
        dlv = self.dispatch_outbound(
            channel=ch,
            recipient_handle=recipient,
            content=agent_res.get("reply", ""),
            conversation_id=cid,
            customer_id=customer["id"],
            subject=f"Re: {subject}" if subject else None,
        )

        return {
            "success": True,
            "channel": ch,
            "conversation_id": cid,
            "unified_customer_id": customer["id"],
            "customer": customer,
            "reply": agent_res.get("reply"),
            "formatted_reply": dlv["delivery"]["content"],
            "delivery": dlv["delivery"],
            "confidence": agent_res.get("confidence"),
            "tool_called": agent_res.get("tool_called"),
            "status": agent_res.get("status"),
            "harness_trace": agent_res.get("harness_trace"),
        }

    # ------------------------------------------------------------------
    # Provider Webhook Parsers (WhatsApp, Email, SMS, Instagram, Slack)
    # ------------------------------------------------------------------
    def parse_whatsapp_webhook(self, payload: dict) -> dict:
        # Meta WhatsApp Cloud API format
        entries = payload.get("entry") or []
        if entries:
            changes = (entries[0].get("changes") or [{}])[0].get("value", {})
            msgs = changes.get("messages") or []
            contacts = changes.get("contacts") or []
            if msgs:
                m = msgs[0]
                sender_phone = m.get("from", "")
                name = (contacts[0].get("profile", {}).get("name") if contacts else None) or sender_phone
                text = (m.get("text") or {}).get("body") or m.get("body") or ""
                return {
                    "external_handle": sender_phone,
                    "customer_phone": sender_phone,
                    "customer_name": name,
                    "message": text,
                    "external_message_id": m.get("id"),
                }
        # Simplified direct JSON fallback
        sender = payload.get("from") or payload.get("phone") or payload.get("external_handle") or ""
        return {
            "external_handle": sender,
            "customer_phone": sender,
            "customer_name": payload.get("name") or payload.get("customer_name") or sender,
            "customer_email": payload.get("email") or payload.get("customer_email") or "",
            "message": payload.get("message") or payload.get("body") or payload.get("text") or "",
            "external_message_id": payload.get("message_id"),
        }

    def parse_sms_webhook(self, payload: dict) -> dict:
        sender = payload.get("From") or payload.get("from") or payload.get("phone") or ""
        return {
            "external_handle": sender,
            "customer_phone": sender,
            "customer_name": payload.get("customer_name") or payload.get("name") or sender,
            "customer_email": payload.get("email") or payload.get("customer_email") or "",
            "message": payload.get("Body") or payload.get("body") or payload.get("message") or "",
            "external_message_id": payload.get("MessageSid") or payload.get("message_id"),
        }

    def parse_email_webhook(self, payload: dict) -> dict:
        raw_from = payload.get("from") or payload.get("sender") or payload.get("customer_email") or ""
        email_addr = self._normalize_email(raw_from) or raw_from
        return {
            "external_handle": email_addr,
            "customer_email": email_addr,
            "customer_name": payload.get("name") or payload.get("customer_name") or (email_addr.split("@")[0] if "@" in email_addr else raw_from),
            "subject": payload.get("subject") or "Support Inquiry",
            "message": payload.get("text") or payload.get("body") or payload.get("message") or "",
            "external_message_id": payload.get("message_id"),
        }

    def parse_instagram_webhook(self, payload: dict) -> dict:
        entries = payload.get("entry") or []
        if entries:
            messaging = entries[0].get("messaging") or []
            if messaging:
                ev = messaging[0]
                sender_id = (ev.get("sender") or {}).get("id", "")
                msg_obj = ev.get("message") or {}
                return {
                    "external_handle": sender_id,
                    "customer_name": payload.get("customer_name") or f"@{sender_id}",
                    "message": msg_obj.get("text") or "",
                    "external_message_id": msg_obj.get("mid"),
                }
        handle = payload.get("handle") or payload.get("username") or payload.get("from") or ""
        return {
            "external_handle": handle,
            "customer_name": payload.get("name") or payload.get("customer_name") or handle,
            "customer_email": payload.get("email") or payload.get("customer_email") or "",
            "message": payload.get("message") or payload.get("text") or "",
            "external_message_id": payload.get("message_id"),
        }

    def parse_slack_webhook(self, payload: dict) -> dict:
        event = payload.get("event") or {}
        if event:
            user = event.get("user") or payload.get("user") or ""
            return {
                "external_handle": event.get("channel") or user,
                "customer_name": payload.get("customer_name") or user,
                "customer_email": payload.get("email") or payload.get("customer_email") or "",
                "message": event.get("text") or "",
                "external_message_id": event.get("ts") or event.get("client_msg_id"),
            }
        handle = payload.get("channel") or payload.get("user") or payload.get("from") or ""
        return {
            "external_handle": handle,
            "customer_name": payload.get("name") or payload.get("customer_name") or handle,
            "customer_email": payload.get("email") or payload.get("customer_email") or "",
            "message": payload.get("message") or payload.get("text") or "",
            "external_message_id": payload.get("message_id"),
        }

    # ------------------------------------------------------------------
    # Unified Customer 360 & Overview Telemetry
    # ------------------------------------------------------------------
    def list_customers(self, limit: int = 40) -> list:
        customers = []
        with db_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM customers ORDER BY last_seen_at DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
            for r in rows:
                d = dict(r)
                try:
                    d["tags"] = json.loads(d.get("tags_json") or "[]")
                except Exception:
                    d["tags"] = []
                idents = conn.execute(
                    "SELECT channel, external_handle, verified FROM channel_identities WHERE customer_id = ?",
                    (d["id"],),
                ).fetchall()
                d["identities"] = [dict(i) for i in idents]
                d["channels"] = sorted({i["channel"] for i in d["identities"]})
                customers.append(d)
        return customers

    def get_customer_360(self, customer_id: str) -> dict:
        with db_connection() as conn:
            cust = conn.execute("SELECT * FROM customers WHERE id = ?", (customer_id,)).fetchone()
            if not cust:
                return {"success": False, "error": f"Customer '{customer_id}' not found."}
            d = dict(cust)
            d["tags"] = json.loads(d.get("tags_json") or "[]")
            d["identities"] = [
                dict(r) for r in conn.execute(
                    "SELECT channel, external_handle, verified FROM channel_identities WHERE customer_id = ?",
                    (customer_id,),
                ).fetchall()
            ]
            d["conversations"] = [
                dict(r) for r in conn.execute(
                    """
                    SELECT id, channel, status, resolution_state, total_messages, subject, updated_at
                    FROM conversations
                    WHERE unified_customer_id = ? OR LOWER(customer_email) = LOWER(COALESCE(NULLIF(?, ''), '__none__'))
                    ORDER BY updated_at DESC LIMIT 15
                    """,
                    (customer_id, d.get("primary_email", "")),
                ).fetchall()
            ]
            d["bookings"] = [
                dict(r) for r in conn.execute(
                    """
                    SELECT id, service_name, booking_date, start_time, status
                    FROM bookings
                    WHERE LOWER(customer_email) = LOWER(COALESCE(NULLIF(?, ''), '__none__'))
                       OR LOWER(customer_name) = LOWER(?)
                    ORDER BY booking_date DESC LIMIT 10
                    """,
                    (d.get("primary_email", ""), d["primary_name"]),
                ).fetchall()
            ]
            d["deliveries"] = [
                dict(r) for r in conn.execute(
                    "SELECT id, channel, recipient_handle, content, status, created_at FROM channel_deliveries WHERE customer_id = ? ORDER BY created_at DESC LIMIT 15",
                    (customer_id,),
                ).fetchall()
            ]
        d["memories"] = self_learning_engine.recall_memories(
            d["primary_name"],
            subject_key=d.get("primary_email") or customer_id,
            limit=5,
        )
        return {"success": True, "customer": d}

    def list_deliveries(self, channel: str = None, limit: int = 40) -> list:
        with db_connection() as conn:
            if channel and channel != "all":
                rows = conn.execute(
                    "SELECT * FROM channel_deliveries WHERE channel = ? ORDER BY created_at DESC LIMIT ?",
                    (channel, int(limit)),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM channel_deliveries ORDER BY created_at DESC LIMIT ?",
                    (int(limit),),
                ).fetchall()
        items = []
        for r in rows:
            d = dict(r)
            try:
                d["formatted_payload"] = json.loads(d.get("formatted_payload_json") or "{}")
            except Exception:
                d["formatted_payload"] = {}
            items.append(d)
        return items

    def get_overview(self) -> dict:
        connectors = self.list_connectors()
        customers = self.list_customers(limit=30)
        deliveries = self.list_deliveries(limit=30)
        enabled_count = sum(1 for c in connectors if c.get("enabled"))
        total_inbound = sum(int(c.get("inbound_count") or 0) for c in connectors)
        total_outbound = sum(int(c.get("outbound_count") or 0) for c in connectors)
        stitched_customers = sum(1 for c in customers if len(c.get("channels", [])) > 1)

        return {
            "summary": {
                "enabled_channels": enabled_count,
                "total_channels": len(connectors),
                "total_inbound": total_inbound,
                "total_outbound": total_outbound,
                "unified_customers": len(customers),
                "cross_channel_stitched": stitched_customers,
                "total_deliveries": len(deliveries),
            },
            "connectors": connectors,
            "customers": customers,
            "deliveries": deliveries,
        }


omnichannel_engine = OmnichannelEngine()
