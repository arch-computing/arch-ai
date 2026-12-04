# backend/tools.py
import json
from datetime import datetime, timedelta
from backend.database import db_connection
from backend.rag_engine import rag_engine
from backend.booking_engine import booking_engine
from backend.followup_engine import followup_engine

AVAILABLE_TOOLS_SPEC = [
    {
        "name": "check_order_status",
        "description": "Look up an e-commerce order by its Order ID (e.g. ORD-8821, ORD-9432) to get current shipping status, tracking carrier, tracking number, and delivery date.",
        "parameters": {
            "type": "object",
            "properties": {
                "order_id": {"type": "string", "description": "The unique Order ID, e.g., 'ORD-8821'"}
            },
            "required": ["order_id"]
        }
    },
    {
        "name": "process_refund",
        "description": "Initiate an automated refund or return for an order that is within the 30-day guarantee period.",
        "parameters": {
            "type": "object",
            "properties": {
                "order_id": {"type": "string", "description": "The unique Order ID to refund"},
                "reason": {"type": "string", "description": "The customer's reason for the return or refund"}
            },
            "required": ["order_id", "reason"]
        }
    },
    {
        "name": "schedule_callback",
        "description": "Schedule a phone or email callback with a human specialist at the customer's preferred time.",
        "parameters": {
            "type": "object",
            "properties": {
                "customer_name": {"type": "string", "description": "Name of the customer"},
                "contact_info": {"type": "string", "description": "Phone number or email address"},
                "preferred_time": {"type": "string", "description": "Preferred callback time or date"},
                "topic": {"type": "string", "description": "Brief description of inquiry"}
            },
            "required": ["customer_name", "contact_info", "preferred_time"]
        }
    },
    {
        "name": "escalate_to_human",
        "description": "Seamlessly hand off the conversation to a human support agent when the issue cannot be solved autonomously or customer explicitly requests a person.",
        "parameters": {
            "type": "object",
            "properties": {
                "reason": {"type": "string", "description": "Reason for human escalation"},
                "priority": {"type": "string", "enum": ["low", "medium", "high"], "description": "Urgency level"}
            },
            "required": ["reason"]
        }
    },
    {
        "name": "search_knowledge_base",
        "description": "Query the official store policies, FAQ, and product catalogs to provide factual answers.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "The search query"}
            },
            "required": ["query"]
        }
    },
    {
        "name": "list_available_slots",
        "description": "Check open appointment slots on a given date (YYYY-MM-DD) for demos, technical consults, or sizing sessions.",
        "parameters": {
            "type": "object",
            "properties": {
                "booking_date": {"type": "string", "description": "Date in YYYY-MM-DD format"},
                "service_id": {"type": "string", "description": "Optional service ID or keyword (e.g. SVC-DEMO)"}
            }
        }
    },
    {
        "name": "create_booking",
        "description": "Book an appointment or consultation slot and automatically schedule a reminder follow-up.",
        "parameters": {
            "type": "object",
            "properties": {
                "service_id": {"type": "string", "description": "Service ID or keyword (demo, tech, enterprise, sizing)"},
                "customer_name": {"type": "string", "description": "Customer's full name"},
                "booking_date": {"type": "string", "description": "Date in YYYY-MM-DD format"},
                "start_time": {"type": "string", "description": "Start time in HH:MM 24h format (e.g. 10:00)"},
                "customer_email": {"type": "string", "description": "Optional customer email"},
                "notes": {"type": "string", "description": "Optional booking notes"}
            },
            "required": ["customer_name"]
        }
    },
    {
        "name": "cancel_booking",
        "description": "Cancel an existing booking by its Booking ID (e.g. BKG-4101).",
        "parameters": {
            "type": "object",
            "properties": {
                "booking_id": {"type": "string", "description": "The booking ID to cancel"}
            },
            "required": ["booking_id"]
        }
    },
    {
        "name": "reschedule_booking",
        "description": "Reschedule an existing booking to a new date and/or time slot.",
        "parameters": {
            "type": "object",
            "properties": {
                "booking_id": {"type": "string", "description": "The booking ID to reschedule"},
                "new_date": {"type": "string", "description": "New YYYY-MM-DD date"},
                "new_time": {"type": "string", "description": "New HH:MM time slot"}
            },
            "required": ["booking_id"]
        }
    },
    {
        "name": "schedule_followup",
        "description": "Schedule an automated built-in follow-up reminder or check-in message for a customer.",
        "parameters": {
            "type": "object",
            "properties": {
                "customer_name": {"type": "string", "description": "Customer name"},
                "message_content": {"type": "string", "description": "Follow-up message content"},
                "delay_minutes": {"type": "integer", "description": "Delay in minutes before delivery"},
                "channel": {"type": "string", "enum": ["in_chat", "email_log", "sms_log"], "description": "Delivery channel"}
            },
            "required": ["customer_name", "message_content"]
        }
    },
    {
        "name": "assign_proactive_followup_subagent",
        "description": "Delegate an isolated DeepAgents-style Proactive Follow-Up Subagent to craft and schedule a memory-grounded check-in for a customer.",
        "parameters": {
            "type": "object",
            "properties": {
                "objective": {"type": "string", "description": "Proactive follow-up goal"},
                "customer_name": {"type": "string", "description": "Customer name"},
                "delay_minutes": {"type": "integer", "description": "Minutes until delivery"},
                "order_id": {"type": "string", "description": "Optional order ID to reference"}
            },
            "required": ["objective"]
        }
    },
    {
        "name": "assign_proactive_booking_subagent",
        "description": "Delegate an isolated Proactive Booking Subagent to find the next open slot, reserve the best-matching appointment, and notify the customer.",
        "parameters": {
            "type": "object",
            "properties": {
                "objective": {"type": "string", "description": "Consultation or appointment goal"},
                "customer_name": {"type": "string", "description": "Customer name"},
                "service_id": {"type": "string", "description": "Optional service ID (SVC-DEMO, SVC-TECH, SVC-VIP, SVC-FIT)"},
                "booking_date": {"type": "string", "description": "Optional preferred YYYY-MM-DD date"}
            },
            "required": ["objective"]
        }
    },
    {
        "name": "recall_agent_memory",
        "description": "Recall Hermes persistent episodic memories and learned procedural skills relevant to a customer or topic.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Topic or customer query"},
                "subject_key": {"type": "string", "description": "Optional customer email or identifier"}
            },
            "required": ["query"]
        }
    },
    {
        "name": "run_self_learning_cycle",
        "description": "Trigger the Hermes closed self-learning and self-improvement loop to distill human resolutions, upgrade skills, and calibrate thresholds.",
        "parameters": {
            "type": "object",
            "properties": {}
        }
    },
    {
        "name": "lookup_domain_record",
        "description": "Look up any sector record by ID across industries (e.g., PAT-3012 patient case, CLM-7741 claim, TKT-9012 ticket, RES-5520 reservation, PRP-2041 property request, SRV-8810 service dispatch, REC-1001 request).",
        "parameters": {
            "type": "object",
            "properties": {
                "record_id": {"type": "string", "description": "Universal record ID (e.g., PAT-3012, CLM-7741, TKT-9012, RES-5520, REC-1001)"}
            },
            "required": ["record_id"]
        }
    },
    {
        "name": "create_domain_record",
        "description": "Create a new cross-industry case, ticket, claim, reservation, maintenance work order, or patient request.",
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Short summary of the case or request"},
                "customer_name": {"type": "string", "description": "Customer, patient, client, guest, or student name"},
                "record_type": {"type": "string", "description": "Type of record (e.g., service_request, insurance_claim, lab_followup, maintenance_request)"},
                "priority": {"type": "string", "enum": ["low", "medium", "high"]}
            },
            "required": ["title", "customer_name"]
        }
    }
]

