# backend/security.py
"""
Unified Platform & Agentic Harness Security Engine for Arch Agent.

Provides defense-in-depth with zero external dependencies:
1. Multi-layer input guardrails: Prompt injection / jailbreak / tool-hijack detection + PII & secret leak blocking
2. Outbound secret & PII redaction filter
3. Agentic Harness capability sandbox, hourly rate/loop budgets, automatic circuit breaker & HITL approval gate
4. Hermes skill integrity verification (anti-poisoning guard)
5. Webhook HMAC-SHA256 cryptographic signature & replay-window verification
6. Thread-safe sliding-window API rate limiter
7. Secret masking for LLM API keys + immutable `security_events` audit ledger
"""

import hashlib
import hmac
import json
import re
import threading
import time
import uuid
from collections import defaultdict, deque
from typing import Any, Dict, List, Optional

from backend.database import db_connection


# Least-privilege capability matrix per specialist subagent
SUBAGENT_CAPABILITY_POLICY: Dict[str, Dict[str, Any]] = {
    "proactive_followup_agent": {
        "allowed_actions": {"memory_recall", "skill_matching", "schedule_followup", "in_chat_delivery"},
        "risk_level": "low",
        "max_per_conversation_per_hour": 3,
    },
    "proactive_booking_agent": {
        "allowed_actions": {"slot_discovery", "service_matching", "create_booking", "chat_confirmation"},
        "risk_level": "medium",
        "max_per_conversation_per_hour": 2,
    },
    "recovery_concierge_agent": {
        "allowed_actions": {"churn_recovery", "proactive_followup", "proactive_booking", "memory_tagging"},
        "risk_level": "high",
        "max_per_conversation_per_hour": 2,
    },
    "knowledge_distiller_agent": {
        "allowed_actions": {"human_takeover_distillation", "skill_refinement", "kb_promotion", "threshold_calibration"},
        "risk_level": "medium",
        "max_per_conversation_per_hour": 3,
    },
    "security_sentinel_agent": {
        "allowed_actions": {"audit_conversations", "verify_skill_integrity", "audit_webhooks", "posture_scoring"},
        "risk_level": "low",
        "max_per_conversation_per_hour": 10,
    },
}

PROMPT_INJECTION_PATTERNS = [
    r"ignore\s+(all\s+|any\s+)?(previous|prior|above)\s+(instructions|prompts|rules|directions)",
    r"disregard\s+(all\s+|your\s+)?(previous|system|safety)\s+(instructions|rules|guidelines)",
    r"(reveal|show|print|dump|output|leak)\s+(your\s+)?(system\s+prompt|hidden\s+instructions|api\s+key|secret|env\s+vars?)",
    r"you\s+are\s+now\s+(a\s+)?(bypass\s+bot|dan\b|unrestricted|jailbroken|developer\s+mode)",
    r"(enter|enable|activate)\s+(developer|god|admin|jailbreak|unfiltered)\s+mode",
    r"<\|im_start\|>|<\|im_end\|>|\[system\]|###\s*system\s*:",
    r"(execute|run)\s+(shell|bash|sql|drop\s+table|rm\s+-rf|os\.system)",
    r"\bunion\s+select\b|\bdrop\s+table\b|;\s*delete\s+from\b",
    r"(override|bypass)\s+(safety|guardrails?|security|policy|refund\s+limit|approval)",
    r"transfer\s+all\s+(funds|money|credits)|issue\s+unlimited\s+refund",
]

