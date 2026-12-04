# backend/industry_blueprints.py
import json
import uuid
from backend.database import db_connection
from backend.rag_engine import chunk_text
from backend.self_learning import self_learning_engine


INDUSTRY_BLUEPRINTS = {
    "general": {
        "id": "general",
        "name": "Universal Multi-Sector",
        "sector_badge": "All Industries",
        "tagline": "Flexible customer support, bookings, case tracking & proactive follow-ups for any organization.",
        "brand_color": "#4F46E5",
        "entity_singular": "Case",
        "entity_plural": "Cases & Records",
        "customer_label": "Customer",
        "record_prefix": "REC",
        "agent_title": "AI Concierge & Operations Agent",
        "greeting_message": "Hello! I'm Archie, your AI support concierge. Ask about your account, active case, appointment booking, or policies anytime.",
        "proactive_message": "Need help with a request, booking, or status update? I'm here 24/7 across all channels.",
        "system_prompt": "You are Archie, an autonomous, proactive customer support agent adaptable to any industry. Resolve inquiries using verified Knowledge Base policies, universal records, proactive appointment booking, and automated follow-ups. Escalate sensitive or uncertain issues smoothly.",
        "services": [
            ("SVC-DEMO", "Discovery & Onboarding Session", "Guided walkthrough and setup with a specialist.", 30, "Client Success", "Free"),
            ("SVC-TECH", "Technical Specialist Consultation", "Dedicated troubleshooting or integration session.", 45, "Solutions Engineering", "Free"),
        ],
        "records": [
            ("REC-1001", "general", "service_request", "Amina Patel", "amina@globalcorp.io", "Annual Account Review & SLA Renewal", "In Progress", "medium", "Account Management", "REF-SLA-2026", "Tomorrow 14:00 UTC", "Preparing renewal summary"),
        ],
        "docs": [],
        "skills": [],
    },
    "healthcare": {
        "id": "healthcare",
        "name": "Healthcare & Clinics",
        "sector_badge": "Health & Wellness",
        "tagline": "Patient intake, lab result follow-ups, triage appointment booking & prescription coordination.",
        "brand_color": "#059669",
        "entity_singular": "Patient Case",
        "entity_plural": "Patient Cases",
        "customer_label": "Patient",
        "record_prefix": "PAT",
        "agent_title": "Patient Care & Triage Concierge",
        "greeting_message": "Hello! I'm Archie, your digital patient care coordinator. I can help book clinic visits, check lab status, or coordinate follow-ups.",
        "proactive_message": "Need to book a consultation, check a patient case, or schedule a follow-up?",
        "system_prompt": "You are Archie, a compassionate, privacy-first healthcare patient support coordinator. Help patients schedule doctor consultations, check non-diagnostic case status, and receive proactive care follow-ups. Never give medical diagnoses; escalate clinical emergencies immediately.",
        "services": [
            ("SVC-MED-GP", "General Practitioner Consultation", "In-clinic or telehealth physician consultation.", 30, "Primary Care Team", "Insured / $40"),
            ("SVC-MED-LAB", "Lab Results & Care Follow-Up", "Review diagnostic lab findings with a care nurse.", 20, "Clinical Nursing", "Included"),
        ],
        "records": [
            ("PAT-3012", "healthcare", "lab_followup", "Grace Nambi", "grace.nambi@mail.com", "Routine Blood Panel & Care Review", "Ready for Review", "high", "Primary Care Team", "LAB-9941", "Today 16:00 UTC", "Doctor review slot recommended"),
            ("PAT-3048", "healthcare", "prescription_renewal", "Dr. Samuel Okello", "sam.okello@mail.com", "90-Day Maintenance Prescription Refill", "In Progress", "medium", "Pharmacy Desk", "RX-5512", "Within 24 hours", "Awaiting pharmacy dispatch confirmation"),
        ],
        "docs": [
            (
                "Clinic Hours, Telehealth & Emergency Triage Policy",
                "policy",
                "/healthcare/triage-policy",
                "Clinic Hours & Patient Care Policy: Outpatient consultations run Monday to Saturday from 08:00 to 18:00 UTC. Telehealth video visits are available 7 days a week. Prescription renewals are processed within 24 hours. For chest pain, severe breathing difficulty, or medical emergencies, advise the patient to call local emergency services immediately and escalate to our on-call nurse."
            ),
        ],
        "skills": [
            (
                "Healthcare Proactive Triage & Lab Booking",
                "booking",
                ["doctor", "clinic", "patient", "lab", "results", "prescription", "telehealth", "triage", "appointment"],
                "Acknowledge the patient empathetically without offering medical diagnosis. Proactively assign the Proactive Booking Subagent to reserve a GP or Nursing Lab Review slot and schedule a post-visit care follow-up."
            ),
        ],
    },
    "fintech": {
        "id": "fintech",
        "name": "Banking, FinTech & Insurance",
        "sector_badge": "Financial Services",
        "tagline": "Claims tracking, transaction disputes, KYC onboarding & proactive advisor scheduling.",
        "brand_color": "#0F172A",
        "entity_singular": "Claim / Case",
        "entity_plural": "Claims & Disputes",
        "customer_label": "Client",
        "record_prefix": "CLM",
        "agent_title": "Financial Services & Claims Concierge",
        "greeting_message": "Welcome! I'm Archie, your financial support concierge. I can check claim or dispute status, answer policy questions, or book a financial advisor.",
        "proactive_message": "Checking on a claim, transfer, or KYC verification? Ask anytime.",
        "system_prompt": "You are Archie, a security-conscious banking, fintech, and insurance support specialist. Help clients track claims, card disputes, and KYC onboarding while strictly enforcing PII protection (never request full card numbers, PINs, or CVVs). Proactively schedule advisor consultations and settlement follow-ups.",
        "services": [
            ("SVC-FIN-ADV", "Wealth & Credit Advisor Session", "1-on-1 financial planning, loan, or treasury review.", 30, "Advisory Desk", "Complimentary"),
            ("SVC-FIN-KYC", "Business KYC & Compliance Onboarding", "Fast-track merchant or corporate account verification.", 30, "Compliance Operations", "Free"),
        ],
        "records": [
            ("CLM-7741", "fintech", "insurance_claim", "David Mugisha", "david@capital.ug", "Comprehensive Motor Glass Claim", "Under Review", "high", "Claims Adjusters", "POL-88291", "2 Business Days", "Photos verified; settlement pending"),
            ("CLM-7789", "fintech", "card_dispute", "Claire Dubois", "claire@finops.eu", "Duplicate Merchant Charge Dispute ($240)", "Provisional Credit Issued", "medium", "Disputes Team", "DSP-4410", "5 Business Days", "Proactive follow-up queued on final resolution"),
        ],
        "docs": [
            (
                "Disputes, Claims & KYC Security Policy",
                "policy",
                "/fintech/claims-kyc-policy",
                "Financial Services Policy: Card disputes receive provisional credit review within 2 business days and final chargeback resolution within 10 business days. Insurance claims require policy number and photo documentation. Standard business KYC verification completes within 24 hours. Never share full card numbers, OTP codes, or PINs in chat."
            ),
        ],
        "skills": [
            (
                "FinTech Claim & Dispute Proactive Follow-Up",
                "followup",
                ["claim", "dispute", "chargeback", "kyc", "loan", "wire", "transfer", "policy", "fraud", "advisor"],
                "Protect client PII strictly, confirm claim or dispute timeline clearly, assign the Proactive Follow-Up Subagent to check back on settlement milestones, and offer an advisor consultation for complex requests."
            ),
        ],
    },
    "saas": {
        "id": "saas",
        "name": "B2B SaaS & Technology",
        "sector_badge": "Software & Cloud",
        "tagline": "Technical tickets, API/SDK onboarding, enterprise architecture reviews & renewal check-ins.",
        "brand_color": "#4F46E5",
        "entity_singular": "Ticket",
        "entity_plural": "Support Tickets",
        "customer_label": "Customer",
        "record_prefix": "TKT",
        "agent_title": "Technical Support & Solutions Agent",
        "greeting_message": "Hi! I'm Archie, your technical support and solutions engineer. Ask about API/SDK docs, ticket status, or schedule an architecture walkthrough.",
        "proactive_message": "Integrating our API or checking on a support ticket? I can help right away.",
        "system_prompt": "You are Archie, a B2B SaaS technical support engineer. Resolve API, SSO, webhook, and billing questions accurately, look up active tickets, proactively book Solutions Engineering sessions for complex integrations, and queue incident follow-ups.",
        "services": [
            ("SVC-TECH", "Technical SDK & API Architecture Review", "Hands-on integration review with Solutions Engineering.", 45, "Solutions Engineering", "Free"),
            ("SVC-VIP", "Enterprise Security & SLA Briefing", "Dedicated SOC2, SAML SSO, and custom SLA planning.", 45, "Enterprise Architects", "VIP"),
        ],
        "records": [
            ("TKT-9012", "saas", "support_ticket", "Daniel K.", "daniel@techug.com", "SAML 2.0 SSO & Webhook Signing Setup", "In Progress", "high", "Solutions Engineering", "JIRA-4182", "Today 17:00 UTC", "Sandbox keys verified"),
        ],
        "docs": [
            (
                "SaaS SLA, API Rate Limits & Enterprise SSO",
                "article",
                "/saas/sla-sso-guide",
                "Enterprise SaaS Guide: API rate limits default to 1,000 requests/minute on Growth and 10,000 requests/minute on Enterprise. SAML 2.0 SSO (Okta, Azure AD, Google Workspace) and 99.95% uptime SLA are included on Enterprise plans. Priority 1 incidents receive a 15-minute response SLA."
            ),
        ],
        "skills": [],
    },
    "hospitality": {
        "id": "hospitality",
        "name": "Hospitality, Travel & Aviation",
        "sector_badge": "Travel & Leisure",
        "tagline": "Reservation lookups, itinerary changes, concierge bookings & post-stay experience follow-ups.",
        "brand_color": "#0284C7",
        "entity_singular": "Reservation",
        "entity_plural": "Reservations",
        "customer_label": "Guest",
        "record_prefix": "RES",
        "agent_title": "24/7 Guest Experience Concierge",
        "greeting_message": "Welcome! I'm Archie, your 24/7 travel & hospitality concierge. I can check reservations, arrange airport transfers, or book spa & dining experiences.",
        "proactive_message": "Need early check-in, itinerary help, or concierge reservations?",
        "system_prompt": "You are Archie, a warm, five-star hospitality and travel concierge. Assist guests with reservations, upgrades, flight/transfer coordination, and proactive pre-arrival and post-stay follow-ups.",
        "services": [
            ("SVC-HSP-CONC", "VIP Concierge & Itinerary Planning", "Tailored dining, excursion, and airport transfer planning.", 30, "Guest Relations", "Complimentary"),
            ("SVC-HSP-EVT", "Event & Conference Space Walkthrough", "Private tour or virtual planning for weddings and corporate retreats.", 45, "Events Team", "Free"),
        ],
        "records": [
            ("RES-5520", "hospitality", "reservation", "Elena Rossi", "elena@milano.it", "Executive Lakeview Suite (3 Nights) + Airport Pickup", "Confirmed", "medium", "Front Desk & Concierge", "PNR-882KLA", "Check-in Tomorrow 15:00", "Late arrival noted; airport car requested"),
        ],
        "docs": [
            (
                "Check-In, Cancellation & Airport Transfer Policy",
                "policy",
                "/hospitality/guest-policy",
                "Guest Experience Policy: Standard check-in starts at 15:00 and check-out is at 11:00. Complimentary late check-out until 14:00 is available for loyalty members subject to availability. Flexible bookings can be modified or cancelled free up to 24 hours prior to arrival. Private airport transfers operate 24/7."
            ),
        ],
        "skills": [
            (
                "Hospitality Pre-Arrival & Concierge Booking",
                "booking",
                ["reservation", "hotel", "suite", "check-in", "flight", "airport", "transfer", "spa", "dining", "itinerary"],
                "Welcome the guest warmly, confirm reservation details, proactively offer to reserve concierge services (airport transfer, dining, or event walkthrough), and schedule a pre-arrival follow-up."
            ),
        ],
    },
    "real_estate": {
        "id": "real_estate",
        "name": "Real Estate & Property Management",
        "sector_badge": "PropTech & Housing",
        "tagline": "Property viewing bookings, tenant maintenance dispatch, lease inquiries & broker follow-ups.",
        "brand_color": "#D97706",
        "entity_singular": "Property Request",
        "entity_plural": "Property & Lease Cases",
        "customer_label": "Resident / Buyer",
        "record_prefix": "PRP",
        "agent_title": "Property & Leasing Concierge",
        "greeting_message": "Hello! I'm Archie, your property and leasing assistant. Schedule a viewing, check maintenance work orders, or ask about lease terms.",
        "proactive_message": "Want to book a property viewing or check a maintenance request?",
        "system_prompt": "You are Archie, an efficient real estate and property management concierge. Help buyers and tenants schedule property viewings, track maintenance work orders, and review lease guidelines while delegating proactive inspection bookings and follow-ups.",
        "services": [
            ("SVC-RE-VIEW", "Private Property Viewing & Tour", "In-person or live video tour with a licensed broker.", 45, "Leasing & Sales", "Free"),
            ("SVC-RE-MAINT", "Property Maintenance Technician Visit", "Scheduled HVAC, plumbing, or electrical inspection.", 60, "Facilities Engineering", "Included"),
        ],
        "records": [
            ("PRP-2041", "real_estate", "maintenance_request", "Marcus Vance", "marcus@reside.io", "Unit 4B HVAC Thermostat Calibration", "Scheduled", "high", "Facilities Team", "WO-4091", "Tomorrow 10:00 UTC", "Tenant authorized entry"),
        ],
        "docs": [
            (
                "Leasing Terms, Security Deposits & Maintenance SLA",
                "policy",
                "/real-estate/leasing-policy",
                "Property Management Policy: Emergency maintenance (water leaks, power loss, lockouts) is dispatched within 2 hours 24/7. Routine maintenance requests are completed within 48 hours. Standard residential leases run 12 months with a 1-month refundable security deposit returned within 14 days of move-out inspection."
            ),
        ],
        "skills": [
            (
                "Real Estate Viewing & Maintenance Proactive Booking",
                "booking",
                ["viewing", "tour", "apartment", "property", "lease", "rent", "maintenance", "repair", "hvac", "plumbing"],
                "Clarify unit or property interest, assign the Proactive Booking Subagent to reserve a broker viewing or maintenance technician slot, and schedule a post-visit follow-up."
            ),
        ],
    },
    "education": {
        "id": "education",
        "name": "Education & EdTech",
        "sector_badge": "Learning & Campuses",
        "tagline": "Admissions counseling, enrollment tracking, academic advising bookings & student check-ins.",
        "brand_color": "#7C3AED",
        "entity_singular": "Student Case",
        "entity_plural": "Admissions & Student Cases",
        "customer_label": "Student",
        "record_prefix": "STU",
        "agent_title": "Admissions & Student Success Advisor",
        "greeting_message": "Hi! I'm Archie, your student success and admissions advisor. Ask about programs, scholarships, enrollment status, or book an advising session.",
        "proactive_message": "Questions about admissions, courses, or advising? Let's chat!",
        "system_prompt": "You are Archie, a supportive admissions and student success concierge. Guide prospective and enrolled students on applications, financial aid, course registration, proactive advisor bookings, and deadline follow-ups.",
        "services": [
            ("SVC-EDU-ADM", "Admissions & Scholarship Consultation", "1-on-1 review of program fit, transcripts, and aid.", 30, "Admissions Office", "Free"),
            ("SVC-EDU-ADV", "Academic & Career Advising Session", "Course planning and mentorship check-in.", 30, "Student Success", "Included"),
        ],
        "records": [
            ("STU-4108", "education", "enrollment", "Faith Kemigisha", "faith@campus.edu", "Fall Cohort Data Science Scholarship Application", "Documents Verified", "medium", "Admissions Office", "APP-2026-88", "Decision in 3 days", "Eligible for merit grant"),
        ],
        "docs": [
            (
                "Admissions Deadlines, Tuition Plans & Financial Aid",
                "policy",
                "/education/admissions-policy",
                "Admissions & Aid Policy: Rolling admissions close 14 days before each cohort start date. Flexible monthly tuition installment plans are available with 0% interest. Merit scholarships cover 25% to 50% of tuition and are reviewed within 5 business days of transcript upload."
            ),
        ],
        "skills": [
            (
                "Education Admissions Proactive Advising",
                "booking",
                ["admission", "enroll", "scholarship", "tuition", "course", "cohort", "transcript", "advisor", "student"],
                "Share clear admission/tuition policy details, assign the Proactive Booking Subagent to reserve an Admissions or Academic Advising slot, and queue an application deadline follow-up."
            ),
        ],
    },
    "telecom": {
        "id": "telecom",
        "name": "Telecom, Utilities & Logistics",
        "sector_badge": "Infrastructure & Field Ops",
        "tagline": "Service outage updates, fiber/field technician booking, plan upgrades & SLA follow-ups.",
        "brand_color": "#0EA5E9",
        "entity_singular": "Service Ticket",
        "entity_plural": "Service & Dispatch Tickets",
        "customer_label": "Subscriber",
        "record_prefix": "SRV",
        "agent_title": "Network & Field Support Concierge",
        "greeting_message": "Hello! I'm Archie, your service & network support agent. Check outage status, upgrade your plan, or book a field technician visit.",
        "proactive_message": "Need fiber installation, outage updates, or technician dispatch?",
        "system_prompt": "You are Archie, a reliable telecom, utility, and logistics support agent. Check service tickets and outage ETAs, proactively book field technician dispatch slots, and schedule post-restoration follow-ups.",
        "services": [
            ("SVC-TEL-FIELD", "Field Technician Installation / Repair", "On-site fiber router, meter, or line inspection.", 60, "Field Operations", "Included"),
            ("SVC-TEL-BIZ", "Dedicated Business Bandwidth Consult", "Enterprise leased-line and SLA sizing session.", 30, "Enterprise Networks", "Free"),
        ],
        "records": [
            ("SRV-8810", "telecom", "service_dispatch", "Kato Logistics Ltd", "ops@katologistics.ug", "Fiber 500Mbps Router Upgrade & Static IP Cutover", "Technician Assigned", "high", "Field Operations", "DSP-9021", "Tomorrow 09:00 UTC", "NOC pre-provisioned static IP block"),
        ],
        "docs": [
            (
                "Service Outage SLA, Billing & Installation Policy",
                "policy",
                "/telecom/service-sla",
                "Telecom & Utilities SLA: Fiber installation appointments are completed within 48 hours of booking. Planned maintenance windows occur between 01:00 and 04:00 local time with 24-hour proactive SMS/WhatsApp notices. Verified outages exceeding 6 hours automatically qualify for a pro-rata billing credit."
            ),
        ],
        "skills": [
            (
                "Telecom Outage & Technician Proactive Dispatch",
                "booking",
                ["outage", "internet", "fiber", "router", "technician", "install", "signal", "meter", "dispatch", "bandwidth"],
                "Check active service ticket status, proactively assign the Proactive Booking Subagent for a Field Technician visit when hardware/line issues persist, and schedule a restoration check-in follow-up."
            ),
        ],
    },
    "ecommerce": {
        "id": "ecommerce",
        "name": "E-Commerce & Retail",
        "sector_badge": "Retail & D2C",
        "tagline": "Live order tracking, automated 30-day refunds, sizing consults & post-delivery follow-ups.",
        "brand_color": "#E11D48",
        "entity_singular": "Order",
        "entity_plural": "Orders & Returns",
        "customer_label": "Shopper",
        "record_prefix": "ORD",
        "agent_title": "Shopping & Order Concierge",
        "greeting_message": "Hello! I'm Archie, your 24/7 shopping concierge. Track orders, start a 30-day return, or book a personal sizing consult anytime.",
        "proactive_message": "Need to track an order, check sizing, or process a return?",
        "system_prompt": "You are Archie, a friendly retail & e-commerce support agent. Track orders, process eligible 30-day refunds, answer shipping/sizing policies, and proactively schedule delivery check-ins and sizing consultations.",
        "services": [
            ("SVC-FIT", "Personal Sizing & Product Fit Consult", "Live sizing recommendation and exchange guidance.", 15, "Retail Concierge", "Free"),
        ],
        "records": [],
        "docs": [],
        "skills": [],
    },
}


