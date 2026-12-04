# backend/seed_data.py
import json
from datetime import datetime, timedelta
from backend.database import db_connection, init_db

def seed_database():
    init_db()
    with db_connection(commit=True) as conn:
        _seed_database_rows(conn.cursor())


def _seed_database_rows(cursor):

    # 1. Seed Agent Configuration (if not exists)
    cursor.execute('SELECT COUNT(*) FROM agent_config')
    if cursor.fetchone()[0] == 0:
        cursor.execute('''
        INSERT INTO agent_config (
            id, agent_name, agent_title, greeting_message, proactive_message,
            brand_color, avatar_url, system_prompt, llm_provider, api_key,
            model_name, confidence_threshold, enable_orders_tool, enable_refunds_tool,
            enable_callbacks_tool, enable_escalation_tool, enable_booking_tool,
            enable_followup_tool, human_notification_email
        ) VALUES (
            1,
            'Archie',
            'AI Support & Concierge',
            'Hello! 👋 I am Archie, your Arch Agent AI assistant. How can I help you today with your orders, returns, or questions?',
            'Got a question or need to track your order? I am here 24/7 to assist!',
            '#4F46E5',
            'https://api.dicebear.com/7.x/bottts/svg?seed=Archie',
            'You are Archie, an intelligent, empathetic customer support AI agent for Arch Store. You resolve user inquiries autonomously using provided Knowledge Base context and executable tools (order tracking, refund processing, bookings, automated follow-ups, callbacks, and human escalation). Always remain polite, concise, and helpful. Never hallucinate facts outside the knowledge base or order database. If uncertain, offer to connect with a human specialist.',
            'builtin',
            '',
            'llama-3.1-70b',
            0.65,
            1,
            1,
            1,
            1,
            1,
            1,
            'support@archai.io'
        )
        ''')

    # 2. Seed Knowledge Documents
    cursor.execute('SELECT COUNT(*) FROM knowledge_docs')
    if cursor.fetchone()[0] == 0:
        docs = [
            (
                "Shipping & Delivery Policy",
                "policy",
                "/policies/shipping",
                """Shipping Policy & Delivery Timelines:
We offer fast global and domestic shipping. Standard domestic delivery takes 3 to 5 business days. Express shipping takes 1 to 2 business days.
International shipping takes 7 to 14 business days depending on customs clearance. We ship worldwide including North America, Europe, East Africa (Uganda, Kenya, Rwanda, Tanzania), and Asia.
Tracking information is generated within 24 hours of dispatch and sent via email and SMS. Orders over $50 qualify for free standard shipping.
Carrier partners include DHL Express, FedEx, UPS, and local postal couriers."""
            ),
            (
                "Returns, Refunds & Exchange Policy",
                "policy",
                "/policies/returns",
                """Returns & Refunds Guarantee:
We offer a 30-day money-back guarantee on all unworn, unaltered items in original packaging with tags attached.
To request a refund or return:
1. Provide your Order ID (e.g. ORD-8821) and the reason for return.
2. If approved within the 30-day window, our automated refund system can immediately process the return or credit.
3. Refunds take 3-5 business days to reflect on your original payment method (Credit Card, PayPal, Stripe, or Mobile Money/M-Pesa).
Non-returnable items: Gift cards, downloadable software products, and intimate apparel.
Return shipping is free on damaged or defective items."""
            ),
            (
                "Payment Methods & Security",
                "faq",
                "/faq/payments",
                """Payment Options & Currency Support:
We accept all major credit and debit cards (Visa, MasterCard, American Express), Stripe, PayPal, Apple Pay, Google Pay, and East African Mobile Money (M-Pesa, MTN Mobile Money, Airtel Money).
All transactions are encrypted with 256-bit SSL encryption and comply with PCI-DSS Level 1 standards.
We charge in USD ($) by default, but local currencies (UGX, KES, EUR, GBP) are supported at checkout with zero foreign exchange markup fees."""
            ),
            (
                "Apparel Sizing & Care Instructions",
                "article",
                "/help/sizing-guide",
                """Size Guide & Product Care:
Our apparel follows standard unisex modern sizing:
- Small (S): Chest 36-38 inches / 91-96 cm
- Medium (M): Chest 39-41 inches / 99-104 cm
- Large (L): Chest 42-44 inches / 106-112 cm
- Extra Large (XL): Chest 45-48 inches / 114-122 cm
All organic cotton hoodies and tees should be machine washed cold (30°C) inside out with similar colors. Do not bleach. Tumble dry low or hang dry to preserve print longevity."""
            )
        ]

        for title, source_type, source_url, content in docs:
            cursor.execute('''
            INSERT INTO knowledge_docs (title, source_type, source_url, content)
            VALUES (?, ?, ?, ?)
            ''', (title, source_type, source_url, content))

    # 3. Seed Orders (for tool calling)
    cursor.execute('SELECT COUNT(*) FROM orders')
    if cursor.fetchone()[0] == 0:
        orders = [
            (
                "ORD-8821",
                "sarah@example.com",
                "Sarah Connor",
                json.dumps([{"item": "Cyberpunk Techwear Hoodie", "qty": 1, "price": 89.99}, {"item": "Everyday Canvas Cap", "qty": 1, "price": 40.00}]),
                129.99,
                "USD",
                "Delivered",
                "FX-99827104",
                "FedEx",
                "Delivered 3 days ago",
                (datetime.now() - timedelta(days=5)).isoformat(),
                0.0,
                None
            ),
            (
                "ORD-9432",
                "alex@example.com",
                "Alex Vance",
                json.dumps([{"item": "UltraLight Minimalist Backpack 24L", "qty": 1, "price": 74.50}]),
                74.50,
                "USD",
                "In Transit",
                "DH-44810299",
                "DHL Express",
                "Expected Tomorrow by 4:00 PM",
                (datetime.now() - timedelta(days=2)).isoformat(),
                0.0,
                None
            ),
            (
                "ORD-5104",
                "james@example.com",
                "James Miller",
                json.dumps([{"item": "Merino Wool Thermal Crewneck", "qty": 1, "price": 89.00}]),
                89.00,
                "USD",
                "Delivered",
                "UPS-11094821",
                "UPS",
                "Delivered 6 days ago",
                (datetime.now() - timedelta(days=8)).isoformat(),
                0.0,
                None
            ),
            (
                "ORD-3310",
                "elena@example.com",
                "Elena Rostova",
                json.dumps([{"item": "Arch Agent Pro Developer Kit", "qty": 1, "price": 210.00}]),
                210.00,
                "USD",
                "Processing",
                "Pending Generation",
                "DHL Express",
                "Dispatch scheduled in 24 hours",
                (datetime.now() - timedelta(hours=12)).isoformat(),
                0.0,
                None
            )
        ]

        for order in orders:
            cursor.execute('''
            INSERT INTO orders (
                id, customer_email, customer_name, items_json, total_amount,
                currency, status, tracking_number, carrier, estimated_delivery,
                order_date, refund_amount, refund_reason
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', order)

    # 4. Seed Historical Conversations for Analytics
    cursor.execute('SELECT COUNT(*) FROM conversations')
    if cursor.fetchone()[0] == 0:
        demo_convos = [
            (
                "conv-101",
                "cust-001",
                "Daniel K.",
                "daniel@techug.com",
                "web_widget",
                "closed",
                "resolved_autonomous",
                4,
                (datetime.now() - timedelta(hours=5)).isoformat(),
                (datetime.now() - timedelta(hours=4, minutes=50)).isoformat(),
                5,
                "Archie answered my shipping question instantly. Fantastic experience!"
            ),
            (
                "conv-102",
                "cust-002",
                "Grace Nakato",
                "grace@kampala.io",
                "mobile_sdk",
                "closed",
                "resolved_autonomous",
                3,
                (datetime.now() - timedelta(hours=3)).isoformat(),
                (datetime.now() - timedelta(hours=2, minutes=55)).isoformat(),
                5,
                "Tracked my package in seconds without waiting for human support."
            ),
            (
                "conv-103",
                "cust-003",
                "Michael Chen",
                "mchen@startup.co",
                "web_widget",
                "closed",
                "resolved_autonomous",
                6,
                (datetime.now() - timedelta(hours=2)).isoformat(),
                (datetime.now() - timedelta(hours=1, minutes=45)).isoformat(),
                4,
                "Helped me process return smoothly."
            ),
            (
                "conv-104",
                "cust-004",
                "Priya Sharma",
                "priya@designhub.in",
                "web_widget",
                "escalated",
                "unresolved",
                5,
                (datetime.now() - timedelta(minutes=25)).isoformat(),
                (datetime.now() - timedelta(minutes=20)).isoformat(),
                None,
                None
            )
        ]

        for cid, cust_id, name, email, chan, status, res_state, msg_count, c_at, u_at, rating, feedback in demo_convos:
            cursor.execute('''
            INSERT INTO conversations (
                id, customer_id, customer_name, customer_email, channel,
                status, resolution_state, total_messages, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (cid, cust_id, name, email, chan, status, res_state, msg_count, c_at, u_at))

            if rating:
                cursor.execute('''
                INSERT INTO csat_ratings (conversation_id, rating, feedback, created_at)
                VALUES (?, ?, ?, ?)
                ''', (cid, rating, feedback, u_at))

            if status == "escalated":
                cursor.execute('''
                INSERT INTO escalations (conversation_id, reason, priority, assigned_to, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ''', (cid, "Complex custom bulk order inquiry requiring human quote", "high", None, "pending", u_at))

    # 5. Seed Built-In Booking Services
    cursor.execute('SELECT COUNT(*) FROM booking_services')
    if cursor.fetchone()[0] == 0:
        services = [
            (
                "SVC-DEMO",
                "Product Onboarding & Demo",
                "Live walkthrough of Apex Gear technical apparel, embed widgets, and store features.",
                30,
                "Solutions Concierge",
                "Free"
            ),
            (
                "SVC-TECH",
                "Technical Integration Consult",
                "1-on-1 engineering session covering Web Widget, Flutter, and React Native SDK setup.",
                45,
                "Developer Success",
                "Free"
            ),
            (
                "SVC-VIP",
                "Enterprise Architecture Review",
                "Custom SLA, self-hosted deployment, and high-volume RAG pipeline review.",
                60,
                "Enterprise Architects",
                "Included"
            ),
            (
                "SVC-FIT",
                "1-on-1 Sizing & Order Consult",
                "Personalized apparel sizing guidance and bulk order fulfillment planning.",
                20,
                "Customer Care",
                "Free"
            )
        ]
        for svc in services:
            cursor.execute('''
            INSERT INTO booking_services (id, name, description, duration_minutes, specialist_team, price_label)
            VALUES (?, ?, ?, ?, ?, ?)
            ''', svc)

    # 6. Seed Sample Bookings
    cursor.execute('SELECT COUNT(*) FROM bookings')
    if cursor.fetchone()[0] == 0:
        tomorrow = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
        day_after = (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%d")
        sample_bookings = [
            (
                "BKG-4101",
                "SVC-DEMO",
                "Product Onboarding & Demo",
                "conv-101",
                "Daniel K.",
                "daniel@techug.com",
                "+256-772-104882",
                tomorrow,
                "11:00",
                30,
                "EAT (UTC+3)",
                "confirmed",
                "Interested in Shopify store widget + Mobile Money checkout FAQs."
            ),
            (
                "BKG-4102",
                "SVC-TECH",
                "Technical Integration Consult",
                "conv-102",
                "Grace Nakato",
                "grace@kampala.io",
                "+256-701-552910",
                day_after,
                "14:00",
                45,
                "EAT (UTC+3)",
                "confirmed",
                "Flutter SDK integration check for mobile storefront."
            )
        ]
        for b in sample_bookings:
            cursor.execute('''
            INSERT INTO bookings (
                id, service_id, service_name, conversation_id, customer_name,
                customer_email, customer_phone, booking_date, start_time,
                duration_minutes, timezone, status, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', b)

    # 7. Seed Built-In Follow-Up Rules (Playbooks)
    cursor.execute('SELECT COUNT(*) FROM followup_rules')
    if cursor.fetchone()[0] == 0:
        rules = [
            (
                "RULE-BOOKING-REMINDER",
                "Booking Confirmation & Prep Reminder",
                "booking_created",
                15,
                "in_chat",
                "Hi {{customer_name}}, quick reminder that your {{service_name}} ({{booking_id}}) is confirmed for {{booking_date}} at {{start_time}}. Reply here if you need to reschedule!"
            ),
            (
                "RULE-POST-REFUND",
                "Post-Refund Settlement Check-In",
                "refund_processed",
                60,
                "in_chat",
                "Hi {{customer_name}}, just checking in on your {{refund_amount}} refund for order {{order_id}}. Funds typically post within 3-5 business days—let us know if you need anything else!"
            ),
            (
                "RULE-ESCALATION-CHECK",
                "Escalation Queue Care Check-In",
                "conversation_escalated",
                10,
                "in_chat",
                "Hi {{customer_name}}, our specialist team has received your escalated request ({{reason}}) and is reviewing the details now. Thank you for your patience!"
            ),
            (
                "RULE-CSAT-NUDGE",
                "Post-Resolution Satisfaction Follow-Up",
                "conversation_resolved",
                30,
                "in_chat",
                "Hi {{customer_name}}, we hope your recent inquiry was resolved smoothly! Feel free to share a quick rating or reply if anything else comes up."
            )
        ]
        for r in rules:
            cursor.execute('''
            INSERT INTO followup_rules (id, name, trigger_event, delay_minutes, channel, message_template)
            VALUES (?, ?, ?, ?, ?, ?)
            ''', r)

    # 8. Seed Sample Follow-Ups
    cursor.execute('SELECT COUNT(*) FROM followups')
    if cursor.fetchone()[0] == 0:
        f_future = (datetime.now() + timedelta(minutes=45)).isoformat()
        f_past = (datetime.now() - timedelta(hours=2)).isoformat()
        sample_followups = [
            (
                "FUP-2001",
                "RULE-BOOKING-REMINDER",
                "conv-101",
                "Daniel K.",
                "daniel@techug.com",
                "booking_created",
                "in_chat",
                "Hi Daniel K., quick reminder that your Product Onboarding & Demo (BKG-4101) is confirmed for tomorrow at 11:00. Reply here if you need to reschedule!",
                f_future,
                "scheduled",
                None
            ),
            (
                "FUP-2002",
                "RULE-POST-REFUND",
                "conv-103",
                "Michael Chen",
                "mchen@startup.co",
                "refund_processed",
                "in_chat",
                "Hi Michael Chen, just checking in on your recent return. Funds typically post within 3-5 business days—let us know if you need anything else!",
                f_past,
                "sent",
                f_past
            )
        ]
        for f in sample_followups:
            cursor.execute('''
            INSERT INTO followups (
                id, rule_id, conversation_id, customer_name, customer_email,
                trigger_event, channel, message_content, scheduled_for, status, sent_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', f)

    # 9. Seed Hermes-Style Procedural Skills
    cursor.execute('SELECT COUNT(*) FROM agent_skills')
    if cursor.fetchone()[0] == 0:
        skills = [
            (
                "SKL-PROACTIVE-BOOK",
                "proactive-consultation-booking",
                "Proactive Consultation Booking",
                "booking",
                json.dumps(["demo", "sdk", "integration", "enterprise", "architecture", "sizing", "onboarding", "setup", "consult"]),
                "When a customer asks about SDK integration, enterprise deployment, onboarding, or sizing guidance, proactively check next open calendar slots and assign the Proactive Booking Subagent to reserve a tailored specialist session and share the confirmation in chat.",
                1,
                "seeded",
                5,
                5,
                0,
                0.94,
                1
            ),
            (
                "SKL-PROACTIVE-FUP",
                "proactive-delivery-and-refund-checkin",
                "Proactive Delivery & Refund Check-In",
                "followup",
                json.dumps(["shipping", "in transit", "delay", "late", "where is", "refund", "tracking", "customs", "package"]),
                "After answering a tracking, transit delay, or refund inquiry, delegate the Proactive Follow-Up Subagent to schedule a personalized in-chat check-in referencing the order ID and carrier timeline so the customer never has to chase updates.",
                1,
                "seeded",
                8,
                7,
                1,
                0.88,
                1
            ),
            (
                "SKL-RECOVERY-CONCIERGE",
                "low-csat-and-escalation-recovery",
                "Churn & Escalation Recovery Playbook",
                "deescalation",
                json.dumps(["frustrated", "angry", "unhappy", "broken", "damaged", "escalate", "manager", "supervisor", "terrible", "wrong"]),
                "On high-friction escalations or low CSAT ratings (<=2 stars), immediately acknowledge frustration with empathy, delegate the Recovery Concierge Subagent to queue a priority check-in follow-up, and reserve the earliest specialist consultation slot.",
                1,
                "seeded",
                4,
                4,
                0,
                0.92,
                1
            ),
            (
                "SKL-EAST-AFRICA-PAY",
                "east-africa-mobile-money-clarity",
                "East Africa Mobile Money & Delivery Assurance",
                "policy",
                json.dumps(["mpesa", "m-pesa", "mtn", "airtel", "uganda", "kenya", "kampala", "ugx", "kes", "mobile money"]),
                "Confirm zero-markup UGX/KES settlement via M-Pesa, MTN Mobile Money, and Airtel Money, note 7-14 day customs-cleared East Africa shipping, and offer proactive tracking follow-up.",
                1,
                "seeded",
                3,
                3,
                0,
                0.91,
                1
            )
        ]
        for s in skills:
            cursor.execute('''
            INSERT INTO agent_skills (
                id, slug, name, category, trigger_patterns_json, instructions,
                version, source, times_applied, success_count, failure_count,
                effectiveness_score, active
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', s)

    # 10. Seed Hermes-Style Episodic Memories
    cursor.execute('SELECT COUNT(*) FROM agent_memories')
    if cursor.fetchone()[0] == 0:
        memories = [
            (
                "MEM-SEED-001",
                "customer",
                "sarah@example.com",
                "Prefers proactive tracking updates on FedEx deliveries and fast self-service order status confirmations.",
                0.92,
                "conv-101",
                3
            ),
            (
                "MEM-SEED-002",
                "resolution_pattern",
                "sdk-onboarding",
                "Customers asking about Flutter or React Native embedding convert 2.4x faster when proactively booked into a 30-min SVC-TECH slot.",
                0.90,
                "conv-102",
                4
            ),
            (
                "MEM-SEED-003",
                "operational",
                "escalation-sla",
                "Escalated conversations that receive a proactive follow-up check-in within 10 minutes maintain >4.6 avg CSAT.",
                0.95,
                None,
                5
            )
        ]
        for m in memories:
            cursor.execute('''
            INSERT INTO agent_memories (
                id, scope, subject_key, content, confidence, source_conversation_id, times_recalled
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', m)

    # 11. Seed Initial Learning Episode
    cursor.execute('SELECT COUNT(*) FROM learning_episodes')
    if cursor.fetchone()[0] == 0:
        cursor.execute('''
        INSERT INTO learning_episodes (
            id, episode_type, conversation_id, trigger_summary, lesson_learned,
            action_taken, target_skill_id, target_memory_id, delta_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            "LRN-SEED-001",
            "high_csat_reinforcement",
            "conv-101",
            "5-star CSAT received after autonomous order tracking + proactive reminder.",
            "Combining direct order status answers with proactive follow-up scheduling drives 5-star satisfaction.",
            "Reinforced SKL-PROACTIVE-FUP effectiveness score (+0.03) and stored customer preference memory.",
            "SKL-PROACTIVE-FUP",
            "MEM-SEED-001",
            json.dumps({"skill_effectiveness_before": 0.85, "skill_effectiveness_after": 0.88})
        ))

    # 12. Seed Omnichannel Connectors (6 First-Class Channels)
    cursor.execute('SELECT COUNT(*) FROM channel_connectors')
    if cursor.fetchone()[0] == 0:
        connectors = [
            (
                "web_widget", "Web Widget & SDK", "arch_native", 1,
                "/api/chat", "arch-web-verify", "widget.archai.io",
                json.dumps({"embed_mode": "1-line-js", "supports_rich_cards": True}),
                12, 12
            ),
            (
                "whatsapp", "WhatsApp Business", "meta_cloud_api", 1,
                "/api/webhooks/whatsapp", "arch-wa-verify-2026", "+256-700-272-424",
                json.dumps({"session_window_hours": 24, "supports_templates": True}),
                4, 4
            ),
            (
                "email", "Support Email", "smtp_imap_webhook", 1,
                "/api/webhooks/email", "arch-email-verify", "support@archai.io",
                json.dumps({"signature": "— Archie, Arch Agent Support Concierge", "auto_thread": True}),
                3, 3
            ),
            (
                "sms", "SMS / Twilio", "twilio_sms", 1,
                "/api/webhooks/sms", "arch-sms-verify", "+1-415-555-0199",
                json.dumps({"max_segment_chars": 320, "concise_mode": True}),
                2, 2
            ),
            (
                "instagram", "Instagram DM", "meta_graph_ig", 1,
                "/api/webhooks/instagram", "arch-ig-verify-2026", "@archstore.official",
                json.dumps({"auto_reply_story_mentions": True}),
                2, 2
            ),
            (
                "slack", "Slack Connect", "slack_events_api", 1,
                "/api/webhooks/slack", "arch-slack-verify", "#arch-vip-support",
                json.dumps({"thread_replies": True, "vip_routing": True}),
                2, 2
            )
        ]
        for c in connectors:
            cursor.execute('''
            INSERT INTO channel_connectors (
                channel, display_name, provider, enabled, webhook_path, verify_token,
                sender_address, config_json, inbound_count, outbound_count, last_event_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ''', c)

    # 13. Seed Unified Omnichannel Customer Profiles & Cross-Channel Identity Links
    cursor.execute('SELECT COUNT(*) FROM customers')
    if cursor.fetchone()[0] == 0:
        seed_customers = [
            ("CUST-SARAH", "Sarah Connor", "sarah@example.com", "+256700111222", "whatsapp", json.dumps(["vip", "repeat-buyer"]), 2, "whatsapp"),
            ("CUST-DANIEL", "Daniel K.", "daniel@techug.com", "+256772334455", "email", json.dumps(["enterprise", "sdk-beta"]), 2, "email"),
            ("CUST-MICHAEL", "Michael Chen", "mchen@startup.co", "+14155550142", "slack", json.dumps(["founder", "priority"]), 1, "slack"),
        ]
        for cust in seed_customers:
            cursor.execute('''
            INSERT INTO customers (
                id, primary_name, primary_email, primary_phone, preferred_channel,
                tags_json, total_conversations, last_seen_channel
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ''', cust)

        identities = [
            ("CUST-SARAH", "web_widget", "sarah@example.com"),
            ("CUST-SARAH", "whatsapp", "+256700111222"),
            ("CUST-SARAH", "email", "sarah@example.com"),
            ("CUST-DANIEL", "web_widget", "daniel@techug.com"),
            ("CUST-DANIEL", "email", "daniel@techug.com"),
            ("CUST-DANIEL", "instagram", "@daniel.techug"),
            ("CUST-MICHAEL", "slack", "U04MCHEN"),
            ("CUST-MICHAEL", "email", "mchen@startup.co"),
            ("CUST-MICHAEL", "sms", "+14155550142"),
        ]
        for ident in identities:
            cursor.execute('''
            INSERT OR IGNORE INTO channel_identities (customer_id, channel, external_handle, verified)
            VALUES (?, ?, ?, 1)
            ''', ident)

    # 14. Seed Universal Cross-Industry Records (demonstrates multi-sector readiness out of the box)
    cursor.execute('SELECT COUNT(*) FROM domain_records')
    if cursor.fetchone()[0] == 0:
        seed_records = [
            ("REC-1001", "general", "service_request", "Amina Patel", "amina@globalcorp.io", "Annual Account Review & SLA Renewal", "In Progress", "medium", "Client Success", "REF-SLA-2026", "Tomorrow 14:00 UTC", "Preparing renewal summary"),
            ("PAT-3012", "healthcare", "lab_followup", "Grace Nambi", "grace.nambi@mail.com", "Routine Blood Panel & Care Review", "Ready for Review", "high", "Primary Care Team", "LAB-9941", "Today 16:00 UTC", "Doctor review slot recommended"),
            ("CLM-7741", "fintech", "insurance_claim", "David Mugisha", "david@capital.ug", "Comprehensive Motor Glass Claim", "Under Review", "high", "Claims Adjusters", "POL-88291", "2 Business Days", "Photos verified; settlement pending"),
            ("RES-5520", "hospitality", "reservation", "Elena Rossi", "elena@milano.it", "Executive Lakeview Suite (3 Nights)", "Confirmed", "medium", "Front Desk & Concierge", "PNR-882KLA", "Check-in Tomorrow 15:00", "Airport transfer requested"),
            ("PRP-2041", "real_estate", "maintenance_request", "Marcus Vance", "marcus@reside.io", "Unit 4B HVAC Thermostat Calibration", "Scheduled", "high", "Facilities Team", "WO-4091", "Tomorrow 10:00 UTC", "Tenant authorized entry"),
            ("TKT-9012", "saas", "support_ticket", "Daniel K.", "daniel@techug.com", "SAML 2.0 SSO & Webhook Signing Setup", "In Progress", "high", "Solutions Engineering", "JIRA-4182", "Today 17:00 UTC", "Sandbox keys verified"),
            ("STU-4108", "education", "enrollment", "Faith Kemigisha", "faith.k@meridian.edu", "Fall Cohort Data Science Scholarship", "Verified", "medium", "Admissions Office", "ADM-4108", "Decision Released", "Scholarship award confirmed"),
            ("SRV-8810", "telecom", "field_dispatch", "Kato Logistics", "ops@katologistics.ug", "Fiber 500Mbps Router & Static IP Cutover", "Scheduled", "high", "Field Operations", "DIS-8810", "Tomorrow 09:00 UTC", "Router pre-provisioned"),
        ]
        for r in seed_records:
            cursor.execute('''
            INSERT OR IGNORE INTO domain_records (
                id, industry_id, record_type, customer_name, customer_email,
                title, status, priority, assigned_team, reference_code, due_or_eta, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', r)

if __name__ == '__main__':
    seed_database()
    print("Database seeded with sample knowledge base, orders, and conversations.")
