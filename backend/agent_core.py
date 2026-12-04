# backend/agent_core.py
import json
import os
import re
import urllib.request
import urllib.error
from datetime import datetime, timedelta
from backend.database import db_connection
from backend.rag_engine import rag_engine
from backend.tools import execute_tool_call, AVAILABLE_TOOLS_SPEC
from backend.agent_harness import agent_harness
from backend.security import security_engine

class AgentCore:
    def __init__(self):
        pass

    def get_agent_config(self):
        """Fetch current agent configuration from the database."""
        with db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM agent_config WHERE id = 1')
            config = cursor.fetchone()

        if config:
            return dict(config)
        return {
            "agent_name": "Archie",
            "agent_title": "AI Support & Concierge",
            "greeting_message": "Hello! How can I help you today?",
            "proactive_message": "Need help with an order or return? Click here!",
            "brand_color": "#4F46E5",
            "avatar_url": "https://api.dicebear.com/7.x/bottts/svg?seed=Archie",
            "system_prompt": "You are Archie, an intelligent customer support agent.",
            "llm_provider": "builtin",
            "api_key": "",
            "model_name": "llama-3.1-70b",
            "confidence_threshold": 0.65,
            "enable_orders_tool": 1,
            "enable_refunds_tool": 1,
            "enable_callbacks_tool": 1,
            "enable_escalation_tool": 1,
            "enable_booking_tool": 1,
            "enable_followup_tool": 1,
            "enable_proactive_harness": 1,
            "enable_self_learning": 1,
            "industry_profile": "general",
            "organization_name": "Arch Platform"
        }

    ALLOWED_CONFIG_COLUMNS = {
        "agent_name", "agent_title", "greeting_message", "proactive_message",
        "brand_color", "avatar_url", "system_prompt", "llm_provider", "api_key",
        "model_name", "confidence_threshold", "enable_orders_tool",
        "enable_refunds_tool", "enable_callbacks_tool", "enable_escalation_tool",
        "enable_booking_tool", "enable_followup_tool", "enable_proactive_harness",
        "enable_self_learning", "industry_profile", "organization_name",
        "human_notification_email",
        "security_mode", "enable_pii_redaction", "enable_prompt_injection_shield",
        "require_harness_approval", "harness_max_actions_per_hour",
        "harness_circuit_open", "require_webhook_signatures", "api_rate_limit_per_min",
        "notify_on_escalation", "notify_on_booking", "notify_booking_reminder",
        "booking_reminder_minutes", "notify_sound_enabled", "alert_phone_number",
        "alert_webhook_url",
    }

    def get_public_agent_config(self):
        """Return agent config safe for browser/widget clients (masks LLM API keys)."""
        cfg = self.get_agent_config()
        raw_key = cfg.get("api_key") or ""
        cfg["api_key_configured"] = bool(raw_key.strip())
        cfg["api_key"] = security_engine.mask_secret(raw_key)
        return cfg

    def update_agent_config(self, updates: dict):
        """Update agent configuration using strictly whitelisted columns (preserves real API keys if masked value sent)."""
        fields = []
        values = []
        for k, v in updates.items():
            if k in self.ALLOWED_CONFIG_COLUMNS:
                if k == "api_key" and security_engine.is_masked_secret(v):
                    continue
                fields.append(f"{k} = ?")
                values.append(v)
        if fields:
            values.append(1)
            with db_connection(commit=True) as conn:
                conn.execute(
                    f"UPDATE agent_config SET {', '.join(fields)}, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    tuple(values),
                )
        return self.get_public_agent_config()

    def check_guardrails(self, message: str, conversation_id: str = None):
        """
        Multi-layer safety and guardrail evaluation via SecurityEngine:
        1. PII & Secret Leak protection (credit card PANs, SSNs, API keys, private keys, passwords)
        2. Prompt injection, jailbreak, and SQL/tool-hijack detection
        3. Immutable `security_events` audit logging
        """
        return security_engine.scan_input(message, context="chat", conversation_id=conversation_id)

    def call_external_llm(self, provider: str, api_key: str, model: str, system_prompt: str, messages: list):
        """Make an API call to OpenAI, Anthropic, or Groq."""
        if provider in ["openai", "groq"]:
            base_url = "https://api.groq.com/openai/v1/chat/completions" if provider == "groq" else "https://api.openai.com/v1/chat/completions"
            payload = {
                "model": model,
                "messages": [{"role": "system", "content": system_prompt}] + messages,
                "temperature": 0.2
            }
            req = urllib.request.Request(
                base_url,
                data=json.dumps(payload).encode('utf-8'),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {api_key}"
                }
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                res_data = json.loads(resp.read().decode('utf-8'))
                return res_data['choices'][0]['message']['content']

        elif provider == "anthropic":
            base_url = "https://api.anthropic.com/v1/messages"
            payload = {
                "model": model or "claude-3-5-sonnet-20241022",
                "system": system_prompt,
                "messages": messages,
                "max_tokens": 1000,
                "temperature": 0.2
            }
            req = urllib.request.Request(
                base_url,
                data=json.dumps(payload).encode('utf-8'),
                headers={
                    "Content-Type": "application/json",
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01"
                }
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                res_data = json.loads(resp.read().decode('utf-8'))
                return res_data['content'][0]['text']

        raise ValueError(f"Unsupported provider: {provider}")

    def generate_builtin_response(
        self,
        user_msg: str,
        rag_context: dict,
        order_tool_result=None,
        refund_tool_result=None,
        callback_tool_result=None,
        escalation_result=None,
        booking_tool_result=None,
        slots_tool_result=None,
        followup_tool_result=None,
        record_tool_result=None,
    ):
        """
        High-fidelity built-in autonomous agent reasoning engine.
        Synthesizes natural, context-grounded responses with tool outputs across any industry.
        """
        # Case 0: Universal Cross-Industry Record Lookup
        if record_tool_result:
            if record_tool_result.get("success"):
                rec = record_tool_result.get("record", {})
                return (
                    f"📋 **Record Status for {rec.get('id')}**\n\n"
                    f"• **Summary:** {rec.get('title')}\n"
                    f"• **Status:** {rec.get('status')} (Priority: `{rec.get('priority', 'medium')}`)\n"
                    f"• **Assigned Team:** {rec.get('assigned_team') or 'Operations'}\n"
                    f"• **Reference / ETA:** `{rec.get('reference_code') or rec.get('id')}` · {rec.get('due_or_eta') or 'In progress'}\n"
                    f"• **Notes:** {rec.get('notes') or 'Active and monitored'}\n\n"
                    f"Would you like me to schedule a specialist appointment or proactive follow-up on `{rec.get('id')}`?"
                )
            return f"🔍 {record_tool_result.get('error', 'Could not locate that record.')} Please verify your reference ID."

        # Case 0a: Follow-up scheduled
        if followup_tool_result:
            if followup_tool_result.get("success"):
                fup = followup_tool_result.get("followup", {})
                return (
                    f"**Automated Follow-Up Scheduled ({followup_tool_result['followup_id']})**\n\n"
                    f"• **Recipient:** {fup.get('customer_name', 'Valued Customer')}\n"
                    f"• **Delay:** In {followup_tool_result.get('delay_minutes', 30)} minute(s)\n"
                    f"• **Channel:** `{followup_tool_result.get('channel', 'in_chat')}`\n"
                    f"• **Message:** {fup.get('message_content', '')}\n\n"
                    f"I will automatically deliver this follow-up when it becomes due."
                )
            return f"⚠️ {followup_tool_result.get('error', 'Could not schedule follow-up.')}"

        # Case 0b: Booking slots lookup
        if slots_tool_result:
            if slots_tool_result.get("success"):
                slots = slots_tool_result.get("available_slots", [])
                svc = slots_tool_result.get("service", {})
                slots_str = ", ".join(f"`{s}`" for s in slots) if slots else "No slots remaining"
                return (
                    f"**Available Appointment Slots for {slots_tool_result['booking_date']}**\n\n"
                    f"• **Service:** {svc.get('name', 'Product Onboarding & Demo')} ({svc.get('duration_minutes', 30)} min)\n"
                    f"• **Open Times (UTC):** {slots_str}\n\n"
                    f"Reply with your preferred time (for example: `Book a demo tomorrow at 10:00`) and I will confirm it right away."
                )
            return f"⚠️ {slots_tool_result.get('error', 'Could not check slot availability.')}"

        # Case 0c: Booking created / updated / cancelled
        if booking_tool_result:
            if booking_tool_result.get("success"):
                bkg = booking_tool_result.get("booking", {})
                status = (bkg.get("status") or "confirmed").capitalize()
                extra = ""
                if booking_tool_result.get("followups_scheduled"):
                    extra = f"\n• **Follow-Up:** Automated confirmation reminder queued ({booking_tool_result['followups_scheduled']} rule active)"
                return (
                    f"**Booking {status} ({bkg.get('id', booking_tool_result.get('booking_id', ''))})**\n\n"
                    f"• **Service:** {bkg.get('service_name', 'Consultation')}\n"
                    f"• **Customer:** {bkg.get('customer_name', 'Valued Customer')}\n"
                    f"• **Date & Time:** {bkg.get('booking_date', '')} at `{bkg.get('start_time', '')}` ({bkg.get('timezone', 'UTC')})\n"
                    f"• **Duration:** {bkg.get('duration_minutes', 30)} minutes"
                    f"{extra}\n\n"
                    f"Let me know if you need to reschedule or add any notes!"
                )
            avail = booking_tool_result.get("available_slots") or []
            avail_hint = f" Open slots on that date: {', '.join(avail)}." if avail else ""
            return f"⚠️ {booking_tool_result.get('error', 'Unable to complete booking.')}{avail_hint}"

        # Case 1: Order tool executed
        if order_tool_result:
            if order_tool_result.get("success"):
                status = order_tool_result['status']
                items_str = ", ".join([f"{item['qty']}x {item['item']}" for item in order_tool_result.get('items', [])])
                return (
                    f"📦 **Order Status for #{order_tool_result['order_id']}**\n\n"
                    f"• **Status:** {status}\n"
                    f"• **Items:** {items_str}\n"
                    f"• **Carrier:** {order_tool_result['carrier']} (Tracking: `{order_tool_result['tracking_number']}`)\n"
                    f"• **Delivery Estimate:** {order_tool_result['estimated_delivery']}\n\n"
                    f"Is there anything else I can check regarding this delivery?"
                )
            else:
                return f"🔍 {order_tool_result.get('error', 'Could not locate that order.')} Please check your confirmation email for the exact Order ID."

        # Case 2: Refund tool executed
        if refund_tool_result:
            if refund_tool_result.get("success"):
                return (
                    f"✅ **Refund Authorized**\n\n"
                    f"We have successfully initiated a full refund of **{refund_tool_result['refund_amount']}** for order **{refund_tool_result['order_id']}**.\n\n"
                    f"• **Reason recorded:** {refund_tool_result['reason']}\n"
                    f"• **Processing Timeline:** {refund_tool_result['timeline']}\n\n"
                    f"You will receive an automated confirmation email shortly. Thank you for your patience!"
                )
            else:
                return f"⚠️ {refund_tool_result.get('error', 'Refund could not be automatically approved.')}"

        # Case 3: Callback scheduled
        if callback_tool_result:
            return (
                f"📅 **Callback Confirmed!**\n\n"
                f"A specialist has been scheduled to contact **{callback_tool_result['customer_name']}** at **{callback_tool_result['contact_info']}**.\n\n"
                f"• **Time window:** {callback_tool_result['preferred_time']}\n"
                f"• **Topic:** {callback_tool_result['topic']}\n\n"
                f"We look forward to speaking with you!"
            )

        # Case 4: Human escalation (with collected context & brief hints)
        if escalation_result:
            brief = escalation_result.get("handoff_brief") or {}
            lines = [
                "🤝 **Connecting You to a Human Specialist**",
                "",
                "I've shared your summary brief with our support team so you won't need to repeat yourself:",
            ]
            if brief.get("customer_name") and brief.get("customer_name") != "Valued Customer":
                lines.append(f"• **Name:** {brief['customer_name']}")
            if brief.get("contact") and brief.get("contact") != "Not provided":
                lines.append(f"• **Contact:** {brief['contact']}")
            if brief.get("reference_id"):
                lines.append(f"• **Reference ID:** `{brief['reference_id']}`")
            lines.append(f"• **Summary:** {brief.get('issue_summary') or escalation_result.get('reason', 'Human support requested')}")
            lines.append(f"• **Estimated Wait:** {escalation_result.get('estimated_wait', '2-5 minutes')}")

            hints = brief.get("customer_hints") or []
            if hints:
                lines.append("")
                lines.append("💡 **Brief Hints While You Wait:**")
                for h in hints[:2]:
                    lines.append(f"• {h}")

            lines.append("")
            lines.append("A live specialist will join this conversation shortly—feel free to add any extra details here.")
            return "\n".join(lines)

        # Case 5: Knowledge Base RAG grounded response
        if rag_context.get("is_confident") and rag_context.get("results"):
            top_chunk = rag_context["results"][0]
            content = top_chunk["content"].strip()
            title = top_chunk.get("title", "Store Policy")

            # Format grounded natural response
            return (
                f"{content}\n\n"
                f"*(Source: {title})*\n\n"
                f"Does this help answer your question, or would you like more details?"
            )

        # Case 5b: Hermes Self-Learned Procedural Skill fallback (learned from past human takeovers / CSAT)
        matched_skills = rag_context.get("_matched_skills") or []
        learned_skill = next(
            (s for s in matched_skills if s.get("source") in ("self_learned_from_human", "self_improved", "manual")),
            None,
        )
        if learned_skill:
            return (
                f"{learned_skill['instructions']}\n\n"
                f"*(Applied Self-Learned Skill: {learned_skill['name']} · v{learned_skill.get('version', 1)})*\n\n"
                f"Would you like me to schedule a proactive follow-up or specialist session as well?"
            )

        # Case 6: Fallback Guardrail (Low confidence)
        return (
            "I want to make sure you get 100% accurate information, but I couldn't find specific details regarding that in our official documentation.\n\n"
            "Would you like me to connect you with a **human support specialist**, or help you schedule a callback?"
        )

    def _extract_handoff_context(self, conversation_id: str, current_message: str, customer_info: dict, config: dict) -> dict:
        """Inspect conversation history + current message to see what handoff info is captured vs. missing."""
        with db_connection() as conn:
            conv_row = conn.execute("SELECT * FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
            msg_rows = conn.execute(
                "SELECT content FROM messages WHERE conversation_id = ? AND sender = 'customer' ORDER BY id ASC LIMIT 12",
                (conversation_id,),
            ).fetchall()

        conv = dict(conv_row) if conv_row else {}
        all_cust_msgs = [r["content"] for r in msg_rows]
        if current_message and (not all_cust_msgs or all_cust_msgs[-1] != current_message):
            all_cust_msgs.append(current_message)
        combined = "\n".join(all_cust_msgs)

        # Extract email & phone
        email_match = re.search(r'[\w\.-]+@[\w\.-]+\.\w+', combined)
        phone_match = re.search(r'(?:\+?\d[\d\-\s\(\)]{7,16}\d)', combined)
        email = (email_match.group(0).lower() if email_match else "") or (conv.get("customer_email") or customer_info.get("email") or "").strip()
        phone = (phone_match.group(0).strip() if phone_match else "") or (customer_info.get("phone") or "").strip()
        contact = email or phone

        # Extract name
        generic_names = {"", "valued customer", "guest", "guest shopper", "customer", "anonymous"}
        name = (conv.get("customer_name") or customer_info.get("name") or "").strip()
        if name.lower() in generic_names:
            name = ""
        if not name:
            name_patterns = [
                r"(?i:my name is|i['’]?m|this is|name[:\s]+)\s*([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)",
                r"^([A-Z][a-z]+\s+[A-Z][a-z]+)\s*[,|\-]",
                r"(?i:my name is|name:\s*)\s*([a-z]{2,}(?:\s+[a-z]{2,})?)",
            ]
            for idx, pat in enumerate(name_patterns):
                m_nm = re.search(pat, combined)
                if m_nm:
                    cand = m_nm.group(1).strip()
                    if idx == 2:
                        cand = cand.title()
                    if cand.lower() not in generic_names and cand.lower() not in ("human", "agent", "support", "please", "urgent"):
                        name = cand
                        break

        # Extract any universal record or order reference ID
        ref_match = re.search(
            r'\b((?:ord|rec|pat|clm|tkt|res|prp|stu|srv|case|req)-(?:[a-z0-9]{3,8}))\b',
            combined,
            re.IGNORECASE,
        )
        reference_id = ref_match.group(1).upper() if ref_match else ""

        # Distill substantive issue text (ignoring bare "speak to a human" lines)
        pure_handoff_re = re.compile(
            r"^(hi|hello|hey)?\s*(i\s+)?(want|need|would like|can i|please)?\s*(to\s+)?(speak|talk|connect|transfer)\s*(with|to)?\s*(a\s+)?(real\s+)?(human|agent|person|representative|specialist|someone|supervisor)\W*$",
            re.IGNORECASE,
        )
        substantive_parts = []
        for m in all_cust_msgs:
            cleaned = m.strip()
            if not cleaned or pure_handoff_re.match(cleaned):
                continue
            if cleaned.lower() in ("skip", "transfer now", "connect now", "human", "escalate", "urgent"):
                continue
            substantive_parts.append(cleaned)
        issue_summary = " | ".join(substantive_parts[-3:])[:280]

        missing = []
        if not name:
            missing.append("name")
        if not contact:
            missing.append("contact")
        if not issue_summary and not reference_id:
            missing.append("issue")

        return {
            "handoff_state": conv.get("handoff_state") or "none",
            "channel": conv.get("channel") or customer_info.get("channel") or "web_widget",
            "name": name,
            "email": email,
            "phone": phone,
            "contact": contact,
            "reference_id": reference_id,
            "issue_summary": issue_summary,
            "missing": missing,
        }

    def _build_handoff_hints(self, ctx: dict, config: dict, turn_context: dict) -> dict:
        """Generate concise, helpful customer hints & specialist hints tailored to context and sector."""
        ind = (config.get("industry_profile") or "general").lower()
        prefix_map = {
            "healthcare": "PAT-3012",
            "fintech": "CLM-7741",
            "saas": "TKT-9012",
            "hospitality": "RES-5520",
            "real_estate": "PRP-2041",
            "education": "STU-4108",
            "telecom": "SRV-8810",
            "ecommerce": "ORD-8821",
        }
        sample_ref = prefix_map.get(ind, "REC-1001")

        customer_hints = []
        specialist_hints = []

        # Quick RAG hint if issue summary matches a grounded doc
        if ctx.get("issue_summary"):
            rag_probe = rag_engine.search(ctx["issue_summary"], top_k=1, confidence_threshold=0.50)
            if rag_probe.get("results") and rag_probe.get("confidence", 0) >= 0.45:
                top = rag_probe["results"][0]
                snippet = top["content"].split("\n")[0].strip()[:140]
                customer_hints.append(f"Policy quick-hint ({top.get('title', 'Guide')}): {snippet}")
                specialist_hints.append(f"Relevant KB policy matched: {top.get('title')} ({round(rag_probe['confidence']*100)}% match)")

        if not ctx.get("reference_id"):
            customer_hints.append(
                f"Sharing a reference or case ID (e.g. `{sample_ref}`) lets our specialist locate your file immediately."
            )
            specialist_hints.append("No reference/case ID provided yet — verify account via contact handle.")
        else:
            customer_hints.append(
                f"Your reference `{ctx['reference_id']}` is already attached to the queue so you won't need to repeat it."
            )
            specialist_hints.append(f"Pre-lookup `{ctx['reference_id']}` before replying to resolve in one touch.")

        if len(customer_hints) < 2:
            customer_hints.append("Need a scheduled time instead of waiting? You can also open the **Book** tab anytime to reserve a specialist slot.")

        matched_skills = turn_context.get("matched_skills") or []
        for sk in matched_skills[:1]:
            specialist_hints.append(f"Recommended playbook ({sk['name']} v{sk.get('version', 1)}): {sk['instructions'][:130]}")

        recalled_memories = turn_context.get("recalled_memories") or []
        if recalled_memories:
            specialist_hints.append(f"Recalled customer/domain memory: {recalled_memories[0]['content'][:130]}")

        return {
            "customer_hints": customer_hints[:2],
            "specialist_hints": specialist_hints[:3],
        }

    def process_message(self, conversation_id: str, message: str, customer_info: dict = None):
        """
        Full autonomous agent lifecycle:
        1. Guardrail evaluation
        2. Tool detection & execution
        3. RAG semantic retrieval
        4. LLM synthesis (Built-in or API)
        5. Session persistence & metrics update
        """
        config = self.get_agent_config()
        customer_info = customer_info or {}
        channel = (customer_info.get("channel") or "web_widget").strip().lower()

        # Ensure unified omnichannel customer identity exists even for direct /api/chat & Web Widget sessions
        unified_cid = customer_info.get("unified_customer_id")
        if not unified_cid:
            try:
                from backend.omnichannel import omnichannel_engine
                stitched = omnichannel_engine.resolve_or_create_customer(
                    channel=channel,
                    external_handle=customer_info.get("external_handle") or customer_info.get("email") or customer_info.get("id") or conversation_id,
                    name=customer_info.get("name"),
                    email=customer_info.get("email"),
                    phone=customer_info.get("phone"),
                )
                unified_cid = stitched["id"]
                customer_info["unified_customer_id"] = unified_cid
            except Exception:
                unified_cid = None

        # Ensure conversation exists and save user message
        with db_connection(commit=True) as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM conversations WHERE id = ?', (conversation_id,))
            conv = cursor.fetchone()

            if not conv:
                cursor.execute('''
                INSERT INTO conversations (id, customer_id, unified_customer_id, customer_name, customer_email, external_handle, channel, status, resolution_state)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'autonomous', 'unresolved')
                ''', (
                    conversation_id,
                    customer_info.get("id", f"guest-{conversation_id[:6]}"),
                    unified_cid,
                    customer_info.get("name", "Valued Customer"),
                    customer_info.get("email", ""),
                    customer_info.get("external_handle") or customer_info.get("email") or conversation_id,
                    channel
                ))
            elif unified_cid and not conv["unified_customer_id"]:
                cursor.execute(
                    "UPDATE conversations SET unified_customer_id = ? WHERE id = ?",
                    (unified_cid, conversation_id),
                )

            cursor.execute('''
            INSERT INTO messages (conversation_id, sender, content, channel, direction)
            VALUES (?, 'customer', ?, ?, 'inbound')
            ''', (conversation_id, message, channel))

        # Step 1: Guardrail Check
        guard = self.check_guardrails(message, conversation_id=conversation_id)
        if not guard["safe"]:
            self._save_agent_message(conversation_id, guard["reason"], confidence=1.0, channel=channel)
            with db_connection(commit=True) as conn:
                conn.execute(
                    "UPDATE conversations SET total_messages = total_messages + 2, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (conversation_id,),
                )
            return {
                "reply": guard["reason"],
                "confidence": 1.0,
                "tool_called": None,
                "guardrail_triggered": True,
                "security_categories": guard.get("categories", []),
                "status": "autonomous"
            }

        # Step 1b: Foundational Harness Pre-Turn Context (Hermes Memory Recall + Skill Matching)
        turn_context = agent_harness.prepare_turn_context(conversation_id, message, customer_info)

        # Step 2: Intent & Tool Detection
        msg_lower = message.lower()
        tool_executed = None
        tool_result = None

        def _parse_date_from_text(text_lower):
            iso_match = re.search(r'\b(20\d{2}-\d{2}-\d{2})\b', text_lower)
            if iso_match:
                return iso_match.group(1)
            if "today" in text_lower:
                return datetime.now().strftime("%Y-%m-%d")
            return (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")

        def _parse_time_from_text(text_lower):
            m24 = re.search(r'\b([01]?\d|2[0-3]):([0-5]\d)\b', text_lower)
            if m24:
                return f"{int(m24.group(1)):02d}:{m24.group(2)}"
            m12 = re.search(r'\b(1[0-2]|0?[1-9])\s*(am|pm)\b', text_lower)
            if m12:
                hr = int(m12.group(1))
                if m12.group(2) == "pm" and hr < 12:
                    hr += 12
                elif m12.group(2) == "am" and hr == 12:
                    hr = 0
                return f"{hr:02d}:00"
            return None

        def _parse_customer_name(raw_text):
            m_name = re.search(r'\bfor\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b', raw_text)
            if m_name:
                candidate = m_name.group(1).strip()
                if candidate.lower() not in ("tomorrow", "today", "order", "demo"):
                    return candidate
            return customer_info.get("name", "Valued Customer")

        order_match = re.search(r'\b(ord[-\s]?\d{3,6})\b', message, re.IGNORECASE)
        record_match = re.search(
            r'\b((?:rec|pat|clm|tkt|res|prp|stu|srv|case|req)-(?:[a-z0-9]{3,8})|(?:rec|pat|clm|tkt|res|prp|stu|srv|case|req)\s+\d{3,8})\b',
            message,
            re.IGNORECASE,
        )
        order_num_match = re.search(r'\b\d{3,6}\b', message)
        booking_match = re.search(r'\b(bkg[-\s]?[a-z0-9]{4,8})\b', message, re.IGNORECASE)
        wants_order = any(w in msg_lower for w in ["order", "track", "tracking", "status", "package", "where is", "shipped"])
        wants_refund = any(w in msg_lower for w in ["refund", "return", "money back", "cancel order"])
        wants_followup = any(w in msg_lower for w in ["follow up", "follow-up", "followup", "remind me", "check back", "send a reminder"])
        wants_booking = bool(booking_match) or any(
            w in msg_lower for w in [
                "book", "booking", "appointment", "schedule a demo", "schedule demo",
                "consult", "consultation", "available slots", "what times", "availability",
                "reschedule", "cancel booking"
            ]
        )

        # 0. Active Pre-Handoff Intake Continuation OR Human Escalation Request
        handoff_ctx = self._extract_handoff_context(conversation_id, message, customer_info, config)
        wants_escalation = any(
            w in msg_lower for w in ["human", "agent", "person", "representative", "speak to someone", "talk to human", "supervisor", "escalate"]
        )
        wants_immediate_handoff = any(
            w in msg_lower for w in ["urgent", "emergency", "transfer now", "connect now", "skip", "immediately"]
        )
        cancels_intake = any(
            w in msg_lower for w in ["cancel handoff", "never mind", "nevermind", "no thanks", "forget it"]
        )
        if handoff_ctx["handoff_state"] == "collecting_info" and cancels_intake:
            with db_connection(commit=True) as conn:
                conn.execute(
                    "UPDATE conversations SET handoff_state = 'none', updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (conversation_id,),
                )
            handoff_ctx["handoff_state"] = "none"

        continuing_intake = (
            handoff_ctx["handoff_state"] == "collecting_info"
            and not cancels_intake
            and not wants_booking
            and not wants_followup
        )

        if config.get("enable_escalation_tool") and (wants_escalation or continuing_intake):
            hints_pack = self._build_handoff_hints(handoff_ctx, config, turn_context)

            # Stage 1: Collect missing details & offer brief hints before escalating
            needs_info = (not handoff_ctx["contact"] or not handoff_ctx["issue_summary"]) and not wants_immediate_handoff
            if not continuing_intake and needs_info:
                with db_connection(commit=True) as conn:
                    conn.execute(
                        "UPDATE conversations SET handoff_state = 'collecting_info', updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                        (conversation_id,),
                    )

                ask_lines = []
                if "name" in handoff_ctx["missing"]:
                    ask_lines.append("• **Your name**")
                if "contact" in handoff_ctx["missing"]:
                    ask_lines.append("• **Best email or phone number** (in case we disconnect)")
                if "issue" in handoff_ctx["missing"]:
                    ask_lines.append("• **Brief summary of your issue** (and any Reference / Case ID if you have one)")

                hint_lines = "\n".join(f"• {h}" for h in hints_pack["customer_hints"])
                intake_reply = (
                    "I'll be glad to connect you with a **human specialist** right away. "
                    "Before I transfer you, could you share a quick detail or two so they can help you in one reply?\n\n"
                    + "\n".join(ask_lines)
                    + f"\n\n💡 **Quick Hints Before Handoff:**\n{hint_lines}\n\n"
                    + "Reply with those details below (or type `transfer now` to connect immediately)."
                )
                self._save_agent_message(conversation_id, intake_reply, confidence=0.95, channel=channel)
                with db_connection(commit=True) as conn:
                    conn.execute(
                        "UPDATE conversations SET total_messages = total_messages + 2, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                        (conversation_id,),
                    )
                return {
                    "reply": intake_reply,
                    "confidence": 0.95,
                    "tool_called": None,
                    "guardrail_triggered": False,
                    "status": "handoff_intake",
                    "handoff_intake": {
                        "state": "collecting_info",
                        "missing_fields": handoff_ctx["missing"],
                        "hints": hints_pack["customer_hints"],
                    },
                }

            # Stage 2: Persist captured intake info, assemble Specialist Brief & escalate
            resolved_name = handoff_ctx["name"] or customer_info.get("name") or "Valued Customer"
            resolved_email = handoff_ctx["email"] or customer_info.get("email") or ""
            with db_connection(commit=True) as conn:
                conn.execute(
                    """
                    UPDATE conversations
                    SET customer_name = CASE WHEN ? != '' AND ? != 'Valued Customer' THEN ? ELSE customer_name END,
                        customer_email = CASE WHEN ? != '' THEN ? ELSE customer_email END,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (resolved_name, resolved_name, resolved_name, resolved_email, resolved_email, conversation_id),
                )

            if resolved_email or handoff_ctx["phone"]:
                try:
                    from backend.omnichannel import omnichannel_engine
                    omnichannel_engine.resolve_or_create_customer(
                        channel=channel,
                        external_handle=resolved_email or handoff_ctx["phone"] or conversation_id,
                        name=resolved_name,
                        email=resolved_email,
                        phone=handoff_ctx["phone"],
                    )
                except Exception:
                    pass

            issue_text = handoff_ctx["issue_summary"] or (
                f"Inquiry regarding {handoff_ctx['reference_id']}" if handoff_ctx["reference_id"] else "Customer requested human specialist"
            )
            handoff_brief = {
                "customer_name": resolved_name,
                "contact": handoff_ctx["contact"] or "Not provided",
                "email": resolved_email,
                "phone": handoff_ctx["phone"],
                "reference_id": handoff_ctx["reference_id"],
                "issue_summary": issue_text,
                "channel": channel,
                "customer_hints": hints_pack["customer_hints"],
                "specialist_hints": hints_pack["specialist_hints"],
                "recalled_memories": [m["content"] for m in (turn_context.get("recalled_memories") or [])[:2]],
                "matched_skills": [s["name"] for s in (turn_context.get("matched_skills") or [])[:2]],
            }
            tool_result = execute_tool_call(
                "escalate_to_human",
                {
                    "reason": issue_text[:180],
                    "priority": "high",
                    "handoff_brief": handoff_brief,
                },
                conversation_id,
            )
            tool_executed = {"tool": "escalate_to_human", "result": tool_result}

        # 1. Built-In Follow-Up Intent
        elif config.get("enable_followup_tool", 1) and wants_followup:
            delay_min = 30
            delay_match = re.search(r'\bin\s+(\d+)\s*(minute|min|mins|minutes|hour|hr|hrs|hours)\b', msg_lower)
            if delay_match:
                num = int(delay_match.group(1))
                delay_min = num * 60 if delay_match.group(2).startswith(("hour", "hr")) else num

            topic_msg = f"Following up as requested regarding: \"{message.strip()}\""
            if order_match:
                oid = order_match.group(1).upper().replace(" ", "-")
                topic_msg = f"Scheduled check-in regarding order {oid}. Reply anytime if you need delivery or support updates!"

            tool_result = execute_tool_call("schedule_followup", {
                "customer_name": _parse_customer_name(message),
                "customer_email": customer_info.get("email", ""),
                "message_content": topic_msg,
                "delay_minutes": delay_min,
                "channel": "in_chat",
                "trigger_event": "chat_request"
            }, conversation_id)
            tool_executed = {"tool": "schedule_followup", "result": tool_result}

        # 2. Built-In Booking Intent
        elif config.get("enable_booking_tool", 1) and wants_booking:
            parsed_date = _parse_date_from_text(msg_lower)
            parsed_time = _parse_time_from_text(msg_lower)
            service_hint = "demo"
            if any(k in msg_lower for k in ["tech", "sdk", "api", "integrat"]):
                service_hint = "SVC-TECH"
            elif any(k in msg_lower for k in ["enterprise", "vip", "architect"]):
                service_hint = "SVC-VIP"
            elif any(k in msg_lower for k in ["size", "sizing", "fit"]):
                service_hint = "SVC-FIT"

            if booking_match and "cancel" in msg_lower:
                bid = booking_match.group(1).upper().replace(" ", "-")
                tool_result = execute_tool_call("cancel_booking", {"booking_id": bid}, conversation_id)
                tool_executed = {"tool": "cancel_booking", "result": tool_result}
            elif booking_match and "reschedule" in msg_lower:
                bid = booking_match.group(1).upper().replace(" ", "-")
                tool_result = execute_tool_call("reschedule_booking", {
                    "booking_id": bid,
                    "new_date": parsed_date,
                    "new_time": parsed_time
                }, conversation_id)
                tool_executed = {"tool": "reschedule_booking", "result": tool_result}
            elif any(k in msg_lower for k in ["available slots", "what times", "availability", "open slots"]):
                tool_result = execute_tool_call("list_available_slots", {
                    "booking_date": parsed_date,
                    "service_id": service_hint
                }, conversation_id)
                tool_executed = {"tool": "list_available_slots", "result": tool_result}
            else:
                email_match = re.search(r'[\w\.-]+@[\w\.-]+\.\w+', message)
                tool_result = execute_tool_call("create_booking", {
                    "service_id": service_hint,
                    "customer_name": _parse_customer_name(message),
                    "customer_email": email_match.group(0) if email_match else customer_info.get("email", ""),
                    "booking_date": parsed_date,
                    "start_time": parsed_time,
                    "notes": message[:240]
                }, conversation_id)
                tool_executed = {"tool": "create_booking", "result": tool_result}

        # 3. Process Refund Intent (checked before generic order lookup)
        elif config.get("enable_refunds_tool") and wants_refund:
            if order_match:
                formatted_id = order_match.group(1).upper().replace(" ", "-")
                tool_result = execute_tool_call("process_refund", {"order_id": formatted_id, "reason": "Customer requested via chat"}, conversation_id)
                tool_executed = {"tool": "process_refund", "result": tool_result}
            else:
                # Prompt user for order number
                reply_text = "I would be happy to help process your return or refund under our 30-day money-back guarantee! Please provide your **Order ID** (e.g. `ORD-8821` or `ORD-5104`) to proceed."
                self._save_agent_message(conversation_id, reply_text, confidence=0.95, channel=channel)
                with db_connection(commit=True) as conn:
                    conn.execute(
                        "UPDATE conversations SET total_messages = total_messages + 2, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                        (conversation_id,),
                    )
                return {
                    "reply": reply_text,
                    "confidence": 0.95,
                    "tool_called": None,
                    "guardrail_triggered": False,
                    "status": "autonomous"
                }

        # 4. Check Universal Cross-Industry Record Status Intent (PAT-, CLM-, TKT-, RES-, PRP-, STU-, SRV-, REC-)
        elif record_match:
            formatted_rec = record_match.group(1).upper().replace(" ", "-")
            tool_result = execute_tool_call("lookup_domain_record", {"record_id": formatted_rec}, conversation_id)
            tool_executed = {"tool": "lookup_domain_record", "result": tool_result}

        # 4b. Check E-Commerce Order Status Intent
        elif config.get("enable_orders_tool") and (order_match or (wants_order and order_num_match)):
            raw_id = order_match.group(1).upper() if order_match else order_num_match.group(0)
            formatted_id = raw_id.replace(" ", "-") if raw_id.startswith("ORD") else f"ORD-{raw_id}"
            tool_result = execute_tool_call("check_order_status", {"order_id": formatted_id}, conversation_id)
            tool_executed = {"tool": "check_order_status", "result": tool_result}

        # 5. Schedule Callback Intent
        elif config.get("enable_callbacks_tool") and any(w in msg_lower for w in ["callback", "call me", "schedule a call", "phone support"]):
            phone_match = re.search(r'[\+]?[(]?[0-9]{3}[)]?[-\s\.]?[0-9]{3}[-\s\.]?[0-9]{4,6}', message)
            contact = phone_match.group(0) if phone_match else "Provided contact details"
            tool_result = execute_tool_call("schedule_callback", {
                "customer_name": customer_info.get("name", "Valued Customer"),
                "contact_info": contact,
                "preferred_time": "Today, within 2 hours",
                "topic": "Order & Account Support"
            }, conversation_id)
            tool_executed = {"tool": "schedule_callback", "result": tool_result}

        # Step 3: RAG Retrieval if no specialized transaction tool was fired
        rag_context = {}
        if not tool_executed:
            rag_context = rag_engine.search(message, top_k=2, confidence_threshold=float(config.get("confidence_threshold", 0.65)))
            rag_context["_matched_skills"] = turn_context.get("matched_skills", [])

        # Step 4: Generate Response (via configured LLM provider or Built-in Engine)
        provider = config.get("llm_provider", "builtin")
        api_key = config.get("api_key", "")
        model_name = config.get("model_name", "llama-3.1-70b")

        final_reply = ""
        confidence = 0.9

        if provider != "builtin" and api_key.strip():
            try:
                system_prompt = f"{config.get('system_prompt', '')}\n\nStore Context:\n"
                if rag_context.get("results"):
                    system_prompt += "\n".join([c["content"] for c in rag_context["results"]])
                if turn_context.get("recalled_memories"):
                    system_prompt += "\n\nRecalled Persistent Memory:\n" + "\n".join(
                        [f"- [{m['scope']}] {m['content']}" for m in turn_context["recalled_memories"]]
                    )
                if turn_context.get("matched_skills"):
                    system_prompt += "\n\nMatched Procedural Skills:\n" + "\n".join(
                        [f"- {s['name']} (v{s['version']}): {s['instructions']}" for s in turn_context["matched_skills"]]
                    )
                if tool_executed:
                    system_prompt += f"\nTool Execution Output: {json.dumps(tool_executed)}"

                final_reply = self.call_external_llm(
                    provider=provider,
                    api_key=api_key,
                    model=model_name,
                    system_prompt=system_prompt,
                    messages=[{"role": "user", "content": message}]
                )
                confidence = rag_context.get("confidence", 0.9)
            except Exception as e:
                # Graceful fallback to built-in reasoning engine
                final_reply = self.generate_builtin_response(
                    message,
                    rag_context,
                    order_tool_result=tool_result if tool_executed and tool_executed['tool'] == 'check_order_status' else None,
                    refund_tool_result=tool_result if tool_executed and tool_executed['tool'] == 'process_refund' else None,
                    callback_tool_result=tool_result if tool_executed and tool_executed['tool'] == 'schedule_callback' else None,
                    escalation_result=tool_result if tool_executed and tool_executed['tool'] == 'escalate_to_human' else None,
                    booking_tool_result=tool_result if tool_executed and tool_executed['tool'] in ('create_booking', 'cancel_booking', 'reschedule_booking') else None,
                    slots_tool_result=tool_result if tool_executed and tool_executed['tool'] == 'list_available_slots' else None,
                    followup_tool_result=tool_result if tool_executed and tool_executed['tool'] == 'schedule_followup' else None,
                    record_tool_result=tool_result if tool_executed and tool_executed['tool'] == 'lookup_domain_record' else None
                )
                confidence = rag_context.get("confidence", 0.85)
        else:
            final_reply = self.generate_builtin_response(
                message,
                rag_context,
                order_tool_result=tool_result if tool_executed and tool_executed['tool'] == 'check_order_status' else None,
                refund_tool_result=tool_result if tool_executed and tool_executed['tool'] == 'process_refund' else None,
                callback_tool_result=tool_result if tool_executed and tool_executed['tool'] == 'schedule_callback' else None,
                escalation_result=tool_result if tool_executed and tool_executed['tool'] == 'escalate_to_human' else None,
                booking_tool_result=tool_result if tool_executed and tool_executed['tool'] in ('create_booking', 'cancel_booking', 'reschedule_booking') else None,
                slots_tool_result=tool_result if tool_executed and tool_executed['tool'] == 'list_available_slots' else None,
                followup_tool_result=tool_result if tool_executed and tool_executed['tool'] == 'schedule_followup' else None,
                record_tool_result=tool_result if tool_executed and tool_executed['tool'] == 'lookup_domain_record' else None
            )
            confidence = rag_context.get("confidence", 0.9) if rag_context else 0.95

        # Step 5: Foundational Harness Post-Turn (Explicit Plan, Proactive Subagent Delegation, Self-Learning Reflection)
        harness_trace = agent_harness.finalize_chat_turn(
            conversation_id=conversation_id,
            message=message,
            customer_info=customer_info,
            turn_context=turn_context,
            tool_executed=tool_executed,
            rag_context=rag_context,
            confidence=confidence,
        )
        if harness_trace.get("proactive_notes"):
            proactive_block = "\n".join(f"• {note}" for note in harness_trace["proactive_notes"])
            final_reply = f"{final_reply}\n\n⚡ **Proactive Harness Actions**\n{proactive_block}"

        # Check conversation status
        is_escalated = tool_executed and tool_executed['tool'] == 'escalate_to_human'
        current_status = "escalated" if is_escalated else "autonomous"
        res_state = "unresolved" if is_escalated else "resolved_autonomous"

        # Outbound Secret & PII Redaction Filter
        final_reply = security_engine.redact_outbound(final_reply, conversation_id=conversation_id)

        # Persist Agent Response
        self._save_agent_message(conversation_id, final_reply, tool_call=tool_executed, confidence=confidence, channel=channel)

        # Update conversation status
        with db_connection(commit=True) as conn:
            conn.execute('''
            UPDATE conversations
            SET total_messages = total_messages + 2,
                resolution_state = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            ''', (res_state, conversation_id))

        return {
            "reply": final_reply,
            "confidence": confidence,
            "tool_called": tool_executed,
            "guardrail_triggered": rag_context.get("guardrail_triggered", False),
            "status": current_status,
            "harness_trace": harness_trace
        }

    def _save_agent_message(self, conversation_id: str, content: str, tool_call: dict = None, confidence: float = 1.0, channel: str = "web_widget"):
        with db_connection(commit=True) as conn:
            conn.execute('''
            INSERT INTO messages (conversation_id, sender, content, channel, direction, tool_call_json, confidence_score)
            VALUES (?, 'ai_agent', ?, ?, 'outbound', ?, ?)
            ''', (conversation_id, content, channel or "web_widget", json.dumps(tool_call) if tool_call else None, confidence))

agent_core = AgentCore()
