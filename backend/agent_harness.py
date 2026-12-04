# backend/agent_harness.py
import json
import uuid
from datetime import datetime, timedelta
from backend.database import db_connection
from backend.booking_engine import booking_engine
from backend.followup_engine import followup_engine
from backend.self_learning import self_learning_engine
from backend.security import security_engine


SUBAGENT_SPECS = {
    "proactive_followup_agent": {
        "type": "proactive_followup_agent",
        "role_title": "Proactive Follow-Up Subagent",
        "description": "Monitors orders, escalations, and conversations to schedule personalized, memory-grounded follow-up check-ins before customers have to chase.",
        "capabilities": ["memory_recall", "skill_matching", "schedule_followup", "in_chat_delivery"],
    },
    "proactive_booking_agent": {
        "type": "proactive_booking_agent",
        "role_title": "Proactive Booking Subagent",
        "description": "Detects high-value consultation, onboarding, sizing, or technical needs, scans open slots, proactively books the optimal appointment, and notifies the customer in chat.",
        "capabilities": ["slot_discovery", "service_matching", "create_booking", "chat_confirmation"],
    },
    "recovery_concierge_agent": {
        "type": "recovery_concierge_agent",
        "role_title": "Recovery Concierge Subagent",
        "description": "Intervenes on low-CSAT or high-friction escalations by coordinating both a priority check-in follow-up and an executive specialist booking.",
        "capabilities": ["churn_recovery", "proactive_followup", "proactive_booking", "memory_tagging"],
    },
    "knowledge_distiller_agent": {
        "type": "knowledge_distiller_agent",
        "role_title": "Skill & Knowledge Distiller Subagent",
        "description": "Runs the Hermes closed self-learning loop to distill human resolutions into versioned procedural skills, promote KB chunks, and calibrate thresholds.",
        "capabilities": ["human_takeover_distillation", "skill_refinement", "kb_promotion", "threshold_calibration"],
    },
    "security_sentinel_agent": {
        "type": "security_sentinel_agent",
        "role_title": "Security & Compliance Sentinel Subagent",
        "description": "Audits Hermes skills against prompt poisoning, scans recent transcripts for unmitigated secrets/PII, checks webhook security, and updates the Security Posture Score.",
        "capabilities": ["audit_conversations", "verify_skill_integrity", "audit_webhooks", "posture_scoring"],
    },
}