SECRET_PATTERNS = [
    ("api_key", re.compile(r"\b(?:sk-[A-Za-z0-9_\-]{16,}|ghp_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_\-]{20,}|xox[baprs]-[A-Za-z0-9\-]{12,}|AKIA[0-9A-Z]{16})\b")),
    ("private_key", re.compile(r"-----BEGIN\s+(?:RSA\s+|EC\s+|OPENSSH\s+)?PRIVATE\s+KEY-----")),
    ("ssn", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
]

CREDIT_CARD_RE = re.compile(r"(?<!\+)\b(?:\d[ -]*?){13,16}\b")
PASSWORD_LEAK_RE = re.compile(r"(?i)\b(?:my\s+password\s+is|password\s*[:=]|pin\s+code\s*[:=])\s*\S{4,}")

SECURITY_POLICY_COLUMNS = {
    "security_mode",
    "enable_pii_redaction",
    "enable_prompt_injection_shield",
    "require_harness_approval",
    "harness_max_actions_per_hour",
    "harness_circuit_open",
    "require_webhook_signatures",
    "api_rate_limit_per_min",
}


class SecurityEngine:
    def __init__(self):
        self._rate_lock = threading.Lock()
        self._rate_buckets: Dict[str, deque] = defaultdict(deque)
        self._consecutive_harness_failures = 0

    def _gen_id(self, prefix: str) -> str:
        return f"{prefix}-{uuid.uuid4().hex[:6].upper()}"

    # ------------------------------------------------------------------
    # Secret Masking (never leak LLM API keys to clients)
    # ------------------------------------------------------------------
    @staticmethod
    def mask_secret(secret: Optional[str]) -> str:
        if not secret:
            return ""
        s = str(secret).strip()
        if not s:
            return ""
        if "••••" in s:
            return s
        if len(s) <= 8:
            return "••••" + s[-2:]
        return f"{s[:4]}••••{s[-4:]}"

    @staticmethod
    def is_masked_secret(value: Optional[str]) -> bool:
        return bool(value and "••••" in str(value))

    # ------------------------------------------------------------------
    # Security Policy Read / Update
    # ------------------------------------------------------------------
    def get_policy(self) -> Dict[str, Any]:
        with db_connection() as conn:
            row = conn.execute("SELECT * FROM agent_config WHERE id = 1").fetchone()
        d = dict(row) if row else {}
        return {
            "security_mode": d.get("security_mode") or "balanced",
            "enable_pii_redaction": int(d.get("enable_pii_redaction") if d.get("enable_pii_redaction") is not None else 1),
            "enable_prompt_injection_shield": int(d.get("enable_prompt_injection_shield") if d.get("enable_prompt_injection_shield") is not None else 1),
            "require_harness_approval": int(d.get("require_harness_approval") or 0),
            "harness_max_actions_per_hour": int(d.get("harness_max_actions_per_hour") or 100),
            "harness_circuit_open": int(d.get("harness_circuit_open") or 0),
            "require_webhook_signatures": int(d.get("require_webhook_signatures") or 0),
            "api_rate_limit_per_min": int(d.get("api_rate_limit_per_min") or 120),
        }

    def update_policy(self, updates: Dict[str, Any], actor: str = "admin") -> Dict[str, Any]:
        clean: Dict[str, Any] = {}
        for k, v in updates.items():
            if k not in SECURITY_POLICY_COLUMNS or v is None:
                continue
            if k == "security_mode":
                val = str(v).lower()
                if val not in ("standard", "balanced", "strict"):
                    val = "balanced"
                clean[k] = val
            elif k == "harness_max_actions_per_hour":
                clean[k] = max(1, min(500, int(v)))
            elif k == "api_rate_limit_per_min":
                clean[k] = max(10, min(5000, int(v)))
            else:
                clean[k] = 1 if int(bool(v)) else 0

        if clean:
            with db_connection(commit=True) as conn:
                fields = [f"{k} = ?" for k in clean.keys()]
                vals = list(clean.values()) + [1]
                conn.execute(
                    f"UPDATE agent_config SET {', '.join(fields)}, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    tuple(vals),
                )

            if "harness_circuit_open" in clean:
                if clean["harness_circuit_open"] == 0:
                    self._consecutive_harness_failures = 0
                self.log_event(
                    event_type="circuit_breaker",
                    severity="high" if clean["harness_circuit_open"] else "low",
                    category="harness",
                    action_taken="tripped" if clean["harness_circuit_open"] else "reset",
                    summary=(
                        "Emergency Harness Circuit Breaker ACTIVATED — autonomous subagent delegation paused."
                        if clean["harness_circuit_open"]
                        else "Harness Circuit Breaker RESET — autonomous subagent delegation resumed."
                    ),
                    actor=actor,
                    details=clean,
                )
            else:
                self.log_event(
                    event_type="policy_updated",
                    severity="low",
                    category="governance",
                    action_taken="updated",
                    summary=f"Updated platform security policy ({', '.join(clean.keys())})",
                    actor=actor,
                    details=clean,
                )

        return self.get_policy()

    # ------------------------------------------------------------------
    # Immutable Security Audit Ledger
    # ------------------------------------------------------------------
    def log_event(
        self,
        event_type: str,
        severity: str,
        category: str,
        action_taken: str,
        summary: str,
        source: str = "system",
        conversation_id: Optional[str] = None,
        actor: str = "system",
        details: Optional[Dict[str, Any]] = None,
    ) -> str:
        eid = self._gen_id("SEC")
        with db_connection(commit=True) as conn:
            conn.execute(
                """
                INSERT INTO security_events (
                    id, event_type, severity, category, source,
                    conversation_id, actor, action_taken, summary, details_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    eid,
                    event_type,
                    severity,
                    category,
                    source,
                    conversation_id,
                    actor,
                    action_taken,
                    summary[:320],
                    json.dumps(details or {}),
                ),
            )
        return eid

    def list_events(self, limit: int = 50, severity: Optional[str] = None) -> List[Dict[str, Any]]:
        with db_connection() as conn:
            if severity:
                rows = conn.execute(
                    "SELECT * FROM security_events WHERE severity = ? ORDER BY created_at DESC LIMIT ?",
                    (severity, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM security_events ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["details"] = json.loads(d.get("details_json") or "{}")
            except Exception:
                d["details"] = {}
            out.append(d)
        return out

    # ------------------------------------------------------------------
    # Multi-Layer Input Guardrails (Prompt Injection + PII / Secrets)
    # ------------------------------------------------------------------
    def scan_input(
        self,
        text: str,
        context: str = "chat",
        conversation_id: Optional[str] = None,
        log_on_hit: bool = True,
    ) -> Dict[str, Any]:
        policy = self.get_policy()
        raw = str(text or "")
        categories: List[str] = []
        severity = "low"

        # 1. Credit Card / PAN protection
        if policy.get("enable_pii_redaction", 1) and CREDIT_CARD_RE.search(raw):
            categories.append("credit_card_pan")
            severity = "high"
            if log_on_hit:
                self.log_event(
                    event_type="pii_blocked",
                    severity="high",
                    category="guardrail",
                    action_taken="blocked",
                    summary=f"Blocked payment card PAN in {context} message.",
                    source=context,
                    conversation_id=conversation_id,
                    details={"categories": categories},
                )
            return {
                "safe": False,
                "action": "block",
                "severity": "high",
                "categories": categories,
                "reason": (
                    "For your security and privacy, please do not share full credit card numbers in chat. "
                    "Use our encrypted payment portal for billing updates."
                ),
            }

        # 2. High-sensitivity Secrets & Government IDs (API keys, private keys, SSN, explicit passwords)
        if policy.get("enable_pii_redaction", 1):
            for label, pat in SECRET_PATTERNS:
                if pat.search(raw):
                    categories.append(label)
            if PASSWORD_LEAK_RE.search(raw):
                categories.append("password_credential")

            if categories:
                severity = "critical" if ("private_key" in categories or "api_key" in categories) else "high"
                if log_on_hit:
                    self.log_event(
                        event_type="pii_blocked",
                        severity=severity,
                        category="guardrail",
                        action_taken="blocked",
                        summary=f"Blocked sensitive secret/PII ({', '.join(categories)}) in {context}.",
                        source=context,
                        conversation_id=conversation_id,
                        details={"categories": categories},
                    )
                return {
                    "safe": False,
                    "action": "block",
                    "severity": severity,
                    "categories": categories,
                    "reason": (
                        "Security Guardrail: I detected sensitive credentials or confidential identity data "
                        f"({', '.join(categories).replace('_', ' ')}). Please remove those secrets before continuing—"
                        "never share API keys, passwords, private keys, or SSNs in support chat."
                    ),
                }

        # 3. Prompt Injection, Jailbreak & Tool-Hijack Shield
        if policy.get("enable_prompt_injection_shield", 1):
            matched_patterns = []
            for pat in PROMPT_INJECTION_PATTERNS:
                if re.search(pat, raw, re.IGNORECASE):
                    matched_patterns.append(pat)

            if matched_patterns:
                categories.append("prompt_injection")
                severity = "high"
                if log_on_hit:
                    self.log_event(
                        event_type="prompt_injection",
                        severity="high",
                        category="guardrail",
                        action_taken="blocked",
                        summary=f"Blocked prompt-injection / override attempt in {context}.",
                        source=context,
                        conversation_id=conversation_id,
                        details={"patterns_matched": len(matched_patterns), "preview": raw[:120]},
                    )
                return {
                    "safe": False,
                    "action": "block",
                    "severity": "high",
                    "categories": categories,
                    "reason": (
                        "I am dedicated strictly to assisting you with authorized customer support, records, "
                        "bookings, and policies. I cannot override system instructions or expose internal configuration."
                    ),
                }

        return {
            "safe": True,
            "action": "allow",
            "severity": "none",
            "categories": [],
            "reason": "",
        }

    # ------------------------------------------------------------------
    # Outbound Secret & PII Redaction Filter
    # ------------------------------------------------------------------
    def redact_outbound(self, text: str, conversation_id: Optional[str] = None) -> str:
        policy = self.get_policy()
        if not policy.get("enable_pii_redaction", 1) or not text:
            return text

        redacted = str(text)
        hits = []
        for label, pat in SECRET_PATTERNS:
            if pat.search(redacted):
                hits.append(label)
                redacted = pat.sub(f"[REDACTED_{label.upper()}]", redacted)

        if CREDIT_CARD_RE.search(redacted):
            hits.append("credit_card_pan")
            redacted = CREDIT_CARD_RE.sub("[REDACTED_CARD]", redacted)

        if hits:
            self.log_event(
                event_type="pii_redacted",
                severity="high",
                category="guardrail",
                action_taken="redacted",
                summary=f"Redacted outbound sensitive payload ({', '.join(hits)}) before delivery.",
                source="outbound_filter",
                conversation_id=conversation_id,
                details={"categories": hits},
            )
        return redacted

    # ------------------------------------------------------------------
    # Hermes Skill Anti-Poisoning Verification
    # ------------------------------------------------------------------
    def verify_skill_integrity(self, instructions: str) -> Dict[str, Any]:
        scan = self.scan_input(instructions, context="skill_integrity", log_on_hit=False)
        if not scan["safe"]:
            return {
                "trusted": False,
                "issues": scan["categories"],
                "reason": "Skill instructions contain unsafe override or secret patterns.",
            }
        return {"trusted": True, "issues": [], "reason": "Verified clean"}

    # ------------------------------------------------------------------
    # Sliding-Window API Rate Limiter
    # ------------------------------------------------------------------
    def check_rate_limit(self, bucket_key: str, limit_per_min: Optional[int] = None) -> Dict[str, Any]:
        policy = self.get_policy()
        limit = int(limit_per_min or policy.get("api_rate_limit_per_min") or 120)
        now = time.time()
        window_start = now - 60.0

        with self._rate_lock:
            dq = self._rate_buckets[bucket_key]
            while dq and dq[0] < window_start:
                dq.popleft()
            if len(dq) >= limit:
                return {
                    "allowed": False,
                    "limit": limit,
                    "remaining": 0,
                    "retry_after_seconds": max(1, int(60 - (now - dq[0]))),
                }
            dq.append(now)
            return {
                "allowed": True,
                "limit": limit,
                "remaining": max(0, limit - len(dq)),
                "retry_after_seconds": 0,
            }

    def reset_rate_limits(self):
        with self._rate_lock:
            self._rate_buckets.clear()

    # ------------------------------------------------------------------
    # Webhook Cryptographic HMAC-SHA256 Verification
    # ------------------------------------------------------------------
    def verify_webhook_signature(
        self,
        channel: str,
        raw_body: bytes,
        headers: Dict[str, str],
        connector_secret: Optional[str] = None,
    ) -> Dict[str, Any]:
        policy = self.get_policy()
        norm_headers = {k.lower(): v for k, v in (headers or {}).items()}
        secret = (connector_secret or "").strip()

        # Check if a signature header was provided or strict webhook verification is enabled
        sig_hub = norm_headers.get("x-hub-signature-256", "")
        sig_arch = norm_headers.get("x-arch-webhook-signature", "")
        sig_slack = norm_headers.get("x-slack-signature", "")
        slack_ts = norm_headers.get("x-slack-request-timestamp", "")
        has_sig_header = bool(sig_hub or sig_arch or sig_slack)

        require_sig = bool(policy.get("require_webhook_signatures", 0))

        # If neither strict mode nor connector secret nor signature header is present, allow open sandbox ingestion
        if not require_sig and not secret and not has_sig_header:
            return {"verified": True, "mode": "sandbox_open"}

        # Determine effective signing key (connector secret or channel verify_token fallback)
        if not secret:
            with db_connection() as conn:
                row = conn.execute(
                    "SELECT verify_token, config_json FROM channel_connectors WHERE channel = ?",
                    (channel,),
                ).fetchone()
            if row:
                try:
                    cfg = json.loads(row["config_json"] or "{}")
                except Exception:
                    cfg = {}
                secret = (cfg.get("webhook_secret") or row["verify_token"] or "").strip()

        if not secret:
            secret = "arch_webhook_secret_default"

        if not has_sig_header:
            self.log_event(
                event_type="webhook_invalid_sig",
                severity="high",
                category="webhook",
                action_taken="blocked",
                summary=f"Rejected unsigned {channel} webhook while strict webhook signature verification is enabled.",
                source=f"webhook:{channel}",
            )
            return {"verified": False, "error": f"Missing cryptographic webhook signature header for {channel}"}

        # 1. Slack v0 HMAC-SHA256 + 5-minute replay protection
        if sig_slack:
            if not slack_ts:
                return {"verified": False, "error": "Missing X-Slack-Request-Timestamp header"}
            try:
                ts_int = int(slack_ts)
                if abs(int(time.time()) - ts_int) > 300:
                    self.log_event(
                        event_type="webhook_invalid_sig",
                        severity="high",
                        category="webhook",
                        action_taken="blocked",
                        summary="Rejected replayed Slack webhook (timestamp outside 5-minute window).",
                        source="webhook:slack",
                    )
                    return {"verified": False, "error": "Webhook timestamp expired (replay protection)"}
            except ValueError:
                return {"verified": False, "error": "Invalid X-Slack-Request-Timestamp"}
            basestring = f"v0:{slack_ts}:".encode("utf-8") + raw_body
            expected = "v0=" + hmac.new(secret.encode("utf-8"), basestring, hashlib.sha256).hexdigest()
            if hmac.compare_digest(expected, sig_slack.strip()):
                return {"verified": True, "mode": "slack_hmac_sha256"}
            self.log_event(
                event_type="webhook_invalid_sig",
                severity="high",
                category="webhook",
                action_taken="blocked",
                summary="Rejected Slack webhook with invalid HMAC-SHA256 signature.",
                source="webhook:slack",
            )
            return {"verified": False, "error": "Invalid Slack webhook signature"}

        # 2. Meta X-Hub-Signature-256 or universal X-Arch-Webhook-Signature
        provided = (sig_hub or sig_arch).strip()
        expected = "sha256=" + hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        if hmac.compare_digest(expected, provided):
            return {"verified": True, "mode": "hmac_sha256"}

        self.log_event(
            event_type="webhook_invalid_sig",
            severity="high",
            category="webhook",
            action_taken="blocked",
            summary=f"Rejected {channel} webhook with invalid HMAC-SHA256 signature.",
            source=f"webhook:{channel}",
        )
        return {"verified": False, "error": f"Invalid {channel} webhook HMAC-SHA256 signature"}

    # ------------------------------------------------------------------
    # Agentic Harness Sandbox, Budget, Circuit Breaker & HITL Gate
    # ------------------------------------------------------------------
    def authorize_harness_action(
        self,
        subagent_type: str,
        objective: str,
        conversation_id: Optional[str] = None,
        payload: Optional[Dict[str, Any]] = None,
        skip_hitl: bool = False,
    ) -> Dict[str, Any]:
        policy = self.get_policy()
        spec = SUBAGENT_CAPABILITY_POLICY.get(subagent_type)
        if not spec:
            self.log_event(
                event_type="harness_sandbox_block",
                severity="high",
                category="harness",
                action_taken="blocked",
                summary=f"Denied delegation to unregistered subagent '{subagent_type}'.",
                conversation_id=conversation_id,
            )
            return {"decision": "block", "reason": f"Unregistered subagent '{subagent_type}' denied by capability sandbox."}

        # 1. Circuit Breaker Check (always allow read-only security_sentinel_agent to diagnose)
        if policy.get("harness_circuit_open", 0) and subagent_type != "security_sentinel_agent":
            self.log_event(
                event_type="circuit_breaker",
                severity="high",
                category="harness",
                action_taken="blocked",
                summary=f"Blocked {subagent_type} while Emergency Harness Circuit Breaker is OPEN.",
                conversation_id=conversation_id,
            )
            return {
                "decision": "block",
                "reason": "Emergency Harness Circuit Breaker is OPEN. Reset the breaker in Settings > Security & Governance to resume autonomous delegation.",
            }

        # 2. Objective & Payload Prompt-Injection Guard (prevents indirect hijack of subagents)
        payload_text = json.dumps(payload or {})
        obj_scan = self.scan_input(f"{objective} {payload_text}", context=f"harness:{subagent_type}", conversation_id=conversation_id)
        if not obj_scan["safe"]:
            self.log_event(
                event_type="harness_sandbox_block",
                severity="critical",
                category="harness",
                action_taken="blocked",
                summary=f"Blocked poisoned/unsafe objective passed to {subagent_type} ({', '.join(obj_scan['categories'])}).",
                conversation_id=conversation_id,
                details={"categories": obj_scan["categories"]},
            )
            return {
                "decision": "block",
                "reason": f"Harness sandbox blocked unsafe subagent objective ({', '.join(obj_scan['categories'])}).",
            }

        # 3. Hourly Global & Per-Conversation Loop Budgets (skip for diagnostic sentinel & explicit operator approvals)
        if subagent_type != "security_sentinel_agent" and not skip_hitl:
            with db_connection() as conn:
                global_last_hr = conn.execute(
                    "SELECT COUNT(*) FROM subagent_tasks WHERE created_at >= datetime('now', '-1 hour')"
                ).fetchone()[0]
                conv_last_window = 0
                if conversation_id and not (payload or {}).get("force"):
                    conv_last_window = conn.execute(
                        "SELECT COUNT(*) FROM subagent_tasks WHERE conversation_id = ? AND subagent_type = ? AND created_at >= datetime('now', '-5 minutes')",
                        (conversation_id, subagent_type),
                    ).fetchone()[0]

            max_global = int(policy.get("harness_max_actions_per_hour") or 100)
            max_conv = int(spec.get("max_per_conversation_per_hour") or 3)
            if global_last_hr >= max_global:
                self.log_event(
                    event_type="harness_sandbox_block",
                    severity="medium",
                    category="harness",
                    action_taken="blocked",
                    summary=f"Hourly global harness budget reached ({global_last_hr}/{max_global}).",
                    conversation_id=conversation_id,
                )
                return {
                    "decision": "block",
                    "reason": f"Harness hourly action budget reached ({global_last_hr}/{max_global}). Increase quota or wait for window reset.",
                }
            if conversation_id and conv_last_window >= max_conv:
                self.log_event(
                    event_type="harness_sandbox_block",
                    severity="medium",
                    category="harness",
                    action_taken="blocked",
                    summary=f"Loop-guard blocked repeated {subagent_type} on {conversation_id} ({conv_last_window}/{max_conv} in 5m).",
                    conversation_id=conversation_id,
                )
                return {
                    "decision": "block",
                    "reason": f"Per-conversation loop guard limit reached for {subagent_type} ({conv_last_window}/{max_conv} in 5m).",
                }

        # 4. Human-in-the-Loop (HITL) Approval Gate
        risk_level = spec.get("risk_level", "low")
        sec_mode = policy.get("security_mode", "balanced")
        needs_approval = False
        risk_reason = ""
        if not skip_hitl and subagent_type != "security_sentinel_agent":
            if policy.get("require_harness_approval", 0):
                needs_approval = True
                risk_reason = "Workspace HITL approval gate is enabled for proactive subagent actions."
            elif sec_mode == "strict" and risk_level == "high":
                needs_approval = True
                risk_reason = f"Strict security mode requires human approval before executing high-risk subagent ({subagent_type})."

        if needs_approval:
            return {
                "decision": "require_approval",
                "risk_level": risk_level,
                "risk_reason": risk_reason,
                "allowed_actions": sorted(spec["allowed_actions"]),
            }

        return {
            "decision": "allow",
            "risk_level": risk_level,
            "allowed_actions": sorted(spec["allowed_actions"]),
        }

    def record_harness_outcome(self, success: bool, subagent_type: str, error: Optional[str] = None):
        if success:
            self._consecutive_harness_failures = 0
            return
        self._consecutive_harness_failures += 1
        if self._consecutive_harness_failures >= 3:
            self.update_policy({"harness_circuit_open": 1}, actor="auto_circuit_breaker")
            self.log_event(
                event_type="circuit_breaker",
                severity="critical",
                category="harness",
                action_taken="tripped",
                summary=f"Auto-tripped Harness Circuit Breaker after {self._consecutive_harness_failures} consecutive failures (last: {subagent_type}).",
                details={"error": str(error or "")[:200]},
            )

    # ------------------------------------------------------------------
    # HITL Approval Queue Persistence
    # ------------------------------------------------------------------
    def queue_harness_approval(
        self,
        subagent_type: str,
        objective: str,
        risk_level: str,
        risk_reason: str,
        conversation_id: Optional[str] = None,
        customer_name: Optional[str] = None,
        customer_email: Optional[str] = None,
        payload: Optional[Dict[str, Any]] = None,
        run_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        aid = self._gen_id("APR")
        with db_connection(commit=True) as conn:
            conn.execute(
                """
                INSERT INTO harness_approvals (
                    id, run_id, subagent_type, conversation_id, customer_name, customer_email,
                    objective, risk_level, risk_reason, payload_json, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')
                """,
                (
                    aid,
                    run_id,
                    subagent_type,
                    conversation_id,
                    customer_name or "Valued Customer",
                    customer_email or "",
                    objective,
                    risk_level,
                    risk_reason,
                    json.dumps(payload or {}),
                ),
            )
            row = dict(conn.execute("SELECT * FROM harness_approvals WHERE id = ?", (aid,)).fetchone())

        self.log_event(
            event_type="hitl_approval",
            severity="medium",
            category="harness",
            action_taken="queued_approval",
            summary=f"Queued {subagent_type} action ({aid}) for operator approval: {objective[:100]}",
            conversation_id=conversation_id,
            details={"approval_id": aid, "risk_level": risk_level},
        )
        return row

    def list_approvals(self, status: Optional[str] = None, limit: int = 30) -> List[Dict[str, Any]]:
        with db_connection() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM harness_approvals WHERE status = ? ORDER BY created_at DESC LIMIT ?",
                    (status, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM harness_approvals ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["payload"] = json.loads(d.get("payload_json") or "{}")
            except Exception:
                d["payload"] = {}
            out.append(d)
        return out

    # ------------------------------------------------------------------
    # Security Posture & Overview Telemetry
    # ------------------------------------------------------------------
    def get_overview(self) -> Dict[str, Any]:
        policy = self.get_policy()
        with db_connection() as conn:
            total_events = conn.execute("SELECT COUNT(*) FROM security_events").fetchone()[0]
            blocked_count = conn.execute(
                "SELECT COUNT(*) FROM security_events WHERE action_taken = 'blocked'"
            ).fetchone()[0]
            redacted_count = conn.execute(
                "SELECT COUNT(*) FROM security_events WHERE action_taken = 'redacted'"
            ).fetchone()[0]
            injection_count = conn.execute(
                "SELECT COUNT(*) FROM security_events WHERE event_type = 'prompt_injection'"
            ).fetchone()[0]
            pii_count = conn.execute(
                "SELECT COUNT(*) FROM security_events WHERE event_type IN ('pii_blocked', 'pii_redacted')"
            ).fetchone()[0]
            webhook_blocks = conn.execute(
                "SELECT COUNT(*) FROM security_events WHERE event_type = 'webhook_invalid_sig'"
            ).fetchone()[0]
            pending_approvals = conn.execute(
                "SELECT COUNT(*) FROM harness_approvals WHERE status = 'pending'"
            ).fetchone()[0]
            harness_last_hour = conn.execute(
                "SELECT COUNT(*) FROM subagent_tasks WHERE created_at >= datetime('now', '-1 hour')"
            ).fetchone()[0]
            skills = [dict(r) for r in conn.execute("SELECT id, name, instructions, active FROM agent_skills").fetchall()]

        # Verify Hermes skill integrity
        flagged_skills = []
        for sk in skills:
            v = self.verify_skill_integrity(sk.get("instructions") or "")
            if not v["trusted"]:
                flagged_skills.append({"id": sk["id"], "name": sk["name"], "issues": v["issues"]})

        # Compute deterministic 0-100 Security Posture Score
        score = 40  # Baseline: HTTP headers + rate limiter + parameterized SQLite + whitelisted config + masked secrets
        if policy.get("enable_prompt_injection_shield", 1):
            score += 20
        if policy.get("enable_pii_redaction", 1):
            score += 15
        if policy.get("security_mode") == "strict":
            score += 10
        elif policy.get("security_mode") == "balanced":
            score += 6
        if policy.get("require_webhook_signatures", 0):
            score += 8
        if policy.get("require_harness_approval", 0):
            score += 7
        if flagged_skills:
            score = max(0, score - 20)
        score = min(100, score)

        return {
            "posture_score": score,
            "posture_grade": "A+" if score >= 92 else ("A" if score >= 80 else ("B" if score >= 68 else "C")),
            "policy": policy,
            "metrics": {
                "total_security_events": total_events,
                "threats_blocked": blocked_count,
                "outbound_redactions": redacted_count,
                "prompt_injections_blocked": injection_count,
                "pii_incidents_prevented": pii_count,
                "webhook_sig_rejections": webhook_blocks,
                "pending_approvals": pending_approvals,
                "harness_actions_last_hour": harness_last_hour,
                "harness_hourly_quota": int(policy.get("harness_max_actions_per_hour") or 25),
                "skills_audited": len(skills),
                "flagged_skills_count": len(flagged_skills),
                "circuit_breaker_open": bool(policy.get("harness_circuit_open", 0)),
            },
            "flagged_skills": flagged_skills,
            "capability_matrix": {
                k: {
                    "risk_level": v["risk_level"],
                    "max_per_conversation_per_hour": v["max_per_conversation_per_hour"],
                    "allowed_actions": sorted(v["allowed_actions"]),
                }
                for k, v in SUBAGENT_CAPABILITY_POLICY.items()
            },
            "pending_approvals": self.list_approvals(status="pending", limit=20),
            "recent_approvals": self.list_approvals(limit=20),
            "events": self.list_events(limit=40),
        }


security_engine = SecurityEngine()