def check_order_status(order_id: str):
    """Retrieve order details from the database."""
    clean_id = order_id.strip().upper()
    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM orders WHERE UPPER(id) = ?', (clean_id,))
        order = cursor.fetchone()

    if not order:
        return {
            "success": False,
            "error": f"No order found matching ID '{order_id}'. Please verify the Order ID (e.g. ORD-8821, ORD-9432)."
        }

    items = json.loads(order['items_json']) if order['items_json'] else []
    return {
        "success": True,
        "order_id": order['id'],
        "customer_name": order['customer_name'],
        "status": order['status'],
        "total_amount": f"${order['total_amount']:.2f} {order['currency']}",
        "tracking_number": order['tracking_number'],
        "carrier": order['carrier'],
        "estimated_delivery": order['estimated_delivery'],
        "order_date": order['order_date'],
        "items": items,
        "is_refunded": order['status'] == 'Refunded',
        "refund_amount": order['refund_amount']
    }

def process_refund(order_id: str, reason: str, conversation_id: str = None):
    """Process an autonomous refund based on business policies."""
    clean_id = order_id.strip().upper()
    with db_connection(commit=True) as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM orders WHERE UPPER(id) = ?', (clean_id,))
        order = cursor.fetchone()

        if not order:
            return {
                "success": False,
                "error": f"Order '{order_id}' was not found. Cannot process refund."
            }

        if order['status'] == 'Refunded':
            return {
                "success": False,
                "error": f"Order '{order['id']}' has already been refunded for ${order['refund_amount']:.2f}."
            }

        # Policy Check: Allow refunds on Delivered or In Transit within 30 days
        try:
            order_dt = datetime.fromisoformat(order['order_date'])
            if datetime.now() - order_dt > timedelta(days=30):
                return {
                    "success": False,
                    "error": f"Order '{order['id']}' is past our 30-day money-back guarantee window. We can escalate this to a supervisor for an exception review."
                }
        except Exception:
            pass

        refund_amt = order['total_amount']
        cursor.execute('''
        UPDATE orders
        SET status = 'Refunded', refund_amount = ?, refund_reason = ?
        WHERE id = ?
        ''', (refund_amt, reason, order['id']))
        customer_name = order['customer_name']
        customer_email = order['customer_email']
        resolved_order_id = order['id']

    followup_engine.trigger_event(
        "refund_processed",
        {
            "order_id": resolved_order_id,
            "refund_amount": f"${refund_amt:.2f}",
            "customer_name": customer_name,
            "customer_email": customer_email,
            "conversation_id": conversation_id,
            "reason": reason,
        },
    )

    return {
        "success": True,
        "order_id": resolved_order_id,
        "refund_amount": f"${refund_amt:.2f}",
        "refund_status": "Approved & Processed",
        "reason": reason,
        "timeline": "3 to 5 business days to original payment method",
        "message": f"Refund of ${refund_amt:.2f} has been authorized for order {resolved_order_id}."
    }

