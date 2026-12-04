# backend/database.py
from contextlib import contextmanager
import os
import sqlite3
from typing import Iterable, Tuple

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "arch_agent.db")


def get_db_connection():
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 30000")
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def db_connection(commit: bool = False):
    """Context-managed SQLite connection that commits (when requested), rolls back on error, and always closes."""
    conn = get_db_connection()
    try:
        yield conn
        if commit:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _ensure_columns(cursor: sqlite3.Cursor, table: str, columns: Iterable[Tuple[str, str]]) -> None:
    """Safely apply idempotent ADD COLUMN migrations for an existing table."""
    cursor.execute(f"PRAGMA table_info({table})")
    existing = {row[1] for row in cursor.fetchall()}
    for col_name, col_ddl in columns:
        if col_name not in existing:
            cursor.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_ddl}")


def init_db():
    with db_connection(commit=True) as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        cursor = conn.cursor()
        _create_tables(cursor)


def _create_tables(cursor: sqlite3.Cursor) -> None:

    # 1. Agent Configuration
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS agent_config (
        id INTEGER PRIMARY KEY,
        agent_name TEXT NOT NULL,
        agent_title TEXT NOT NULL,
        greeting_message TEXT NOT NULL,
        proactive_message TEXT NOT NULL,
        brand_color TEXT NOT NULL,
        avatar_url TEXT NOT NULL,
        system_prompt TEXT NOT NULL,
        llm_provider TEXT NOT NULL,
        api_key TEXT,
        model_name TEXT NOT NULL,
        confidence_threshold REAL DEFAULT 0.65,
        enable_orders_tool INTEGER DEFAULT 1,
        enable_refunds_tool INTEGER DEFAULT 1,
        enable_callbacks_tool INTEGER DEFAULT 1,
        enable_escalation_tool INTEGER DEFAULT 1,
        enable_booking_tool INTEGER DEFAULT 1,
        enable_followup_tool INTEGER DEFAULT 1,
        enable_proactive_harness INTEGER DEFAULT 1,
        enable_self_learning INTEGER DEFAULT 1,
        industry_profile TEXT DEFAULT 'general',
        organization_name TEXT DEFAULT 'Arch Platform',
        human_notification_email TEXT,
        security_mode TEXT DEFAULT 'balanced',
        enable_pii_redaction INTEGER DEFAULT 1,
        enable_prompt_injection_shield INTEGER DEFAULT 1,
        require_harness_approval INTEGER DEFAULT 0,
        harness_max_actions_per_hour INTEGER DEFAULT 100,
        harness_circuit_open INTEGER DEFAULT 0,
        require_webhook_signatures INTEGER DEFAULT 0,
        api_rate_limit_per_min INTEGER DEFAULT 120,
        notify_on_escalation INTEGER DEFAULT 1,
        notify_on_booking INTEGER DEFAULT 1,
        notify_booking_reminder INTEGER DEFAULT 1,
        booking_reminder_minutes INTEGER DEFAULT 30,
        notify_sound_enabled INTEGER DEFAULT 1,
        alert_phone_number TEXT DEFAULT '',
        alert_webhook_url TEXT DEFAULT '',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # Safe migration for existing agent_config tables
    _ensure_columns(cursor, "agent_config", [
        ("enable_booking_tool", "INTEGER DEFAULT 1"),
        ("enable_followup_tool", "INTEGER DEFAULT 1"),
        ("enable_proactive_harness", "INTEGER DEFAULT 1"),
        ("enable_self_learning", "INTEGER DEFAULT 1"),
        ("industry_profile", "TEXT DEFAULT 'general'"),
        ("organization_name", "TEXT DEFAULT 'Arch Platform'"),
        ("security_mode", "TEXT DEFAULT 'balanced'"),
        ("enable_pii_redaction", "INTEGER DEFAULT 1"),
        ("enable_prompt_injection_shield", "INTEGER DEFAULT 1"),
        ("require_harness_approval", "INTEGER DEFAULT 0"),
        ("harness_max_actions_per_hour", "INTEGER DEFAULT 100"),
        ("harness_circuit_open", "INTEGER DEFAULT 0"),
        ("require_webhook_signatures", "INTEGER DEFAULT 0"),
        ("api_rate_limit_per_min", "INTEGER DEFAULT 120"),
        ("notify_on_escalation", "INTEGER DEFAULT 1"),
        ("notify_on_booking", "INTEGER DEFAULT 1"),
        ("notify_booking_reminder", "INTEGER DEFAULT 1"),
        ("booking_reminder_minutes", "INTEGER DEFAULT 30"),
        ("notify_sound_enabled", "INTEGER DEFAULT 1"),
        ("alert_phone_number", "TEXT DEFAULT ''"),
        ("alert_webhook_url", "TEXT DEFAULT ''"),
    ])

    # 2. Knowledge Base Documents
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS knowledge_docs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        source_type TEXT NOT NULL, -- 'faq', 'article', 'policy', 'product_catalog'
        source_url TEXT,
        content TEXT NOT NULL,
        chunk_count INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # 3. Knowledge Base Chunks (for RAG)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS knowledge_chunks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        doc_id INTEGER NOT NULL,
        chunk_index INTEGER NOT NULL,
        content TEXT NOT NULL,
        metadata_json TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (doc_id) REFERENCES knowledge_docs(id) ON DELETE CASCADE
    )
    ''')

    # 4. E-commerce Orders (for tool calling: order lookup & refunds)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS orders (
        id TEXT PRIMARY KEY,
        customer_email TEXT NOT NULL,
        customer_name TEXT NOT NULL,
        items_json TEXT NOT NULL,
        total_amount REAL NOT NULL,
        currency TEXT DEFAULT 'USD',
        status TEXT NOT NULL, -- 'Delivered', 'In Transit', 'Processing', 'Refunded'
        tracking_number TEXT,
        carrier TEXT,
        estimated_delivery TEXT,
        order_date TIMESTAMP,
        refund_amount REAL DEFAULT 0.0,
        refund_reason TEXT
    )
    ''')

    # 5. Conversations
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS conversations (
        id TEXT PRIMARY KEY,
        customer_id TEXT,
        unified_customer_id TEXT,
        customer_name TEXT,
        customer_email TEXT,
        external_handle TEXT,
        subject TEXT,
        channel TEXT DEFAULT 'web_widget', -- 'web_widget', 'whatsapp', 'email', 'sms', 'instagram', 'slack', 'mobile_sdk', 'api'
        status TEXT DEFAULT 'autonomous', -- 'autonomous', 'escalated', 'closed'
        resolution_state TEXT DEFAULT 'unresolved', -- 'resolved_autonomous', 'resolved_human', 'unresolved'
        total_messages INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # Safe migrations for conversations
    _ensure_columns(cursor, "conversations", [
        ("unified_customer_id", "TEXT"),
        ("external_handle", "TEXT"),
        ("subject", "TEXT"),
        ("handoff_state", "TEXT DEFAULT 'none'"),
        ("handoff_brief_json", "TEXT"),
    ])

    # 6. Messages
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        conversation_id TEXT NOT NULL,
        sender TEXT NOT NULL, -- 'customer', 'ai_agent', 'human_agent', 'system'
        content TEXT NOT NULL,
        channel TEXT DEFAULT 'web_widget',
        direction TEXT DEFAULT 'inbound',
        external_message_id TEXT,
        tool_call_json TEXT,
        confidence_score REAL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
    )
    ''')

    # Safe migrations for messages
    _ensure_columns(cursor, "messages", [
        ("channel", "TEXT DEFAULT 'web_widget'"),
        ("direction", "TEXT DEFAULT 'inbound'"),
        ("external_message_id", "TEXT"),
    ])

    # 7. Escalations
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS escalations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        conversation_id TEXT NOT NULL,
        reason TEXT NOT NULL,
        priority TEXT DEFAULT 'medium', -- 'low', 'medium', 'high'
        assigned_to TEXT,
        status TEXT DEFAULT 'pending', -- 'pending', 'in_progress', 'resolved'
        handoff_brief_json TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        resolved_at TIMESTAMP,
        FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
    )
    ''')

    _ensure_columns(cursor, "escalations", [
        ("handoff_brief_json", "TEXT"),
    ])

    # 8. CSAT Surveys
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS csat_ratings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        conversation_id TEXT NOT NULL,
        rating INTEGER NOT NULL, -- 1 to 5
        feedback TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
    )
    ''')

    # 9. Scheduled Callbacks
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS callbacks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        customer_name TEXT NOT NULL,
        contact_info TEXT NOT NULL,
        preferred_time TEXT NOT NULL,
        topic TEXT NOT NULL,
        status TEXT DEFAULT 'scheduled',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # 10. Built-In Booking Services
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS booking_services (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        description TEXT,
        duration_minutes INTEGER DEFAULT 30,
        specialist_team TEXT,
        price_label TEXT DEFAULT 'Free',
        active INTEGER DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # 11. Built-In Bookings
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS bookings (
        id TEXT PRIMARY KEY,
        service_id TEXT NOT NULL,
        service_name TEXT NOT NULL,
        conversation_id TEXT,
        customer_name TEXT NOT NULL,
        customer_email TEXT,
        customer_phone TEXT,
        booking_date TEXT NOT NULL,
        start_time TEXT NOT NULL,
        duration_minutes INTEGER DEFAULT 30,
        timezone TEXT DEFAULT 'UTC',
        status TEXT DEFAULT 'confirmed',
        notes TEXT,
        operator_reminder_sent INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    _ensure_columns(cursor, "bookings", [
        ("operator_reminder_sent", "INTEGER DEFAULT 0"),
    ])

    # 12. Built-In Follow-Up Rules (Playbooks)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS followup_rules (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        trigger_event TEXT NOT NULL,
        delay_minutes INTEGER DEFAULT 30,
        channel TEXT DEFAULT 'in_chat',
        message_template TEXT NOT NULL,
        active INTEGER DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # 13. Built-In Follow-Up Queue & Delivery Log
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS followups (
        id TEXT PRIMARY KEY,
        rule_id TEXT,
        conversation_id TEXT,
        customer_name TEXT NOT NULL,
        customer_email TEXT,
        trigger_event TEXT NOT NULL,
        channel TEXT DEFAULT 'in_chat',
        message_content TEXT NOT NULL,
        scheduled_for TEXT NOT NULL,
        status TEXT DEFAULT 'scheduled',
        sent_at TIMESTAMP,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # 14. Agentic Harness Runs (DeepAgents-inspired planning & orchestration ledger)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS harness_runs (
        id TEXT PRIMARY KEY,
        trigger_type TEXT NOT NULL, -- 'chat', 'proactive_scan', 'manual_mission', 'self_improve'
        conversation_id TEXT,
        goal TEXT NOT NULL,
        plan_json TEXT NOT NULL,
        status TEXT DEFAULT 'running', -- 'running', 'completed', 'failed'
        summary TEXT,
        skills_applied_json TEXT,
        subagents_spawned INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        completed_at TIMESTAMP
    )
    ''')

    # 15. Subagent Tasks (DeepAgents-inspired isolated specialist delegations)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS subagent_tasks (
        id TEXT PRIMARY KEY,
        run_id TEXT,
        subagent_type TEXT NOT NULL, -- 'proactive_followup_agent', 'proactive_booking_agent', 'recovery_concierge_agent', 'knowledge_distiller_agent'
        role_title TEXT NOT NULL,
        conversation_id TEXT,
        customer_name TEXT,
        customer_email TEXT,
        objective TEXT NOT NULL,
        input_payload_json TEXT,
        status TEXT DEFAULT 'queued', -- 'queued', 'running', 'completed', 'failed'
        actions_taken_json TEXT,
        result_summary TEXT,
        artifact_path TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        completed_at TIMESTAMP,
        FOREIGN KEY (run_id) REFERENCES harness_runs(id) ON DELETE SET NULL
    )
    ''')

    # 16. Hermes-Style Procedural Skill Library (self-learned & self-improving playbooks)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS agent_skills (
        id TEXT PRIMARY KEY,
        slug TEXT UNIQUE NOT NULL,
        name TEXT NOT NULL,
        category TEXT DEFAULT 'resolution', -- 'followup', 'booking', 'resolution', 'deescalation', 'policy'
        trigger_patterns_json TEXT NOT NULL,
        instructions TEXT NOT NULL,
        version INTEGER DEFAULT 1,
        source TEXT DEFAULT 'seeded', -- 'seeded', 'self_learned_from_human', 'self_learned_from_csat', 'self_improved', 'manual'
        times_applied INTEGER DEFAULT 0,
        success_count INTEGER DEFAULT 0,
        failure_count INTEGER DEFAULT 0,
        effectiveness_score REAL DEFAULT 0.85,
        active INTEGER DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # 17. Hermes-Style Persistent Episodic & Customer Memory
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS agent_memories (
        id TEXT PRIMARY KEY,
        scope TEXT NOT NULL, -- 'customer', 'policy_gap', 'resolution_pattern', 'operational'
        subject_key TEXT NOT NULL,
        content TEXT NOT NULL,
        confidence REAL DEFAULT 0.85,
        source_conversation_id TEXT,
        times_recalled INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # 18. Closed Self-Learning & Self-Improvement Episodes Log
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS learning_episodes (
        id TEXT PRIMARY KEY,
        episode_type TEXT NOT NULL, -- 'human_takeover_distillation', 'low_csat_reflection', 'high_csat_reinforcement', 'guardrail_gap_capture', 'threshold_calibration', 'skill_refinement'
        conversation_id TEXT,
        trigger_summary TEXT NOT NULL,
        lesson_learned TEXT NOT NULL,
        action_taken TEXT NOT NULL,
        target_skill_id TEXT,
        target_memory_id TEXT,
        delta_json TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # 19. Omnichannel Connectors Registry
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS channel_connectors (
        channel TEXT PRIMARY KEY, -- 'web_widget', 'whatsapp', 'email', 'sms', 'instagram', 'slack'
        display_name TEXT NOT NULL,
        provider TEXT NOT NULL,
        enabled INTEGER DEFAULT 1,
        webhook_path TEXT NOT NULL,
        verify_token TEXT,
        sender_address TEXT,
        config_json TEXT,
        inbound_count INTEGER DEFAULT 0,
        outbound_count INTEGER DEFAULT 0,
        last_event_at TIMESTAMP,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # 20. Unified Omnichannel Customer Profiles
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS customers (
        id TEXT PRIMARY KEY,
        primary_name TEXT NOT NULL,
        primary_email TEXT,
        primary_phone TEXT,
        preferred_channel TEXT DEFAULT 'web_widget',
        tags_json TEXT,
        total_conversations INTEGER DEFAULT 0,
        last_seen_channel TEXT DEFAULT 'web_widget',
        last_seen_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # 21. Cross-Channel Identity Links (stitches WhatsApp, Email, SMS, IG, Slack, Web -> 1 Customer)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS channel_identities (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        customer_id TEXT NOT NULL,
        channel TEXT NOT NULL,
        external_handle TEXT NOT NULL,
        verified INTEGER DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(channel, external_handle),
        FOREIGN KEY (customer_id) REFERENCES customers(id) ON DELETE CASCADE
    )
    ''')

    # 22. Outbound Omnichannel Delivery Ledger
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS channel_deliveries (
        id TEXT PRIMARY KEY,
        channel TEXT NOT NULL,
        conversation_id TEXT,
        customer_id TEXT,
        recipient_handle TEXT NOT NULL,
        subject TEXT,
        content TEXT NOT NULL,
        formatted_payload_json TEXT,
        status TEXT DEFAULT 'delivered', -- 'delivered', 'queued', 'failed'
        provider_response TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # 23. Universal Cross-Industry Records (Cases, Claims, Reservations, Tickets, Patient Cases, Work Orders)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS domain_records (
        id TEXT PRIMARY KEY,
        industry_id TEXT DEFAULT 'general',
        record_type TEXT NOT NULL,
        customer_name TEXT NOT NULL,
        customer_email TEXT,
        title TEXT NOT NULL,
        status TEXT DEFAULT 'Open',
        priority TEXT DEFAULT 'medium',
        assigned_team TEXT,
        reference_code TEXT,
        due_or_eta TEXT,
        metadata_json TEXT,
        notes TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # 24. Immutable Security Audit Events Ledger
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS security_events (
        id TEXT PRIMARY KEY,
        event_type TEXT NOT NULL, -- 'prompt_injection', 'pii_blocked', 'pii_redacted', 'webhook_invalid_sig', 'rate_limit', 'harness_sandbox_block', 'circuit_breaker', 'hitl_approval', 'security_audit'
        severity TEXT DEFAULT 'medium', -- 'low', 'medium', 'high', 'critical'
        category TEXT NOT NULL, -- 'guardrail', 'harness', 'webhook', 'api', 'governance'
        source TEXT DEFAULT 'system',
        conversation_id TEXT,
        actor TEXT DEFAULT 'system',
        action_taken TEXT NOT NULL, -- 'blocked', 'redacted', 'queued_approval', 'allowed', 'tripped', 'reset', 'audited'
        summary TEXT NOT NULL,
        details_json TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # 25. Harness Human-in-the-Loop (HITL) Approval Queue
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS harness_approvals (
        id TEXT PRIMARY KEY,
        run_id TEXT,
        subagent_type TEXT NOT NULL,
        conversation_id TEXT,
        customer_name TEXT,
        customer_email TEXT,
        objective TEXT NOT NULL,
        risk_level TEXT DEFAULT 'medium', -- 'low', 'medium', 'high'
        risk_reason TEXT,
        payload_json TEXT,
        status TEXT DEFAULT 'pending', -- 'pending', 'approved', 'rejected', 'executed'
        reviewed_by TEXT,
        review_note TEXT,
        result_task_id TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        reviewed_at TIMESTAMP
    )
    ''')

    # 26. Operator Notifications, Reminders & Escalation Alerts
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS operator_notifications (
        id TEXT PRIMARY KEY,
        alert_type TEXT NOT NULL, -- 'escalation', 'booking_created', 'booking_rescheduled', 'booking_reminder', 'test_alert'
        severity TEXT DEFAULT 'warning', -- 'info', 'warning', 'urgent'
        title TEXT NOT NULL,
        message TEXT NOT NULL,
        conversation_id TEXT,
        booking_id TEXT,
        metadata_json TEXT,
        delivery_channels_json TEXT,
        is_read INTEGER DEFAULT 0,
        acknowledged_at TIMESTAMP,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')


if __name__ == '__main__':
    init_db()
    print("Database initialized successfully at:", DB_PATH)