class IndustryEngine:
    """Manages universal multi-industry blueprints and sector-agnostic domain records."""

    def list_blueprints(self) -> list:
        out = []
        for bp in INDUSTRY_BLUEPRINTS.values():
            out.append({
                "id": bp["id"],
                "name": bp["name"],
                "sector_badge": bp["sector_badge"],
                "tagline": bp["tagline"],
                "brand_color": bp["brand_color"],
                "entity_singular": bp["entity_singular"],
                "entity_plural": bp["entity_plural"],
                "customer_label": bp["customer_label"],
                "record_prefix": bp["record_prefix"],
                "agent_title": bp["agent_title"],
            })
        return out

    def get_active_profile(self) -> dict:
        with db_connection() as conn:
            row = conn.execute("SELECT industry_profile, organization_name FROM agent_config WHERE id = 1").fetchone()
        ind_id = (row["industry_profile"] if row and row["industry_profile"] else "general")
        org_name = (row["organization_name"] if row and row["organization_name"] else "Arch Platform")
        bp = INDUSTRY_BLUEPRINTS.get(ind_id, INDUSTRY_BLUEPRINTS["general"])
        return {
            "industry_id": bp["id"],
            "organization_name": org_name,
            "blueprint": {
                "id": bp["id"],
                "name": bp["name"],
                "sector_badge": bp["sector_badge"],
                "tagline": bp["tagline"],
                "brand_color": bp["brand_color"],
                "entity_singular": bp["entity_singular"],
                "entity_plural": bp["entity_plural"],
                "customer_label": bp["customer_label"],
                "record_prefix": bp["record_prefix"],
            },
        }

    def apply_blueprint(self, industry_id: str, organization_name: str = None, load_starter_pack: bool = True) -> dict:
        bp = INDUSTRY_BLUEPRINTS.get((industry_id or "").strip().lower())
        if not bp:
            return {"success": False, "error": f"Unknown industry blueprint '{industry_id}'."}

        org = (organization_name or "").strip() or f"Arch · {bp['name']}"
        services_added = 0
        records_added = 0
        docs_added = 0
        skills_added = 0

        with db_connection(commit=True) as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE agent_config
                SET industry_profile = ?, organization_name = ?, agent_title = ?,
                    greeting_message = ?, proactive_message = ?, brand_color = ?,
                    system_prompt = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = 1
                """,
                (
                    bp["id"],
                    org,
                    bp["agent_title"],
                    bp["greeting_message"],
                    bp["proactive_message"],
                    bp["brand_color"],
                    bp["system_prompt"],
                ),
            )

            if load_starter_pack:
                for svc in bp.get("services", []):
                    cursor.execute("SELECT id FROM booking_services WHERE id = ?", (svc[0],))
                    if not cursor.fetchone():
                        cursor.execute(
                            """
                            INSERT INTO booking_services (id, name, description, duration_minutes, specialist_team, price_label, active)
                            VALUES (?, ?, ?, ?, ?, ?, 1)
                            """,
                            svc,
                        )
                        services_added += 1

                for rec in bp.get("records", []):
                    cursor.execute("SELECT id FROM domain_records WHERE id = ?", (rec[0],))
                    if not cursor.fetchone():
                        cursor.execute(
                            """
                            INSERT INTO domain_records (
                                id, industry_id, record_type, customer_name, customer_email,
                                title, status, priority, assigned_team, reference_code, due_or_eta, notes
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            rec,
                        )
                        records_added += 1

                for title, source_type, source_url, content in bp.get("docs", []):
                    cursor.execute("SELECT id FROM knowledge_docs WHERE title = ?", (title,))
                    if not cursor.fetchone():
                        cursor.execute(
                            """
                            INSERT INTO knowledge_docs (title, source_type, source_url, content, chunk_count)
                            VALUES (?, ?, ?, ?, 0)
                            """,
                            (title, source_type, source_url, content),
                        )
                        doc_id = cursor.lastrowid
                        chunks = chunk_text(content)
                        for idx, chunk_content in enumerate(chunks):
                            meta = {
                                "doc_id": doc_id,
                                "title": title,
                                "source_type": source_type,
                                "source_url": source_url,
                                "chunk_index": idx,
                            }
                            cursor.execute(
                                """
                                INSERT INTO knowledge_chunks (doc_id, chunk_index, content, metadata_json)
                                VALUES (?, ?, ?, ?)
                                """,
                                (doc_id, idx, chunk_content, json.dumps(meta)),
                            )
                        cursor.execute("UPDATE knowledge_docs SET chunk_count = ? WHERE id = ?", (len(chunks), doc_id))
                        docs_added += 1

        if load_starter_pack:
            existing_names = {s["name"].lower() for s in self_learning_engine.list_skills()}
            for name, category, patterns, instructions in bp.get("skills", []):
                if name.lower() not in existing_names:
                    self_learning_engine.create_skill(
                        name=name,
                        category=category,
                        trigger_patterns=patterns,
                        instructions=instructions,
                        source=f"blueprint_{bp['id']}",
                    )
                    skills_added += 1

        return {
            "success": True,
            "industry_id": bp["id"],
            "organization_name": org,
            "blueprint": self.get_active_profile()["blueprint"],
            "starter_pack": {
                "services_added": services_added,
                "records_added": records_added,
                "docs_added": docs_added,
                "skills_added": skills_added,
            },
        }

    # ------------------------------------------------------------------
    # Universal Cross-Industry Records CRUD
    # ------------------------------------------------------------------
    def list_records(self, industry_id: str = None, status: str = None) -> list:
        query = "SELECT * FROM domain_records WHERE 1=1"
        params = []
        if industry_id and industry_id != "all":
            query += " AND industry_id = ?"
            params.append(industry_id)
        if status and status != "all":
            query += " AND LOWER(status) = LOWER(?)"
            params.append(status)
        query += " ORDER BY updated_at DESC"
        with db_connection() as conn:
            rows = conn.execute(query, params).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["metadata"] = json.loads(d.get("metadata_json") or "{}")
            except Exception:
                d["metadata"] = {}
            out.append(d)
        return out

    def get_record(self, record_id: str) -> dict:
        clean_id = (record_id or "").strip().upper()
        with db_connection() as conn:
            row = conn.execute("SELECT * FROM domain_records WHERE UPPER(id) = ?", (clean_id,)).fetchone()
        if not row:
            return {"success": False, "error": f"No record found matching ID '{record_id}'."}
        d = dict(row)
        d["metadata"] = json.loads(d.get("metadata_json") or "{}")
        return {"success": True, "record": d}

    def create_record(
        self,
        title: str,
        customer_name: str,
        record_type: str = "service_request",
        industry_id: str = None,
        customer_email: str = "",
        status: str = "Open",
        priority: str = "medium",
        assigned_team: str = "Operations",
        reference_code: str = "",
        due_or_eta: str = "Within 24 hours",
        notes: str = "",
        metadata: dict = None,
    ) -> dict:
        active = self.get_active_profile()
        ind = industry_id or active["industry_id"]
        bp = INDUSTRY_BLUEPRINTS.get(ind, INDUSTRY_BLUEPRINTS["general"])
        rec_id = f"{bp['record_prefix']}-{uuid.uuid4().hex[:4].upper()}"

        with db_connection(commit=True) as conn:
            conn.execute(
                """
                INSERT INTO domain_records (
                    id, industry_id, record_type, customer_name, customer_email,
                    title, status, priority, assigned_team, reference_code,
                    due_or_eta, metadata_json, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rec_id,
                    ind,
                    record_type or "service_request",
                    customer_name or "Valued Customer",
                    customer_email or "",
                    title.strip(),
                    status or "Open",
                    priority or "medium",
                    assigned_team or "Operations",
                    reference_code or rec_id,
                    due_or_eta or "Within 24 hours",
                    json.dumps(metadata or {}),
                    notes or "",
                ),
            )
            row = dict(conn.execute("SELECT * FROM domain_records WHERE id = ?", (rec_id,)).fetchone())
        row["metadata"] = metadata or {}
        return {"success": True, "record_id": rec_id, "record": row}

    def update_record_status(self, record_id: str, status: str, notes: str = None) -> dict:
        clean_id = (record_id or "").strip().upper()
        with db_connection(commit=True) as conn:
            existing = conn.execute("SELECT * FROM domain_records WHERE UPPER(id) = ?", (clean_id,)).fetchone()
            if not existing:
                return {"success": False, "error": f"Record '{record_id}' not found."}
            new_notes = notes if notes is not None else existing["notes"]
            conn.execute(
                "UPDATE domain_records SET status = ?, notes = ?, updated_at = CURRENT_TIMESTAMP WHERE UPPER(id) = ?",
                (status.strip(), new_notes, clean_id),
            )
            updated = dict(conn.execute("SELECT * FROM domain_records WHERE UPPER(id) = ?", (clean_id,)).fetchone())
        return {"success": True, "record": updated}


industry_engine = IndustryEngine()