def schedule_callback(customer_name: str, contact_info: str, preferred_time: str, topic: str = "General Support"):
    """Schedule a support callback."""
    with db_connection(commit=True) as conn:
        cursor = conn.cursor()
        cursor.execute('''
        INSERT INTO callbacks (customer_name, contact_info, preferred_time, topic)
        VALUES (?, ?, ?, ?)
        ''', (customer_name, contact_info, preferred_time, topic))
        callback_id = cursor.lastrowid

    return {
        "success": True,
        "callback_id": callback_id,
        "customer_name": customer_name,
        "contact_info": contact_info,
        "preferred_time": preferred_time,
        "topic": topic,
        "message": f"Callback successfully scheduled for {customer_name} with a senior specialist for {preferred_time}. We will contact you at {contact_info}."
    }

def escalate_to_human(conversation_id: str, reason: str, priority: str = "medium", handoff_brief: dict = None):
    """Escalate chat to human agent queue with optional structured pre-handoff brief."""
    brief_json = json.dumps(handoff_brief) if handoff_brief else None
    with db_connection(commit=True) as conn:
        cursor = conn.cursor()
        # Ensure parent conversation exists so foreign key constraints always hold
        cursor.execute('''
        INSERT OR IGNORE INTO conversations (id, customer_name, channel, status, resolution_state)
        VALUES (?, 'Valued Customer', 'api', 'escalated', 'unresolved')
        ''', (conversation_id,))

        cursor.execute('''
        UPDATE conversations
        SET status = 'escalated',
            resolution_state = 'unresolved',
            handoff_state = 'handed_off',
            handoff_brief_json = COALESCE(?, handoff_brief_json),
            updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
        ''', (brief_json, conversation_id))

        cursor.execute('''
        INSERT INTO escalations (conversation_id, reason, priority, status, handoff_brief_json)
        VALUES (?, ?, ?, 'pending', ?)
        ''', (conversation_id, reason, priority, brief_json))

        cursor.execute('SELECT customer_name, customer_email FROM conversations WHERE id = ?', (conversation_id,))
        conv_row = cursor.fetchone()
        cust_name = conv_row['customer_name'] if conv_row and conv_row['customer_name'] else 'Valued Customer'
        cust_email = conv_row['customer_email'] if conv_row and conv_row['customer_email'] else ''

    followup_engine.trigger_event(
        "conversation_escalated",
        {
            "conversation_id": conversation_id,
            "customer_name": cust_name,
            "customer_email": cust_email,
            "reason": reason,
            "priority": priority,
        },
    )

    try:
        from backend.notifications import notification_engine
        notification_engine.notify_escalation(
            conversation_id=conversation_id,
            customer_name=cust_name,
            reason=reason,
            priority=priority,
            handoff_brief=handoff_brief,
        )
    except Exception:
        pass

    return {
        "success": True,
        "status": "escalated",
        "conversation_id": conversation_id,
        "reason": reason,
        "priority": priority,
        "estimated_wait": "2-5 minutes",
        "handoff_brief": handoff_brief,
        "message": "I've escalated your ticket to our senior human support team with a full summary brief. A representative will join this chat shortly."
    }