class AgenticHarness:
    """
    Foundational Agentic Proactive Customer Support Harness:
    - DeepAgents-inspired explicit task planning (`harness_runs.plan_json`)
    - Isolated specialist subagent delegation (`subagent_tasks`) for proactive follow-ups,
      proactive appointment booking, churn recovery, and knowledge distillation
    - Tightly fused with the Hermes-inspired `self_learning_engine` (skills, episodic memory,
      closed self-improvement loop)
    """

    def _gen_id(self, prefix: str) -> str:
        return f"{prefix}-{uuid.uuid4().hex[:6].upper()}"

    def _get_config(self) -> dict:
        with db_connection() as conn:
            row = conn.execute("SELECT * FROM agent_config WHERE id = 1").fetchone()
        return dict(row) if row else {
            "enable_proactive_harness": 1,
            "enable_self_learning": 1,
            "enable_booking_tool": 1,
            "enable_followup_tool": 1,
        }

    # ------------------------------------------------------------------
    # Explicit Plan & Run Ledger (DeepAgents Pattern)
    # ------------------------------------------------------------------
    def create_run(
        self,
        trigger_type: str,
        goal: str,
        plan_steps: list,
        conversation_id: str = None,
        skills_applied: list = None,
    ) -> str:
        run_id = self._gen_id("RUN")
        with db_connection(commit=True) as conn:
            conn.execute(
                """
                INSERT INTO harness_runs (
                    id, trigger_type, conversation_id, goal, plan_json,
                    status, skills_applied_json, subagents_spawned
                ) VALUES (?, ?, ?, ?, ?, 'running', ?, 0)
                """,
                (
                    run_id,
                    trigger_type,
                    conversation_id,
                    goal,
                    json.dumps(plan_steps),
                    json.dumps(skills_applied or []),
                ),
            )
        return run_id

    def update_run(
        self,
        run_id: str,
        plan_steps: list = None,
        status: str = None,
        summary: str = None,
        skills_applied: list = None,
        subagents_spawned: int = None,
    ):
        fields = []
        values = []
        if plan_steps is not None:
            fields.append("plan_json = ?")
            values.append(json.dumps(plan_steps))
        if status is not None:
            fields.append("status = ?")
            values.append(status)
            if status in ("completed", "failed"):
                fields.append("completed_at = CURRENT_TIMESTAMP")
        if summary is not None:
            fields.append("summary = ?")
            values.append(summary)
        if skills_applied is not None:
            fields.append("skills_applied_json = ?")
            values.append(json.dumps(skills_applied))
        if subagents_spawned is not None:
            fields.append("subagents_spawned = ?")
            values.append(int(subagents_spawned))

        if not fields:
            return
        values.append(run_id)
        with db_connection(commit=True) as conn:
            conn.execute(f"UPDATE harness_runs SET {', '.join(fields)} WHERE id = ?", tuple(values))

    # ------------------------------------------------------------------
    # Subagent Helper Utilities
    # ------------------------------------------------------------------
    def _resolve_customer_context(self, conversation_id: str = None, customer_name: str = None, customer_email: str = None):
        conv = None
        recent_messages = []
        if conversation_id:
            with db_connection() as conn:
                c_row = conn.execute("SELECT * FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
                if c_row:
                    conv = dict(c_row)
                m_rows = conn.execute(
                    "SELECT sender, content, created_at FROM messages WHERE conversation_id = ? ORDER BY id DESC LIMIT 6",
                    (conversation_id,),
                ).fetchall()
                recent_messages = [dict(r) for r in reversed(m_rows)]

        resolved_name = customer_name or (conv["customer_name"] if conv and conv.get("customer_name") else "Valued Customer")
        resolved_email = customer_email or (conv["customer_email"] if conv and conv.get("customer_email") else "")
        return {
            "conversation": conv,
            "customer_name": resolved_name,
            "customer_email": resolved_email,
            "recent_messages": recent_messages,
        }

    def _infer_service_id(self, text: str, explicit_service: str = None) -> str:
        if explicit_service:
            return explicit_service
        lower = (text or "").lower()
        # Dynamically score all active bookable services across any industry first
        services = booking_engine.list_services()
        best_svc = None
        best_score = 0
        for svc in services:
            hay = f"{svc.get('name', '')} {svc.get('description', '')} {svc.get('specialist_team', '')}".lower()
            words = [w for w in hay.replace("/", " ").replace("-", " ").split() if len(w) >= 4]
            score = sum(2 for w in set(words) if w in lower)
            if score > best_score:
                best_score = score
                best_svc = svc["id"]
        if best_svc and best_score >= 2:
            return best_svc

        if any(k in lower for k in ["sdk", "api", "flutter", "react", "kotlin", "swift", "integrat", "tech", "webhook", "bug"]):
            return "SVC-TECH"
        if any(k in lower for k in ["enterprise", "vip", "architect", "sla", "executive", "frustrated", "unhappy", "recovery", "manager", "supervisor"]):
            return "SVC-VIP"
        if any(k in lower for k in ["size", "sizing", "fit", "hoodie", "apparel", "exchange", "shirt", "wear"]):
            return "SVC-FIT"
        return services[0]["id"] if services else "SVC-DEMO"

    def _find_next_open_slot(self, service_id: str, preferred_date: str = None, preferred_time: str = None):
        start_dt = datetime.now() + timedelta(days=1)
        if preferred_date:
            try:
                start_dt = datetime.strptime(preferred_date, "%Y-%m-%d")
            except Exception:
                pass

        for day_offset in range(0, 7):
            candidate_date = (start_dt + timedelta(days=day_offset)).strftime("%Y-%m-%d")
            slots_info = booking_engine.get_available_slots(booking_date=candidate_date, service_id=service_id)
            open_slots = slots_info.get("available_slots", [])
            if preferred_time and preferred_time in open_slots:
                return candidate_date, preferred_time, slots_info.get("service", {})
            if open_slots:
                return candidate_date, open_slots[0], slots_info.get("service", {})
        return None, None, {}

    def _inject_proactive_chat_note(self, conversation_id: str, content: str, tool_meta: dict):
        if not conversation_id:
            return False
        with db_connection(commit=True) as conn:
            conv_row = conn.execute(
                "SELECT id, channel, external_handle, customer_email, unified_customer_id FROM conversations WHERE id = ?",
                (conversation_id,),
            ).fetchone()
            if not conv_row:
                return False
            conv = dict(conv_row)
            ch = conv["channel"] or "web_widget"
            conn.execute(
                """
                INSERT INTO messages (conversation_id, sender, content, channel, direction, tool_call_json, confidence_score)
                VALUES (?, 'ai_agent', ?, ?, 'outbound', ?, 0.96)
                """,
                (conversation_id, content, ch, json.dumps(tool_meta)),
            )
            conn.execute(
                "UPDATE conversations SET total_messages = total_messages + 1, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (conversation_id,),
            )

        if ch in ("whatsapp", "email", "sms", "instagram", "slack"):
            try:
                from backend.omnichannel import omnichannel_engine
                omnichannel_engine.dispatch_outbound(
                    channel=ch,
                    recipient_handle=conv["external_handle"] or conv["customer_email"] or conversation_id,
                    content=content,
                    conversation_id=conversation_id,
                    customer_id=conv["unified_customer_id"],
                    subject="Proactive Appointment Confirmation",
                )
            except Exception:
                pass
        return True

    # ------------------------------------------------------------------
    # Specialist Subagent Delegation (DeepAgents Pattern)
    # ------------------------------------------------------------------
    def assign_subagent(
        self,
        subagent_type: str,
        objective: str,
        conversation_id: str = None,
        customer_name: str = None,
        customer_email: str = None,
        payload: dict = None,
        run_id: str = None,
        skip_hitl: bool = False,
    ) -> dict:
        """Spawn and execute an isolated specialist subagent task with security sandbox & audit trail."""
        spec = SUBAGENT_SPECS.get(subagent_type)
        if not spec:
            return {"success": False, "error": f"Unknown subagent type '{subagent_type}'."}

        payload = payload or {}
        ctx = self._resolve_customer_context(conversation_id, customer_name, customer_email)
        resolved_name = ctx["customer_name"]
        resolved_email = ctx["customer_email"]

        # Security Sandbox, Circuit Breaker, Objective Injection & HITL Gate
        auth = security_engine.authorize_harness_action(
            subagent_type=subagent_type,
            objective=objective,
            conversation_id=conversation_id,
            payload=payload,
            skip_hitl=skip_hitl,
        )
        if auth["decision"] == "block":
            return {
                "success": False,
                "blocked_by_security": True,
                "error": auth["reason"],
            }
        if auth["decision"] == "require_approval":
            approval = security_engine.queue_harness_approval(
                subagent_type=subagent_type,
                objective=objective,
                risk_level=auth.get("risk_level", "medium"),
                risk_reason=auth.get("risk_reason", "Operator approval required"),
                conversation_id=conversation_id,
                customer_name=resolved_name,
                customer_email=resolved_email,
                payload=payload,
                run_id=run_id,
            )
            return {
                "success": True,
                "status": "awaiting_approval",
                "approval": approval,
                "task": None,
                "summary": f"Action queued for operator approval ({approval['id']}): {objective[:120]}",
            }

        # Create a parent run automatically if invoked directly
        standalone_run = False
        if not run_id:
            standalone_run = True
            run_id = self.create_run(
                trigger_type="manual_mission",
                goal=f"[{spec['role_title']}] {objective}",
                plan_steps=[
                    {"step": "Recall Hermes memories & procedural skills", "status": "done"},
                    {"step": f"Execute {spec['role_title']}", "status": "in_progress"},
                    {"step": "Persist actions & update customer memory", "status": "pending"},
                ],
                conversation_id=conversation_id,
            )

        task_id = self._gen_id("SUB")
        artifact_path = f"workspace/subagents/{task_id.lower()}.md"
        with db_connection(commit=True) as conn:
            conn.execute(
                """
                INSERT INTO subagent_tasks (
                    id, run_id, subagent_type, role_title, conversation_id,
                    customer_name, customer_email, objective, input_payload_json,
                    status, artifact_path
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'running', ?)
                """,
                (
                    task_id,
                    run_id,
                    subagent_type,
                    spec["role_title"],
                    conversation_id,
                    resolved_name,
                    resolved_email,
                    objective,
                    json.dumps(payload),
                    artifact_path,
                ),
            )

        # Recall memories & match skills for this isolated subagent context
        transcript_text = " ".join(m["content"] for m in ctx["recent_messages"])
        combined_context = f"{objective} {transcript_text}".strip()
        recalled_memories = self_learning_engine.recall_memories(
            combined_context,
            subject_key=resolved_email or resolved_name,
            limit=3,
        )
        matched_skills = self_learning_engine.match_skills(combined_context, top_k=2, increment_usage=True)

        actions_taken = []
        result_summary = ""
        task_status = "completed"
        extra_result = {}

        try:
            if subagent_type == "proactive_followup_agent":
                res = self._exec_proactive_followup_subagent(
                    task_id=task_id,
                    objective=objective,
                    conversation_id=conversation_id,
                    customer_name=resolved_name,
                    customer_email=resolved_email,
                    recalled_memories=recalled_memories,
                    matched_skills=matched_skills,
                    payload=payload,
                )
                actions_taken = res["actions"]
                result_summary = res["summary"]
                extra_result = res

            elif subagent_type == "proactive_booking_agent":
                res = self._exec_proactive_booking_subagent(
                    task_id=task_id,
                    objective=objective,
                    conversation_id=conversation_id,
                    customer_name=resolved_name,
                    customer_email=resolved_email,
                    combined_context=combined_context,
                    recalled_memories=recalled_memories,
                    matched_skills=matched_skills,
                    payload=payload,
                )
                actions_taken = res["actions"]
                result_summary = res["summary"]
                extra_result = res

            elif subagent_type == "recovery_concierge_agent":
                res = self._exec_recovery_concierge_subagent(
                    task_id=task_id,
                    objective=objective,
                    conversation_id=conversation_id,
                    customer_name=resolved_name,
                    customer_email=resolved_email,
                    combined_context=combined_context,
                    recalled_memories=recalled_memories,
                    matched_skills=matched_skills,
                    payload=payload,
                )
                actions_taken = res["actions"]
                result_summary = res["summary"]
                extra_result = res

            elif subagent_type == "knowledge_distiller_agent":
                learn_res = self_learning_engine.run_self_improvement_cycle()
                actions_taken.append({
                    "action": "run_self_improvement_cycle",
                    "episodes_created": learn_res["episodes_created"],
                    "skills_upgraded": learn_res["skills_upgraded"],
                    "kb_promoted": learn_res["kb_promoted"],
                })
                result_summary = (
                    f"Completed Hermes self-learning sweep: {learn_res['episodes_created']} episode(s), "
                    f"{learn_res['skills_upgraded']} skill upgrade(s), {learn_res['kb_promoted']} KB promotion(s)."
                )
                extra_result = learn_res

            elif subagent_type == "security_sentinel_agent":
                sec_res = self._exec_security_sentinel_subagent()
                actions_taken = sec_res["actions"]
                result_summary = sec_res["summary"]
                extra_result = sec_res

        except Exception as exc:
            task_status = "failed"
            result_summary = f"Subagent encountered an error: {str(exc)}"
            actions_taken.append({"action": "error", "detail": str(exc)})

        security_engine.record_harness_outcome(
            success=(task_status == "completed"),
            subagent_type=subagent_type,
            error=None if task_status == "completed" else result_summary,
        )

        with db_connection(commit=True) as conn:
            conn.execute(
                """
                UPDATE subagent_tasks
                SET status = ?, actions_taken_json = ?, result_summary = ?, completed_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (task_status, json.dumps(actions_taken), result_summary, task_id),
            )
            conn.execute(
                "UPDATE harness_runs SET subagents_spawned = subagents_spawned + 1 WHERE id = ?",
                (run_id,),
            )
            task_row = dict(conn.execute("SELECT * FROM subagent_tasks WHERE id = ?", (task_id,)).fetchone())

        task_row["actions_taken"] = actions_taken
        task_row["skills_applied"] = [s["name"] for s in matched_skills]
        task_row["memories_recalled"] = len(recalled_memories)

        if standalone_run:
            self.update_run(
                run_id=run_id,
                plan_steps=[
                    {"step": "Recall Hermes memories & procedural skills", "status": "done"},
                    {"step": f"Execute {spec['role_title']}", "status": "done" if task_status == "completed" else "failed"},
                    {"step": "Persist actions & update customer memory", "status": "done" if task_status == "completed" else "failed"},
                ],
                status=task_status,
                summary=result_summary,
                skills_applied=[s["name"] for s in matched_skills],
                subagents_spawned=1,
            )

        return {
            "success": task_status == "completed",
            "task": task_row,
            "run_id": run_id,
            "actions_taken": actions_taken,
            "summary": result_summary,
            "detail": extra_result,
        }

    def _exec_proactive_followup_subagent(
        self,
        task_id: str,
        objective: str,
        conversation_id: str,
        customer_name: str,
        customer_email: str,
        recalled_memories: list,
        matched_skills: list,
        payload: dict,
    ) -> dict:
        actions = []
        force = bool(payload.get("force", False))
        trigger_event = payload.get("trigger_event", "proactive_subagent")
        delay_minutes = int(payload.get("delay_minutes", 15))
        channel = payload.get("channel")
        if not channel and conversation_id:
            with db_connection() as conn:
                crow = conn.execute("SELECT channel FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
            if crow and crow["channel"] in ("whatsapp", "email", "sms", "instagram", "slack"):
                channel = crow["channel"]
        channel = channel or "in_chat"
        deliver_now = bool(payload.get("deliver_immediately", False))

        # Deduplication guard for autonomous scans
        if conversation_id and not force:
            with db_connection() as conn:
                existing = conn.execute(
                    """
                    SELECT id FROM followups
                    WHERE conversation_id = ? AND status = 'scheduled'
                    ORDER BY created_at DESC LIMIT 1
                    """,
                    (conversation_id,),
                ).fetchone()
            if existing:
                return {
                    "actions": [{"action": "deduplicated", "existing_followup_id": existing["id"]}],
                    "summary": f"Skipped duplicate follow-up; {existing['id']} is already scheduled for {customer_name}.",
                    "followup_id": existing["id"],
                    "skipped": True,
                }

        # Craft personalized proactive message using objective + memory + matched skill
        custom_msg = payload.get("message_content")
        if not custom_msg:
            order_ref = payload.get("order_id")
            if order_ref:
                custom_msg = (
                    f"Hi {customer_name}, quick proactive check-in on order {order_ref}: "
                    f"we're keeping an eye on your update ({objective}). Reply anytime if you'd like live carrier help or adjustments!"
                )
            else:
                custom_msg = (
                    f"Hi {customer_name}, following up proactively regarding: {objective}. "
                    f"Everything is being tracked on our side—reply right here if you need anything else!"
                )

        sched = followup_engine.schedule_followup(
            customer_name=customer_name,
            message_content=custom_msg,
            delay_minutes=0 if deliver_now else delay_minutes,
            channel=channel,
            trigger_event=trigger_event,
            conversation_id=conversation_id,
            customer_email=customer_email,
            rule_id=f"SUB:{task_id}",
        )
        fup_id = sched.get("followup_id")
        actions.append({
            "action": "schedule_followup",
            "followup_id": fup_id,
            "delay_minutes": 0 if deliver_now else delay_minutes,
            "channel": channel,
        })

        delivered = False
        if deliver_now and fup_id:
            deliv = followup_engine.deliver_followup(fup_id)
            delivered = bool(deliv.get("success"))
            actions.append({"action": "deliver_followup", "followup_id": fup_id, "delivered_to_chat": deliv.get("delivered_to_chat")})

        # Store Hermes memory
        self_learning_engine.store_memory(
            scope="customer",
            subject_key=customer_email or customer_name,
            content=f"Proactive Follow-Up Subagent queued {fup_id} for {customer_name} ({objective[:100]}).",
            confidence=0.88,
            source_conversation_id=conversation_id,
        )

        summary = (
            f"Scheduled proactive follow-up {fup_id} for {customer_name} via {channel} "
            f"({'delivered immediately' if delivered else f'in {delay_minutes}m'})."
        )
        return {
            "actions": actions,
            "summary": summary,
            "followup_id": fup_id,
            "followup": sched.get("followup"),
            "delivered": delivered,
        }

    def _exec_proactive_booking_subagent(
        self,
        task_id: str,
        objective: str,
        conversation_id: str,
        customer_name: str,
        customer_email: str,
        combined_context: str,
        recalled_memories: list,
        matched_skills: list,
        payload: dict,
    ) -> dict:
        actions = []
        force = bool(payload.get("force", False))

        # Deduplicate active booking for the same conversation unless forced
        if conversation_id and not force:
            with db_connection() as conn:
                existing_bkg = conn.execute(
                    """
                    SELECT id, booking_date, start_time, service_name FROM bookings
                    WHERE conversation_id = ? AND status IN ('confirmed', 'rescheduled')
                    ORDER BY created_at DESC LIMIT 1
                    """,
                    (conversation_id,),
                ).fetchone()
            if existing_bkg:
                return {
                    "actions": [{"action": "deduplicated", "existing_booking_id": existing_bkg["id"]}],
                    "summary": (
                        f"Active booking {existing_bkg['id']} already exists for {customer_name} "
                        f"({existing_bkg['booking_date']} at {existing_bkg['start_time']})."
                    ),
                    "booking_id": existing_bkg["id"],
                    "skipped": True,
                }

        service_id = self._infer_service_id(combined_context, explicit_service=payload.get("service_id"))
        booking_date, start_time, service_info = self._find_next_open_slot(
            service_id=service_id,
            preferred_date=payload.get("booking_date"),
            preferred_time=payload.get("start_time"),
        )
        if not booking_date or not start_time:
            return {
                "actions": [{"action": "slot_search_exhausted", "service_id": service_id}],
                "summary": f"No open slots found over the next 7 days for {service_id}.",
            }

        actions.append({
            "action": "discover_open_slot",
            "service_id": service_id,
            "booking_date": booking_date,
            "start_time": start_time,
        })

        notes = payload.get("notes") or f"Proactively booked by {SUBAGENT_SPECS['proactive_booking_agent']['role_title']} ({task_id}): {objective[:180]}"
        created = booking_engine.create_booking(
            service_id=service_id,
            customer_name=customer_name,
            booking_date=booking_date,
            start_time=start_time,
            customer_email=customer_email,
            notes=notes,
            conversation_id=conversation_id,
            timezone=payload.get("timezone", "UTC"),
        )
        if not created.get("success"):
            return {
                "actions": actions + [{"action": "create_booking_failed", "error": created.get("error")}],
                "summary": created.get("error", "Unable to reserve proactive booking."),
            }

        bkg = created["booking"]
        bkg_id = created["booking_id"]
        actions.append({
            "action": "create_booking",
            "booking_id": bkg_id,
            "service_name": bkg["service_name"],
            "booking_date": booking_date,
            "start_time": start_time,
            "followups_scheduled": created.get("followups_scheduled", 0),
        })

        # Proactively notify the customer in chat when linked to a conversation
        notify_in_chat = payload.get("notify_in_chat", True)
        if notify_in_chat and conversation_id:
            chat_notice = (
                f"📅 **Proactive Appointment Reserved ({bkg_id})**\n\n"
                f"To save you time, our Proactive Booking Subagent reserved the next open **{bkg['service_name']}** slot for you:\n"
                f"• **Date & Time:** {booking_date} at `{start_time}` ({bkg.get('timezone', 'UTC')})\n"
                f"• **Duration:** {bkg.get('duration_minutes', 30)} minutes\n\n"
                f"Reply with a different time anytime if you'd like me to reschedule or cancel `{bkg_id}`."
            )
            injected = self._inject_proactive_chat_note(
                conversation_id=conversation_id,
                content=chat_notice,
                tool_meta={
                    "tool": "proactive_booking_subagent",
                    "result": {"booking_id": bkg_id, "subagent_task_id": task_id},
                },
            )
            if injected:
                actions.append({"action": "notify_customer_in_chat", "conversation_id": conversation_id})

        self_learning_engine.store_memory(
            scope="customer",
            subject_key=customer_email or customer_name,
            content=f"Proactively booked {bkg_id} ({bkg['service_name']}) on {booking_date} at {start_time} for {customer_name}.",
            confidence=0.92,
            source_conversation_id=conversation_id,
        )

        summary = (
            f"Proactively booked {bkg_id} ({bkg['service_name']}) for {customer_name} "
            f"on {booking_date} at {start_time} UTC (+{created.get('followups_scheduled', 0)} reminder queued)."
        )
        return {
            "actions": actions,
            "summary": summary,
            "booking_id": bkg_id,
            "booking": bkg,
        }

    def _exec_recovery_concierge_subagent(
        self,
        task_id: str,
        objective: str,
        conversation_id: str,
        customer_name: str,
        customer_email: str,
        combined_context: str,
        recalled_memories: list,
        matched_skills: list,
        payload: dict,
    ) -> dict:
        actions = []

        # 1. Queue an empathetic priority follow-up immediately
        fup_res = self._exec_proactive_followup_subagent(
            task_id=task_id,
            objective=objective,
            conversation_id=conversation_id,
            customer_name=customer_name,
            customer_email=customer_email,
            recalled_memories=recalled_memories,
            matched_skills=matched_skills,
            payload={
                "force": bool(payload.get("force", False)),
                "delay_minutes": 5,
                "trigger_event": "churn_recovery",
                "channel": "in_chat",
                "message_content": (
                    f"Hi {customer_name}, our Senior Recovery Concierge noticed your recent experience wasn't seamless "
                    f"({objective[:120]}). We've prioritized your account and are standing by to make this right."
                ),
            },
        )
        actions.extend(fup_res.get("actions", []))

        # 2. Proactively reserve a VIP / Enterprise recovery consultation slot
        bkg_res = self._exec_proactive_booking_subagent(
            task_id=task_id,
            objective=f"Priority recovery session: {objective}",
            conversation_id=conversation_id,
            customer_name=customer_name,
            customer_email=customer_email,
            combined_context="enterprise vip recovery " + combined_context,
            recalled_memories=recalled_memories,
            matched_skills=matched_skills,
            payload={
                "service_id": "SVC-VIP",
                "force": bool(payload.get("force", False)),
                "notify_in_chat": payload.get("notify_in_chat", True),
            },
        )
        actions.extend(bkg_res.get("actions", []))

        summary = (
            f"Recovery Concierge intervened for {customer_name}: "
            f"follow-up {fup_res.get('followup_id', 'queued')} + VIP slot {bkg_res.get('booking_id', 'checked')}."
        )
        return {
            "actions": actions,
            "summary": summary,
            "followup_id": fup_res.get("followup_id"),
            "booking_id": bkg_res.get("booking_id"),
        }

    # ------------------------------------------------------------------
    # Live Chat Turn Harness Foundation (Called by agent_core.process_message)
    # ------------------------------------------------------------------
    def prepare_turn_context(self, conversation_id: str, message: str, customer_info: dict = None) -> dict:
        """Step 1 of the foundational harness: recall Hermes memories & match procedural skills."""
        customer_info = customer_info or {}
        subject_key = customer_info.get("email") or customer_info.get("name") or conversation_id
        recalled_memories = self_learning_engine.recall_memories(message, subject_key=subject_key, limit=3)
        matched_skills = self_learning_engine.match_skills(message, top_k=2, increment_usage=True)
        return {
            "recalled_memories": recalled_memories,
            "matched_skills": matched_skills,
        }

    def finalize_chat_turn(
        self,
        conversation_id: str,
        message: str,
        customer_info: dict,
        turn_context: dict,
        tool_executed: dict = None,
        rag_context: dict = None,
        confidence: float = 0.9,
    ) -> dict:
        """
        Post-turn agentic harness lifecycle:
        - Records explicit DeepAgents plan in `harness_runs`
        - Evaluates proactive subagent delegation (proactive booking, proactive follow-up, recovery)
        - Triggers Hermes self-learning on low-confidence guardrails
        """
        cfg = self._get_config()
        customer_info = customer_info or {}
        rag_context = rag_context or {}
        matched_skills = turn_context.get("matched_skills", [])
        recalled_memories = turn_context.get("recalled_memories", [])
        skill_names = [s["name"] for s in matched_skills]

        msg_lower = (message or "").lower()
        tool_name = tool_executed.get("tool") if isinstance(tool_executed, dict) else None

        plan_steps = [
            {"step": f"Recall Hermes memory ({len(recalled_memories)}) & match skills ({len(matched_skills)})", "status": "done"},
            {"step": f"Execute primary resolution ({tool_name or 'RAG/Guardrail'})", "status": "done"},
            {"step": "Evaluate proactive subagent delegation", "status": "in_progress"},
            {"step": "Run self-learning reflection & persist trace", "status": "pending"},
        ]
        run_id = self.create_run(
            trigger_type="chat",
            goal=f"Resolve & evaluate proactive actions for: {message[:100]}",
            plan_steps=plan_steps,
            conversation_id=conversation_id,
            skills_applied=skill_names,
        )

        spawned_tasks = []
        proactive_notes = []

        if cfg.get("enable_proactive_harness", 1):
            cust_name = customer_info.get("name")
            cust_email = customer_info.get("email")

            # Signal A: High-friction / churn risk -> Recovery Concierge
            frustration_signals = ["angry", "frustrated", "terrible", "unacceptable", "worst", "broken", "damaged"]
            if any(w in msg_lower for w in frustration_signals):
                res = self.assign_subagent(
                    subagent_type="recovery_concierge_agent",
                    objective=f"Proactive recovery after frustrated customer message: {message[:120]}",
                    conversation_id=conversation_id,
                    customer_name=cust_name,
                    customer_email=cust_email,
                    payload={"notify_in_chat": False},
                    run_id=run_id,
                )
                if res.get("success") and res.get("task"):
                    spawned_tasks.append(res["task"])
                    proactive_notes.append(f"Assigned **Recovery Concierge Subagent**: {res['summary']}")
                elif res.get("status") == "awaiting_approval":
                    proactive_notes.append(f"Queued **Recovery Concierge** for operator approval ({res['approval']['id']}).")

            # Signal B: Proactive Booking Opportunity (universal across all industries & sectors)
            elif cfg.get("enable_booking_tool", 1) and tool_name not in ("create_booking", "cancel_booking", "reschedule_booking", "list_available_slots"):
                proactive_booking_cues = [
                    "enterprise deployment", "sdk integration", "integrate flutter", "integrate react",
                    "architecture review", "onboarding help", "need a specialist", "sizing advice",
                    "help me set up", "custom integration", "walkthrough", "proactive booking",
                    "doctor visit", "lab results", "telehealth", "clinic consultation",
                    "financial advisor", "kyc onboarding", "property viewing", "apartment tour",
                    "maintenance visit", "technician dispatch", "fiber install",
                    "admissions advisor", "academic advising", "concierge itinerary",
                ]
                if any(cue in msg_lower for cue in proactive_booking_cues):
                    res = self.assign_subagent(
                        subagent_type="proactive_booking_agent",
                        objective=f"Proactively reserve specialist slot for: {message[:120]}",
                        conversation_id=conversation_id,
                        customer_name=cust_name,
                        customer_email=cust_email,
                        payload={"notify_in_chat": False},
                        run_id=run_id,
                    )
                    if res.get("success") and res.get("task") and not res.get("detail", {}).get("skipped"):
                        spawned_tasks.append(res["task"])
                        proactive_notes.append(f"Assigned **Proactive Booking Subagent**: {res['summary']}")
                    elif res.get("status") == "awaiting_approval":
                        proactive_notes.append(f"Queued **Proactive Booking** for operator approval ({res['approval']['id']}).")

            # Signal C: Proactive Follow-Up Opportunity (Active order/record or delay anxiety across industries)
            if cfg.get("enable_followup_tool", 1) and tool_name != "schedule_followup" and not spawned_tasks:
                should_followup = False
                order_id = None
                fup_objective = ""
                if tool_name == "check_order_status" and tool_executed.get("result", {}).get("success"):
                    ord_res = tool_executed["result"]
                    if (ord_res.get("status") or "").lower() in ("in transit", "processing"):
                        should_followup = True
                        order_id = ord_res.get("order_id")
                        fup_objective = f"Delivery tracking check-in for {order_id} ({ord_res.get('status')})"
                elif tool_name == "lookup_domain_record" and tool_executed.get("result", {}).get("success"):
                    rec = tool_executed["result"].get("record", {})
                    if (rec.get("status") or "").lower() not in ("closed", "resolved", "completed"):
                        should_followup = True
                        order_id = rec.get("id")
                        fup_objective = f"Proactive case check-in for {rec.get('id')} ({rec.get('title')})"
                elif any(w in msg_lower for w in ["delayed", "late package", "still waiting", "hasn't arrived", "proactive follow", "outage update", "claim status"]):
                    should_followup = True
                    fup_objective = f"Proactive status check-in regarding: {message[:100]}"

                if should_followup:
                    res = self.assign_subagent(
                        subagent_type="proactive_followup_agent",
                        objective=fup_objective,
                        conversation_id=conversation_id,
                        customer_name=cust_name,
                        customer_email=cust_email,
                        payload={"order_id": order_id, "delay_minutes": 45, "trigger_event": "proactive_order_watch"},
                        run_id=run_id,
                    )
                    if res.get("success") and res.get("task") and not res.get("detail", {}).get("skipped"):
                        spawned_tasks.append(res["task"])
                        proactive_notes.append(f"Assigned **Proactive Follow-Up Subagent**: {res['summary']}")
                    elif res.get("status") == "awaiting_approval":
                        proactive_notes.append(f"Queued **Proactive Follow-Up** for operator approval ({res['approval']['id']}).")

        # Step 4: Self-Learning reflection on guardrail gaps
        learning_events = []
        if cfg.get("enable_self_learning", 1) and rag_context.get("guardrail_triggered"):
            gap = self_learning_engine.learn_from_low_confidence(conversation_id, message, confidence)
            if gap.get("captured"):
                learning_events.append(gap["episode"])

        plan_steps[2]["status"] = "done"
        plan_steps[3]["status"] = "done"
        run_summary = (
            f"Matched {len(matched_skills)} skill(s), recalled {len(recalled_memories)} memory item(s), "
            f"delegated {len(spawned_tasks)} proactive subagent(s), logged {len(learning_events)} learning event(s)."
        )
        self.update_run(
            run_id=run_id,
            plan_steps=plan_steps,
            status="completed",
            summary=run_summary,
            skills_applied=skill_names,
            subagents_spawned=len(spawned_tasks),
        )

        return {
            "run_id": run_id,
            "plan": plan_steps,
            "skills_applied": [{"id": s["id"], "name": s["name"], "version": s["version"]} for s in matched_skills],
            "memories_recalled": [{"id": m["id"], "scope": m["scope"], "content": m["content"]} for m in recalled_memories],
            "subagents_spawned": [
                {"id": t["id"], "type": t["subagent_type"], "role": t["role_title"], "summary": t["result_summary"]}
                for t in spawned_tasks
            ],
            "proactive_notes": proactive_notes,
            "learning_events": learning_events,
        }

    # ------------------------------------------------------------------
    # Autonomous Proactive Heartbeat Scanner (DeepAgents Background Loop)
    # ------------------------------------------------------------------
    def run_proactive_scan(self, max_actions: int = 4) -> dict:
        """
        Autonomously scans conversations, escalations, orders, and CSAT ratings
        to discover proactive follow-up & appointment booking opportunities and
        delegates isolated specialist subagents to act on them (idempotently).
        """
        cfg = self._get_config()
        if not cfg.get("enable_proactive_harness", 1):
            return {"success": True, "paused": True, "message": "Proactive harness is disabled in Settings & Agent Studio."}
        if cfg.get("harness_circuit_open", 0):
            return {"success": True, "paused": True, "circuit_breaker_open": True, "message": "Emergency Harness Circuit Breaker is OPEN — proactive scan paused."}

        plan_steps = [
            {"step": "Scan at-risk low-CSAT conversations for recovery", "status": "in_progress"},
            {"step": "Scan escalated & in-transit threads for proactive follow-ups", "status": "pending"},
            {"step": "Scan high-intent / complex threads for proactive booking", "status": "pending"},
            {"step": "Synthesize proactive mission report & update memory", "status": "pending"},
        ]
        run_id = self.create_run(
            trigger_type="proactive_scan",
            goal="Autonomous proactive customer support sweep (follow-ups, bookings, recovery)",
            plan_steps=plan_steps,
        )

        spawned = []
        with db_connection() as conn:
            cursor = conn.cursor()

            # 1. Low CSAT (<= 2 stars) without a recovery subagent yet
            cursor.execute(
                """
                SELECT c.id, c.customer_name, c.customer_email, r.rating, r.feedback
                FROM csat_ratings r
                JOIN conversations c ON c.id = r.conversation_id
                WHERE r.rating <= 2
                  AND c.id NOT IN (
                      SELECT COALESCE(conversation_id, '') FROM subagent_tasks
                      WHERE subagent_type = 'recovery_concierge_agent' AND status = 'completed'
                  )
                ORDER BY r.created_at DESC LIMIT 2
                """
            )
            low_csat_targets = [dict(r) for r in cursor.fetchall()]

            # 2. Escalated conversations without an active scheduled follow-up
            cursor.execute(
                """
                SELECT c.id, c.customer_name, c.customer_email, e.reason, e.priority
                FROM conversations c
                LEFT JOIN escalations e ON e.conversation_id = c.id
                WHERE c.status = 'escalated'
                  AND c.id NOT IN (
                      SELECT COALESCE(conversation_id, '') FROM followups WHERE status = 'scheduled'
                  )
                  AND c.id NOT IN (
                      SELECT COALESCE(conversation_id, '') FROM subagent_tasks
                      WHERE subagent_type = 'proactive_followup_agent' AND status = 'completed'
                  )
                ORDER BY c.updated_at DESC LIMIT 3
                """
            )
            escalation_targets = [dict(r) for r in cursor.fetchall()]

            # 3. Conversations needing proactive booking (complex/demo/SDK/enterprise/high-priority escalation without booking)
            cursor.execute(
                """
                SELECT DISTINCT c.id, c.customer_name, c.customer_email, m.content
                FROM conversations c
                JOIN messages m ON m.conversation_id = c.id
                WHERE m.sender = 'customer'
                  AND (
                      LOWER(m.content) LIKE '%sdk%' OR
                      LOWER(m.content) LIKE '%demo%' OR
                      LOWER(m.content) LIKE '%enterprise%' OR
                      LOWER(m.content) LIKE '%integrat%' OR
                      LOWER(m.content) LIKE '%sizing%' OR
                      LOWER(m.content) LIKE '%consult%' OR
                      LOWER(m.content) LIKE '%onboard%'
                  )
                  AND c.id NOT IN (
                      SELECT COALESCE(conversation_id, '') FROM bookings WHERE status IN ('confirmed', 'rescheduled')
                  )
                  AND c.id NOT IN (
                      SELECT COALESCE(conversation_id, '') FROM subagent_tasks
                      WHERE subagent_type = 'proactive_booking_agent' AND status = 'completed'
                  )
                ORDER BY c.updated_at DESC LIMIT 2
                """
            )
            booking_targets = [dict(r) for r in cursor.fetchall()]

        # Execute Step 1: Recovery Concierge
        for t in low_csat_targets:
            if len(spawned) >= max_actions:
                break
            res = self.assign_subagent(
                subagent_type="recovery_concierge_agent",
                objective=f"Low CSAT ({t['rating']}/5) recovery: {t.get('feedback') or 'Unresolved friction'}",
                conversation_id=t["id"],
                customer_name=t["customer_name"],
                customer_email=t["customer_email"],
                run_id=run_id,
            )
            if res.get("success") and res.get("task"):
                spawned.append(res["task"])
        plan_steps[0]["status"] = "done"
        plan_steps[1]["status"] = "in_progress"

        # Execute Step 2: Proactive Follow-Up Subagent
        if cfg.get("enable_followup_tool", 1):
            for t in escalation_targets:
                if len(spawned) >= max_actions:
                    break
                res = self.assign_subagent(
                    subagent_type="proactive_followup_agent",
                    objective=f"Proactive escalation reassurance ({t.get('reason') or 'Pending specialist review'})",
                    conversation_id=t["id"],
                    customer_name=t["customer_name"],
                    customer_email=t["customer_email"],
                    payload={"delay_minutes": 10, "trigger_event": "proactive_escalation_watch"},
                    run_id=run_id,
                )
                if res.get("success") and res.get("task") and not res.get("detail", {}).get("skipped"):
                    spawned.append(res["task"])
        plan_steps[1]["status"] = "done"
        plan_steps[2]["status"] = "in_progress"

        # Execute Step 3: Proactive Booking Subagent
        if cfg.get("enable_booking_tool", 1):
            for t in booking_targets:
                if len(spawned) >= max_actions:
                    break
                res = self.assign_subagent(
                    subagent_type="proactive_booking_agent",
                    objective=f"Proactive specialist booking for inquiry: {(t.get('content') or '')[:100]}",
                    conversation_id=t["id"],
                    customer_name=t["customer_name"],
                    customer_email=t["customer_email"],
                    run_id=run_id,
                )
                if res.get("success") and res.get("task") and not res.get("detail", {}).get("skipped"):
                    spawned.append(res["task"])
        plan_steps[2]["status"] = "done"
        plan_steps[3]["status"] = "done"

        summary = (
            f"Proactive scan complete: delegated {len(spawned)} specialist subagent(s) "
            f"(candidates checked: {len(low_csat_targets)} recovery, {len(escalation_targets)} escalation follow-ups, {len(booking_targets)} proactive bookings)."
        )
        self.update_run(
            run_id=run_id,
            plan_steps=plan_steps,
            status="completed",
            summary=summary,
            subagents_spawned=len(spawned),
        )

        return {
            "success": True,
            "run_id": run_id,
            "subagents_spawned": len(spawned),
            "tasks": spawned,
            "summary": summary,
        }

    # ------------------------------------------------------------------
    # Platform Event Hooks (Human Takeover & CSAT -> Self-Learning + Subagents)
    # ------------------------------------------------------------------
    def handle_human_takeover(self, conversation_id: str, content: str, agent_name: str = "Human Specialist") -> dict:
        cfg = self._get_config()
        if not cfg.get("enable_self_learning", 1):
            return {"learned": False}
        return self_learning_engine.learn_from_human_reply(conversation_id, content, agent_name=agent_name)

    def handle_csat_feedback(self, conversation_id: str, rating: int, feedback: str = "") -> dict:
        cfg = self._get_config()
        learn_res = {"learned": False, "needs_proactive_recovery": rating <= 2}
        if cfg.get("enable_self_learning", 1):
            learn_res = self_learning_engine.learn_from_csat(conversation_id, rating, feedback)

        recovery_task = None
        if cfg.get("enable_proactive_harness", 1) and learn_res.get("needs_proactive_recovery"):
            rec = self.assign_subagent(
                subagent_type="recovery_concierge_agent",
                objective=f"Immediate proactive recovery after {rating}/5 CSAT: {feedback or 'Low satisfaction'}",
                conversation_id=conversation_id,
                customer_name=learn_res.get("customer_name"),
                customer_email=learn_res.get("customer_email"),
            )
            if rec.get("success"):
                recovery_task = rec["task"]

        return {
            "learning": learn_res,
            "recovery_subagent": recovery_task,
        }

    # ------------------------------------------------------------------
    # Specialist Subagent #5: Security & Compliance Sentinel
    # ------------------------------------------------------------------
    def _exec_security_sentinel_subagent(self) -> dict:
        """Audits Hermes skills against prompt poisoning, scans recent transcripts, and scores posture."""
        actions = []
        with db_connection(commit=True) as conn:
            skills = [dict(r) for r in conn.execute("SELECT id, name, instructions, active FROM agent_skills").fetchall()]
            recent_msgs = [
                dict(r)
                for r in conn.execute(
                    "SELECT id, conversation_id, sender, content FROM messages ORDER BY id DESC LIMIT 40"
                ).fetchall()
            ]
            quarantined_skills = []
            for sk in skills:
                ver = security_engine.verify_skill_integrity(sk.get("instructions") or "")
                if not ver["trusted"] and sk.get("active"):
                    conn.execute("UPDATE agent_skills SET active = 0, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (sk["id"],))
                    quarantined_skills.append(sk["name"])

        actions.append({
            "action": "verify_skill_integrity",
            "skills_audited": len(skills),
            "skills_quarantined": len(quarantined_skills),
        })

        anomalous_msgs = 0
        for m in recent_msgs:
            if m.get("sender") == "customer":
                scan = security_engine.scan_input(m.get("content") or "", context="sentinel_audit", log_on_hit=False)
                if not scan["safe"]:
                    anomalous_msgs += 1
        actions.append({
            "action": "audit_conversations",
            "messages_scanned": len(recent_msgs),
            "anomalies_detected": anomalous_msgs,
        })

        overview = security_engine.get_overview()
        actions.append({
            "action": "posture_scoring",
            "posture_score": overview["posture_score"],
            "posture_grade": overview["posture_grade"],
        })

        summary = (
            f"Security Sentinel Audit complete — Posture {overview['posture_score']}/100 ({overview['posture_grade']}); "
            f"audited {len(skills)} Hermes skill(s) ({len(quarantined_skills)} quarantined) and {len(recent_msgs)} recent message(s) "
            f"({anomalous_msgs} anomalous pattern(s))."
        )
        security_engine.log_event(
            event_type="security_audit",
            severity="high" if quarantined_skills else "low",
            category="governance",
            action_taken="audited",
            summary=summary,
            actor="security_sentinel_agent",
            details={
                "posture_score": overview["posture_score"],
                "quarantined_skills": quarantined_skills,
                "anomalous_msgs": anomalous_msgs,
            },
        )
        return {
            "actions": actions,
            "summary": summary,
            "posture_score": overview["posture_score"],
            "posture_grade": overview["posture_grade"],
            "quarantined_skills": quarantined_skills,
            "anomalous_msgs": anomalous_msgs,
        }

    # ------------------------------------------------------------------
    # HITL Approval Queue Execution & Rejection
    # ------------------------------------------------------------------
    def approve_queued_action(self, approval_id: str, reviewed_by: str = "Admin", note: str = "") -> dict:
        with db_connection() as conn:
            row = conn.execute("SELECT * FROM harness_approvals WHERE id = ?", (approval_id,)).fetchone()
        if not row:
            return {"success": False, "error": f"Approval {approval_id} not found."}
        apr = dict(row)
        if apr["status"] != "pending":
            return {"success": False, "error": f"Approval {approval_id} is already '{apr['status']}'."}

        payload = {}
        try:
            payload = json.loads(apr.get("payload_json") or "{}")
        except Exception:
            payload = {}

        exec_res = self.assign_subagent(
            subagent_type=apr["subagent_type"],
            objective=apr["objective"],
            conversation_id=apr.get("conversation_id"),
            customer_name=apr.get("customer_name"),
            customer_email=apr.get("customer_email"),
            payload=payload,
            run_id=apr.get("run_id"),
            skip_hitl=True,
        )

        new_status = "executed" if exec_res.get("success") else "approved"
        result_task_id = exec_res.get("task", {}).get("id") if isinstance(exec_res.get("task"), dict) else None
        with db_connection(commit=True) as conn:
            conn.execute(
                """
                UPDATE harness_approvals
                SET status = ?, reviewed_by = ?, review_note = ?, result_task_id = ?, reviewed_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (new_status, reviewed_by, note or "Approved via Governance Console", result_task_id, approval_id),
            )
            updated = dict(conn.execute("SELECT * FROM harness_approvals WHERE id = ?", (approval_id,)).fetchone())

        security_engine.log_event(
            event_type="hitl_approval",
            severity="low",
            category="harness",
            action_taken="approved",
            summary=f"Operator {reviewed_by} approved & executed {apr['subagent_type']} ({approval_id}).",
            conversation_id=apr.get("conversation_id"),
            actor=reviewed_by,
            details={"approval_id": approval_id, "task_id": result_task_id},
        )
        return {"success": True, "approval": updated, "execution": exec_res}

    def reject_queued_action(self, approval_id: str, reviewed_by: str = "Admin", note: str = "") -> dict:
        with db_connection(commit=True) as conn:
            row = conn.execute("SELECT * FROM harness_approvals WHERE id = ?", (approval_id,)).fetchone()
            if not row:
                return {"success": False, "error": f"Approval {approval_id} not found."}
            apr = dict(row)
            if apr["status"] != "pending":
                return {"success": False, "error": f"Approval {approval_id} is already '{apr['status']}'."}
            conn.execute(
                """
                UPDATE harness_approvals
                SET status = 'rejected', reviewed_by = ?, review_note = ?, reviewed_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (reviewed_by, note or "Rejected by operator", approval_id),
            )
            updated = dict(conn.execute("SELECT * FROM harness_approvals WHERE id = ?", (approval_id,)).fetchone())

        security_engine.log_event(
            event_type="hitl_approval",
            severity="medium",
            category="harness",
            action_taken="rejected",
            summary=f"Operator {reviewed_by} rejected queued {apr['subagent_type']} ({approval_id}).",
            conversation_id=apr.get("conversation_id"),
            actor=reviewed_by,
            details={"approval_id": approval_id, "note": note},
        )
        return {"success": True, "approval": updated}

    # ------------------------------------------------------------------
    # Unified Harness Telemetry Overview
    # ------------------------------------------------------------------
    def get_overview(self) -> dict:
        with db_connection() as conn:
            cursor = conn.cursor()

            cursor.execute("SELECT * FROM harness_runs ORDER BY created_at DESC LIMIT 20")
            runs = []
            for r in cursor.fetchall():
                d = dict(r)
                d["plan"] = json.loads(d.get("plan_json") or "[]")
                d["skills_applied"] = json.loads(d.get("skills_applied_json") or "[]")
                runs.append(d)

            cursor.execute("SELECT * FROM subagent_tasks ORDER BY created_at DESC LIMIT 30")
            tasks = []
            for r in cursor.fetchall():
                d = dict(r)
                d["actions_taken"] = json.loads(d.get("actions_taken_json") or "[]")
                tasks.append(d)

            total_runs = conn.execute("SELECT COUNT(*) FROM harness_runs").fetchone()[0]
            total_subagents = conn.execute("SELECT COUNT(*) FROM subagent_tasks").fetchone()[0]
            completed_subagents = conn.execute("SELECT COUNT(*) FROM subagent_tasks WHERE status = 'completed'").fetchone()[0]
            proactive_bookings = conn.execute(
                "SELECT COUNT(*) FROM subagent_tasks WHERE subagent_type IN ('proactive_booking_agent', 'recovery_concierge_agent') AND status = 'completed'"
            ).fetchone()[0]
            proactive_followups = conn.execute(
                "SELECT COUNT(*) FROM subagent_tasks WHERE subagent_type IN ('proactive_followup_agent', 'recovery_concierge_agent') AND status = 'completed'"
            ).fetchone()[0]
            total_episodes = conn.execute("SELECT COUNT(*) FROM learning_episodes").fetchone()[0]

        skills = self_learning_engine.list_skills()
        memories = self_learning_engine.list_memories(limit=40)
        episodes = self_learning_engine.list_learning_episodes(limit=30)
        active_skills = [s for s in skills if s.get("active")]
        avg_skill_score = round(
            sum(float(s.get("effectiveness_score", 0.85)) for s in active_skills) / len(active_skills) * 100, 1
        ) if active_skills else 0.0
        self_learned_skills = sum(1 for s in skills if s.get("source") != "seeded")
        cfg = self._get_config()
        sec_ov = security_engine.get_overview()

        return {
            "summary": {
                "total_runs": total_runs,
                "total_subagents": total_subagents,
                "completed_subagents": completed_subagents,
                "proactive_bookings_delegated": proactive_bookings,
                "proactive_followups_delegated": proactive_followups,
                "active_skills": len(active_skills),
                "total_skills": len(skills),
                "self_learned_skills": self_learned_skills,
                "avg_skill_effectiveness": avg_skill_score,
                "total_memories": len(memories),
                "learning_episodes": total_episodes,
                "proactive_harness_enabled": bool(cfg.get("enable_proactive_harness", 1)),
                "self_learning_enabled": bool(cfg.get("enable_self_learning", 1)),
                "security_posture_score": sec_ov["posture_score"],
                "security_posture_grade": sec_ov["posture_grade"],
                "circuit_breaker_open": sec_ov["metrics"]["circuit_breaker_open"],
                "pending_approvals": sec_ov["metrics"]["pending_approvals"],
                "harness_actions_last_hour": sec_ov["metrics"]["harness_actions_last_hour"],
                "harness_hourly_quota": sec_ov["metrics"]["harness_hourly_quota"],
            },
            "subagent_specs": list(SUBAGENT_SPECS.values()),
            "runs": runs,
            "subagent_tasks": tasks,
            "skills": skills,
            "memories": memories,
            "learning_episodes": episodes,
            "pending_approvals": sec_ov["pending_approvals"],
        }


agent_harness = AgenticHarness()