def execute_tool_call(tool_name: str, arguments: dict, conversation_id: str = None):
    """Dispatcher to safely execute tools and capture structured outputs."""
    try:
        if tool_name == "check_order_status":
            return check_order_status(arguments.get("order_id", ""))
        elif tool_name == "process_refund":
            return process_refund(
                arguments.get("order_id", ""),
                arguments.get("reason", "Customer request"),
                conversation_id=conversation_id,
            )
        elif tool_name == "schedule_callback":
            return schedule_callback(
                customer_name=arguments.get("customer_name", "Valued Customer"),
                contact_info=arguments.get("contact_info", ""),
                preferred_time=arguments.get("preferred_time", "Soonest available"),
                topic=arguments.get("topic", "Customer Support")
            )
        elif tool_name == "escalate_to_human":
            cid = conversation_id or arguments.get("conversation_id", "default-conv")
            return escalate_to_human(
                conversation_id=cid,
                reason=arguments.get("reason", "Customer requested human support"),
                priority=arguments.get("priority", "medium"),
                handoff_brief=arguments.get("handoff_brief"),
            )
        elif tool_name == "search_knowledge_base":
            query = arguments.get("query", "")
            return rag_engine.search(query)
        elif tool_name == "list_available_slots":
            return booking_engine.get_available_slots(
                booking_date=arguments.get("booking_date"),
                service_id=arguments.get("service_id"),
            )
        elif tool_name == "create_booking":
            return booking_engine.create_booking(
                service_id=arguments.get("service_id"),
                customer_name=arguments.get("customer_name", "Valued Customer"),
                booking_date=arguments.get("booking_date"),
                start_time=arguments.get("start_time"),
                customer_email=arguments.get("customer_email", ""),
                customer_phone=arguments.get("customer_phone", ""),
                notes=arguments.get("notes", ""),
                conversation_id=conversation_id,
                timezone=arguments.get("timezone", "UTC"),
            )
        elif tool_name == "cancel_booking":
            return booking_engine.update_booking_status(
                booking_id=arguments.get("booking_id", ""),
                status="cancelled",
            )
        elif tool_name == "reschedule_booking":
            return booking_engine.update_booking_status(
                booking_id=arguments.get("booking_id", ""),
                status="rescheduled",
                new_date=arguments.get("new_date"),
                new_time=arguments.get("new_time"),
            )
        elif tool_name == "schedule_followup":
            return followup_engine.schedule_followup(
                customer_name=arguments.get("customer_name", "Valued Customer"),
                message_content=arguments.get("message_content", "Checking back in as requested—how can we assist?"),
                delay_minutes=int(arguments.get("delay_minutes", 30)),
                channel=arguments.get("channel", "in_chat"),
                trigger_event=arguments.get("trigger_event", "chat_request"),
                conversation_id=conversation_id,
                customer_email=arguments.get("customer_email", ""),
            )
        elif tool_name == "assign_proactive_followup_subagent":
            from backend.agent_harness import agent_harness
            return agent_harness.assign_subagent(
                subagent_type="proactive_followup_agent",
                objective=arguments.get("objective", "Proactive customer check-in"),
                conversation_id=conversation_id or arguments.get("conversation_id"),
                customer_name=arguments.get("customer_name"),
                customer_email=arguments.get("customer_email"),
                payload={
                    "delay_minutes": int(arguments.get("delay_minutes", 15)),
                    "order_id": arguments.get("order_id"),
                    "force": bool(arguments.get("force", False)),
                },
            )
        elif tool_name == "assign_proactive_booking_subagent":
            from backend.agent_harness import agent_harness
            return agent_harness.assign_subagent(
                subagent_type="proactive_booking_agent",
                objective=arguments.get("objective", "Proactive specialist consultation"),
                conversation_id=conversation_id or arguments.get("conversation_id"),
                customer_name=arguments.get("customer_name"),
                customer_email=arguments.get("customer_email"),
                payload={
                    "service_id": arguments.get("service_id"),
                    "booking_date": arguments.get("booking_date"),
                    "start_time": arguments.get("start_time"),
                    "force": bool(arguments.get("force", False)),
                },
            )
        elif tool_name == "recall_agent_memory":
            from backend.self_learning import self_learning_engine
            q = arguments.get("query", "")
            return {
                "success": True,
                "memories": self_learning_engine.recall_memories(q, subject_key=arguments.get("subject_key")),
                "skills": self_learning_engine.match_skills(q, increment_usage=False),
            }
        elif tool_name == "run_self_learning_cycle":
            from backend.self_learning import self_learning_engine
            return self_learning_engine.run_self_improvement_cycle()
        elif tool_name == "lookup_domain_record":
            from backend.industry_blueprints import industry_engine
            return industry_engine.get_record(arguments.get("record_id", ""))
        elif tool_name == "create_domain_record":
            from backend.industry_blueprints import industry_engine
            return industry_engine.create_record(
                title=arguments.get("title", "Customer Service Request"),
                customer_name=arguments.get("customer_name", "Valued Customer"),
                record_type=arguments.get("record_type", "service_request"),
                customer_email=arguments.get("customer_email", ""),
                priority=arguments.get("priority", "medium"),
                notes=arguments.get("notes", ""),
            )
        else:
            return {"success": False, "error": f"Unknown tool: {tool_name}"}
    except Exception as e:
        return {"success": False, "error": f"Tool execution failed: {str(e)}"}
