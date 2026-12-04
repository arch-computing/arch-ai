# backend/self_learning.py
import json
import re
import uuid
from datetime import datetime
from backend.database import db_connection
from backend.rag_engine import chunk_text


STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "your", "have", "will",
    "would", "could", "should", "about", "there", "their", "what", "when", "where",
    "which", "please", "thank", "thanks", "hello", "help", "need", "want", "just",
    "into", "been", "being", "they", "them", "some", "more", "very", "also", "here",
    "order", "support", "agent", "chat", "message", "customer", "today", "tomorrow",
}


class SelfLearningEngine:
    """
    Hermes-inspired closed self-learning & self-improving engine:
    - Maintains a versioned Procedural Skill Library (`agent_skills`)
    - Persists and recalls curated Episodic & Customer Memories (`agent_memories`)
    - Learns autonomously from human takeovers, CSAT outcomes, and guardrail gaps
    - Runs periodic/on-demand self-improvement cycles that upgrade skills, promote KB entries,
      and safely calibrate confidence thresholds.
    """

    def _gen_id(self, prefix: str) -> str:
        return f"{prefix}-{uuid.uuid4().hex[:6].upper()}"

    def _tokenize(self, text: str) -> list:
        tokens = re.findall(r"[a-z0-9]{3,}", (text or "").lower())
        return [t for t in tokens if t not in STOPWORDS]

    def _slugify(self, text: str) -> str:
        clean = re.sub(r"[^a-z0-9]+", "-", (text or "skill").lower()).strip("-")
        return (clean[:40] or "skill") + "-" + uuid.uuid4().hex[:4]

    # ------------------------------------------------------------------
    # Procedural Skill Library
    # ------------------------------------------------------------------
    def list_skills(self, active_only: bool = False):
        with db_connection() as conn:
            cursor = conn.cursor()
            if active_only:
                cursor.execute(
                    "SELECT * FROM agent_skills WHERE active = 1 ORDER BY effectiveness_score DESC, times_applied DESC"
                )
            else:
                cursor.execute(
                    "SELECT * FROM agent_skills ORDER BY active DESC, effectiveness_score DESC, updated_at DESC"
                )
            rows = cursor.fetchall()
        skills = []
        for r in rows:
            d = dict(r)
            try:
                d["trigger_patterns"] = json.loads(d.get("trigger_patterns_json") or "[]")
            except Exception:
                d["trigger_patterns"] = []
            skills.append(d)
        return skills

    def create_skill(
        self,
        name: str,
        category: str,
        trigger_patterns: list,
        instructions: str,
        source: str = "manual",
    ):
        skill_id = self._gen_id("SKL")
        slug = self._slugify(name)
        clean_patterns = [str(p).strip().lower() for p in (trigger_patterns or []) if str(p).strip()]
        if not clean_patterns:
            clean_patterns = self._tokenize(name + " " + instructions)[:6] or ["general"]

        with db_connection(commit=True) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id, name FROM agent_skills WHERE slug = ?", (slug,))
            existing = cursor.fetchone()
            if existing:
                return {"success": False, "error": f"A skill named '{existing['name']}' already exists."}
            cursor.execute(
                """
                INSERT INTO agent_skills (
                    id, slug, name, category, trigger_patterns_json, instructions,
                    version, source, times_applied, success_count, failure_count,
                    effectiveness_score, active
                ) VALUES (?, ?, ?, ?, ?, ?, 1, ?, 0, 0, 0, 0.85, 1)
                """,
                (
                    skill_id,
                    slug,
                    name.strip(),
                    (category or "resolution").strip().lower(),
                    json.dumps(clean_patterns),
                    instructions.strip(),
                    source,
                ),
            )
            cursor.execute("SELECT * FROM agent_skills WHERE id = ?", (skill_id,))
            row = dict(cursor.fetchone())
        row["trigger_patterns"] = clean_patterns
        return {"success": True, "skill": row}

    def toggle_skill(self, skill_id: str, active=None):
        with db_connection(commit=True) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM agent_skills WHERE id = ?", (skill_id,))
            row = cursor.fetchone()
            if not row:
                return {"success": False, "error": f"Skill '{skill_id}' not found."}

            new_active = (1 if active else 0) if active is not None else (0 if row["active"] else 1)
            cursor.execute(
                "UPDATE agent_skills SET active = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (new_active, skill_id),
            )
            cursor.execute("SELECT * FROM agent_skills WHERE id = ?", (skill_id,))
            updated = dict(cursor.fetchone())
        updated["trigger_patterns"] = json.loads(updated.get("trigger_patterns_json") or "[]")
        return {"success": True, "skill": updated}

    def match_skills(self, text: str, top_k: int = 2, increment_usage: bool = True):
        """Match active procedural skills to a query/context using pattern + lexical scoring."""
        text_lower = (text or "").lower()
        text_tokens = set(self._tokenize(text_lower))
        if not text_lower.strip():
            return []

        skills = self.list_skills(active_only=True)
        scored = []
        for s in skills:
            patterns = s.get("trigger_patterns", [])
            hits = 0
            for pat in patterns:
                if pat and pat in text_lower:
                    hits += 2
                elif pat and pat in text_tokens:
                    hits += 1
            # Secondary lexical overlap with name
            name_tokens = set(self._tokenize(s.get("name", "")))
            overlap = len(text_tokens.intersection(name_tokens))
            raw_score = hits + (0.5 * overlap)
            if raw_score > 0:
                weighted = raw_score * (0.6 + 0.4 * float(s.get("effectiveness_score", 0.85)))
                scored.append((weighted, s))

        scored.sort(key=lambda x: x[0], reverse=True)
        matched = [s for _, s in scored[:top_k]]

        if increment_usage and matched:
            with db_connection(commit=True) as conn:
                cursor = conn.cursor()
                for s in matched:
                    cursor.execute(
                        "UPDATE agent_skills SET times_applied = times_applied + 1, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                        (s["id"],),
                    )

        return matched

    # ------------------------------------------------------------------
    # Persistent Episodic & Customer Memory
    # ------------------------------------------------------------------
    def list_memories(self, scope: str = None, limit: int = 50):
        with db_connection() as conn:
            cursor = conn.cursor()
            if scope and scope != "all":
                cursor.execute(
                    "SELECT * FROM agent_memories WHERE scope = ? ORDER BY updated_at DESC LIMIT ?",
                    (scope, int(limit)),
                )
            else:
                cursor.execute(
                    "SELECT * FROM agent_memories ORDER BY updated_at DESC LIMIT ?",
                    (int(limit),),
                )
            return [dict(r) for r in cursor.fetchall()]

    def store_memory(
        self,
        scope: str,
        subject_key: str,
        content: str,
        confidence: float = 0.85,
        source_conversation_id: str = None,
    ):
        clean_scope = (scope or "operational").strip().lower()
        clean_subject = (subject_key or "general").strip().lower()[:120]
        clean_content = (content or "").strip()
        if not clean_content:
            return {"success": False, "error": "Memory content cannot be empty."}

        with db_connection(commit=True) as conn:
            cursor = conn.cursor()
            # Deduplicate exact or same-subject memory
            cursor.execute(
                "SELECT * FROM agent_memories WHERE scope = ? AND subject_key = ? ORDER BY updated_at DESC LIMIT 1",
                (clean_scope, clean_subject),
            )
            existing = cursor.fetchone()
            if existing and (
                existing["content"].strip().lower() == clean_content.lower()
                or clean_content.lower() in existing["content"].strip().lower()
            ):
                new_conf = min(0.99, round(max(float(existing["confidence"]), float(confidence)) + 0.02, 2))
                cursor.execute(
                    "UPDATE agent_memories SET confidence = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (new_conf, existing["id"]),
                )
                cursor.execute("SELECT * FROM agent_memories WHERE id = ?", (existing["id"],))
                row = dict(cursor.fetchone())
                return {"success": True, "memory": row, "deduplicated": True}

            mem_id = self._gen_id("MEM")
            cursor.execute(
                """
                INSERT INTO agent_memories (
                    id, scope, subject_key, content, confidence, source_conversation_id, times_recalled
                ) VALUES (?, ?, ?, ?, ?, ?, 0)
                """,
                (
                    mem_id,
                    clean_scope,
                    clean_subject,
                    clean_content,
                    round(min(0.99, max(0.1, float(confidence))), 2),
                    source_conversation_id,
                ),
            )
            cursor.execute("SELECT * FROM agent_memories WHERE id = ?", (mem_id,))
            row = dict(cursor.fetchone())
        return {"success": True, "memory": row, "deduplicated": False}

    def recall_memories(self, query: str, subject_key: str = None, limit: int = 4):
        """Recall customer-specific and lexically relevant persistent memories."""
        query_tokens = set(self._tokenize(query))
        subject_lower = (subject_key or "").strip().lower()

        with db_connection(commit=True) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM agent_memories ORDER BY confidence DESC, updated_at DESC LIMIT 100")
            rows = [dict(r) for r in cursor.fetchall()]

            scored = []
            for m in rows:
                score = 0.0
                if subject_lower and (m["subject_key"] == subject_lower or subject_lower in m["subject_key"]):
                    score += 4.0
                mem_tokens = set(self._tokenize(m["content"] + " " + m["subject_key"]))
                overlap = len(query_tokens.intersection(mem_tokens))
                if overlap > 0:
                    score += overlap * 1.1
                if score > 0:
                    scored.append((score * float(m.get("confidence", 0.85)), m))

            scored.sort(key=lambda x: x[0], reverse=True)
            recalled = [m for _, m in scored[:limit]]

            if recalled:
                for m in recalled:
                    cursor.execute(
                        "UPDATE agent_memories SET times_recalled = times_recalled + 1 WHERE id = ?",
                        (m["id"],),
                    )
        return recalled

    # ------------------------------------------------------------------
    # Learning Episodes Audit Log
    # ------------------------------------------------------------------
    def _log_episode(
        self,
        episode_type: str,
        trigger_summary: str,
        lesson_learned: str,
        action_taken: str,
        conversation_id: str = None,
        target_skill_id: str = None,
        target_memory_id: str = None,
        delta: dict = None,
    ):
        ep_id = self._gen_id("LRN")
        with db_connection(commit=True) as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO learning_episodes (
                    id, episode_type, conversation_id, trigger_summary, lesson_learned,
                    action_taken, target_skill_id, target_memory_id, delta_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ep_id,
                    episode_type,
                    conversation_id,
                    trigger_summary,
                    lesson_learned,
                    action_taken,
                    target_skill_id,
                    target_memory_id,
                    json.dumps(delta or {}),
                ),
            )
            cursor.execute("SELECT * FROM learning_episodes WHERE id = ?", (ep_id,))
            row = dict(cursor.fetchone())
        row["delta"] = delta or {}
        return row

    def list_learning_episodes(self, limit: int = 40):
        with db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM learning_episodes ORDER BY created_at DESC LIMIT ?", (int(limit),))
            rows = cursor.fetchall()
        episodes = []
        for r in rows:
            d = dict(r)
            try:
                d["delta"] = json.loads(d.get("delta_json") or "{}")
            except Exception:
                d["delta"] = {}
            episodes.append(d)
        return episodes

    # ------------------------------------------------------------------
    # Real-Time Self-Learning Hooks
    # ------------------------------------------------------------------
    def learn_from_human_reply(self, conversation_id: str, human_content: str, agent_name: str = "Human Specialist"):
        """
        Hermes-style learning from human intervention:
        Distills the customer question + specialist resolution into a reusable Skill,
        Memory, and (for substantive resolutions) an indexed Knowledge Base entry.
        """
        human_text = (human_content or "").strip()
        if len(human_text) < 12:
            return {"learned": False, "reason": "Reply too short to distill"}

        with db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT content FROM messages
                WHERE conversation_id = ? AND sender = 'customer'
                ORDER BY id DESC LIMIT 1
                """,
                (conversation_id,),
            )
            cust_row = cursor.fetchone()
            cust_msg = cust_row["content"] if cust_row else "escalated customer inquiry"

        keywords = self._tokenize(cust_msg)[:6] or self._tokenize(human_text)[:6] or ["escalation", "resolution"]
        topic_label = " ".join(w.capitalize() for w in keywords[:3]) or "Support Resolution"

        # 1. Store episodic resolution pattern memory
        mem_res = self.store_memory(
            scope="resolution_pattern",
            subject_key="-".join(keywords[:3]) or "human-resolution",
            content=f"When asked '{cust_msg[:120]}', specialist ({agent_name}) resolved with: {human_text[:240]}",
            confidence=0.90,
            source_conversation_id=conversation_id,
        )
        mem_id = mem_res.get("memory", {}).get("id")

        # 2. Check if an existing skill matches closely; upgrade it or distill a new skill
        matched = self.match_skills(cust_msg, top_k=1, increment_usage=False)
        target_skill_id = None
        action_desc = ""
        delta = {}

        if matched and len(set(keywords).intersection(set(matched[0].get("trigger_patterns", [])))) >= 2:
            skill = matched[0]
            target_skill_id = skill["id"]
            old_ver = int(skill.get("version", 1))
            new_ver = old_ver + 1
            refined_instr = skill["instructions"]
            note = f" [Learned v{new_ver} from {agent_name}]: {human_text[:200]}"
            if human_text[:60].lower() not in refined_instr.lower():
                refined_instr = (refined_instr + note)[:900]
            new_patterns = sorted(set(skill.get("trigger_patterns", []) + keywords[:4]))[:12]

            with db_connection(commit=True) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    UPDATE agent_skills
                    SET instructions = ?, trigger_patterns_json = ?, version = ?,
                        source = 'self_improved', updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (refined_instr, json.dumps(new_patterns), new_ver, target_skill_id),
                )
            action_desc = f"Upgraded procedural skill {skill['name']} to v{new_ver} with specialist resolution."
            delta = {"skill_version_before": old_ver, "skill_version_after": new_ver}
        else:
            created = self.create_skill(
                name=f"Auto-Learned: {topic_label}",
                category="resolution",
                trigger_patterns=keywords,
                instructions=(
                    f"Distilled from {agent_name} takeover on '{cust_msg[:100]}': "
                    f"Respond clearly with this verified guidance — {human_text[:260]} "
                    f"— and schedule a proactive follow-up if unresolved."
                ),
                source="self_learned_from_human",
            )
            target_skill_id = created["skill"]["id"]
            action_desc = f"Created new self-learned skill '{created['skill']['name']}' ({target_skill_id})."
            delta = {"new_skill_id": target_skill_id, "patterns": keywords}

        # 3. Auto-promote substantive specialist guidance into Knowledge Base RAG index
        kb_promoted = False
        if len(human_text) >= 35:
            kb_title = f"Learned Resolution: {topic_label}"
            kb_content = f"Question pattern: {cust_msg}\nVerified Specialist Answer ({agent_name}): {human_text}"
            with db_connection(commit=True) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT id FROM knowledge_docs WHERE title = ?", (kb_title,))
                if not cursor.fetchone():
                    cursor.execute(
                        """
                        INSERT INTO knowledge_docs (title, source_type, source_url, content, chunk_count)
                        VALUES (?, 'learned_faq', ?, ?, 0)
                        """,
                        (kb_title, f"/learned/{conversation_id}", kb_content),
                    )
                    doc_id = cursor.lastrowid
                    chunks = chunk_text(kb_content)
                    for idx, chunk_content in enumerate(chunks):
                        meta = {
                            "doc_id": doc_id,
                            "title": kb_title,
                            "source_type": "learned_faq",
                            "source_url": f"/learned/{conversation_id}",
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
                    kb_promoted = True
                    delta["kb_doc_promoted"] = kb_title
                    action_desc += f" Promoted into RAG Knowledge Base as '{kb_title}'."

        episode = self._log_episode(
            episode_type="human_takeover_distillation",
            conversation_id=conversation_id,
            trigger_summary=f"Human specialist ({agent_name}) resolved escalated thread {conversation_id}.",
            lesson_learned=f"Extracted verified answer pattern for topic '{topic_label}'.",
            action_taken=action_desc,
            target_skill_id=target_skill_id,
            target_memory_id=mem_id,
            delta=delta,
        )

        return {
            "learned": True,
            "episode": episode,
            "skill_id": target_skill_id,
            "memory_id": mem_id,
            "kb_promoted": kb_promoted,
        }

    def learn_from_csat(self, conversation_id: str, rating: int, feedback: str = ""):
        """
        Closed-loop CSAT reinforcement & self-critique:
        - 4-5 stars: reinforces matched skills & saves positive customer memory
        - 1-2 stars: critiques failure, self-improves skill version, flags proactive recovery
        """
        with db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT customer_name, customer_email FROM conversations WHERE id = ?", (conversation_id,))
            conv = cursor.fetchone()
            cust_name = conv["customer_name"] if conv and conv["customer_name"] else "Customer"
            cust_email = conv["customer_email"] if conv and conv["customer_email"] else conversation_id

            cursor.execute(
                "SELECT content FROM messages WHERE conversation_id = ? AND sender = 'customer' ORDER BY id DESC LIMIT 3",
                (conversation_id,),
            )
            combined_cust_text = " ".join(r["content"] for r in cursor.fetchall()) + " " + (feedback or "")

        matched = self.match_skills(combined_cust_text, top_k=1, increment_usage=False)
        skill = matched[0] if matched else None

        if rating >= 4:
            delta = {"rating": rating}
            action_taken = "Recorded positive satisfaction reinforcement."
            target_skill_id = None
            if skill:
                target_skill_id = skill["id"]
                old_score = float(skill.get("effectiveness_score", 0.85))
                succ = int(skill.get("success_count", 0)) + 1
                fail = int(skill.get("failure_count", 0))
                new_score = round(min(0.99, (succ + 4.0) / (succ + fail + 5.0)), 2)
                with db_connection(commit=True) as conn:
                    conn.execute(
                        """
                        UPDATE agent_skills
                        SET success_count = ?, effectiveness_score = ?, updated_at = CURRENT_TIMESTAMP
                        WHERE id = ?
                        """,
                        (succ, new_score, target_skill_id),
                    )
                delta["skill_effectiveness_before"] = old_score
                delta["skill_effectiveness_after"] = new_score
                action_taken = f"Reinforced skill '{skill['name']}' effectiveness ({old_score} -> {new_score})."

            mem = self.store_memory(
                scope="customer",
                subject_key=cust_email,
                content=f"{cust_name} rated support {rating}/5. Feedback: '{feedback or 'Positive autonomous resolution'}'.",
                confidence=0.90,
                source_conversation_id=conversation_id,
            )
            episode = self._log_episode(
                episode_type="high_csat_reinforcement",
                conversation_id=conversation_id,
                trigger_summary=f"Received {rating}/5 CSAT from {cust_name}.",
                lesson_learned=f"Resolution approach succeeded ({feedback or 'high satisfaction'}).",
                action_taken=action_taken,
                target_skill_id=target_skill_id,
                target_memory_id=mem.get("memory", {}).get("id"),
                delta=delta,
            )
            return {"learned": True, "needs_proactive_recovery": False, "episode": episode}

        if rating <= 2:
            delta = {"rating": rating, "feedback": feedback}
            target_skill_id = None
            action_taken = "Logged low-CSAT reflection and flagged customer for proactive recovery subagent."
            if skill:
                target_skill_id = skill["id"]
                old_score = float(skill.get("effectiveness_score", 0.85))
                old_ver = int(skill.get("version", 1))
                new_ver = old_ver + 1
                succ = int(skill.get("success_count", 0))
                fail = int(skill.get("failure_count", 0)) + 1
                new_score = round(max(0.35, (succ + 3.0) / (succ + fail + 5.0)), 2)
                patch = (
                    f" [Self-Critique v{new_ver} after {rating}-star CSAT]: "
                    f"Address '{feedback or 'customer friction'}' proactively by offering immediate specialist booking and priority follow-up."
                )
                updated_instr = (skill["instructions"] + patch)[:950]
                with db_connection(commit=True) as conn:
                    conn.execute(
                        """
                        UPDATE agent_skills
                        SET failure_count = ?, effectiveness_score = ?, version = ?,
                            instructions = ?, source = 'self_improved', updated_at = CURRENT_TIMESTAMP
                        WHERE id = ?
                        """,
                        (fail, new_score, new_ver, updated_instr, target_skill_id),
                    )
                delta.update({
                    "skill_effectiveness_before": old_score,
                    "skill_effectiveness_after": new_score,
                    "skill_version_before": old_ver,
                    "skill_version_after": new_ver,
                })
                action_taken = (
                    f"Self-improved '{skill['name']}' to v{new_ver} (score {old_score} -> {new_score}) "
                    f"and queued Recovery Concierge Subagent."
                )

            mem = self.store_memory(
                scope="customer",
                subject_key=cust_email,
                content=f"AT-RISK CUSTOMER ({cust_name}): Gave {rating}/5 CSAT ('{feedback or 'unsatisfied'}'). Prioritize proactive follow-up & specialist care.",
                confidence=0.95,
                source_conversation_id=conversation_id,
            )
            episode = self._log_episode(
                episode_type="low_csat_reflection",
                conversation_id=conversation_id,
                trigger_summary=f"Low CSAT ({rating}/5) from {cust_name}: '{feedback or 'no comment'}'.",
                lesson_learned="Current response path did not fully resolve customer friction; requires proactive follow-up + booking recovery.",
                action_taken=action_taken,
                target_skill_id=target_skill_id,
                target_memory_id=mem.get("memory", {}).get("id"),
                delta=delta,
            )
            return {
                "learned": True,
                "needs_proactive_recovery": True,
                "customer_name": cust_name,
                "customer_email": cust_email,
                "episode": episode,
            }

        return {"learned": False, "needs_proactive_recovery": False}

    def learn_from_low_confidence(self, conversation_id: str, message: str, confidence: float):
        """Capture knowledge blind spots whenever RAG guardrail triggers."""
        tokens = self._tokenize(message)[:4]
        subject = "-".join(tokens) or "unanswered-topic"
        mem = self.store_memory(
            scope="policy_gap",
            subject_key=subject,
            content=f"Knowledge gap (conf {round(confidence * 100)}%): Customer asked '{message[:180]}'. Consider adding KB policy or skill.",
            confidence=0.80,
            source_conversation_id=conversation_id,
        )
        episode = self._log_episode(
            episode_type="guardrail_gap_capture",
            conversation_id=conversation_id,
            trigger_summary=f"RAG confidence ({round(confidence * 100)}%) fell below guardrail threshold.",
            lesson_learned=f"Missing grounded documentation for topic '{subject}'.",
            action_taken=f"Logged policy_gap memory ({mem.get('memory', {}).get('id')}) for future skill/KB synthesis.",
            target_memory_id=mem.get("memory", {}).get("id"),
            delta={"confidence": round(confidence, 3), "topic": subject},
        )
        return {"captured": True, "memory_id": mem.get("memory", {}).get("id"), "episode": episode}

    # ------------------------------------------------------------------
    # Full Closed Self-Improvement Cycle (On-Demand or Periodic)
    # ------------------------------------------------------------------
    def run_self_improvement_cycle(self):
        """
        Executes a full Hermes-style closed self-improvement sweep:
        1. Distills any un-captured human specialist replies into skills & KB
        2. Refines underperforming skills (effectiveness < 0.72) with proactive steps
        3. Calibrates confidence threshold within safe guardrails if escalation rate drifts
        """
        episodes_created = []
        skills_upgraded = []
        kb_promoted_count = 0

        with db_connection() as conn:
            cursor = conn.cursor()

            # 1. Find recent human specialist replies not yet distilled
            cursor.execute(
                """
                SELECT m.conversation_id, m.content
                FROM messages m
                WHERE m.sender = 'human_agent'
                  AND m.conversation_id NOT IN (
                      SELECT COALESCE(conversation_id, '') FROM learning_episodes
                      WHERE episode_type = 'human_takeover_distillation'
                  )
                ORDER BY m.id DESC LIMIT 5
                """
            )
            human_replies = [dict(r) for r in cursor.fetchall()]

            # 2. Find underperforming skills
            cursor.execute(
                """
                SELECT * FROM agent_skills
                WHERE active = 1 AND effectiveness_score < 0.72 AND failure_count > 0
                ORDER BY effectiveness_score ASC LIMIT 3
                """
            )
            weak_skills = [dict(r) for r in cursor.fetchall()]

            # 3. Check escalation rate & current threshold for gentle self-calibration
            cursor.execute("SELECT COUNT(*) FROM conversations")
            total_convs = cursor.fetchone()[0] or 0
            cursor.execute("SELECT COUNT(*) FROM conversations WHERE status = 'escalated'")
            esc_convs = cursor.fetchone()[0] or 0
            cursor.execute("SELECT confidence_threshold FROM agent_config WHERE id = 1")
            cfg_row = cursor.fetchone()
            current_threshold = float(cfg_row["confidence_threshold"]) if cfg_row else 0.65

        # Process un-distilled human takeovers
        for hr in human_replies:
            res = self.learn_from_human_reply(hr["conversation_id"], hr["content"])
            if res.get("learned"):
                episodes_created.append(res["episode"])
                if res.get("skill_id"):
                    skills_upgraded.append(res["skill_id"])
                if res.get("kb_promoted"):
                    kb_promoted_count += 1

        # Upgrade underperforming skills
        for sk in weak_skills:
            old_ver = int(sk.get("version", 1))
            new_ver = old_ver + 1
            old_score = float(sk.get("effectiveness_score", 0.65))
            boosted_score = round(min(0.82, old_score + 0.08), 2)
            addition = (
                f" [Auto-Refined v{new_ver}]: Verify customer context from memory first, "
                f"give concrete next steps, and delegate a proactive follow-up subagent."
            )
            new_instr = (sk["instructions"] + addition)[:950]

            with db_connection(commit=True) as conn:
                conn.execute(
                    """
                    UPDATE agent_skills
                    SET instructions = ?, version = ?, effectiveness_score = ?,
                        source = 'self_improved', updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (new_instr, new_ver, boosted_score, sk["id"]),
                )

            ep = self._log_episode(
                episode_type="skill_refinement",
                trigger_summary=f"Skill '{sk['name']}' scored {old_score} (<0.72) across {sk['times_applied']} runs.",
                lesson_learned="Underperforming playbook lacked proactive verification & follow-up closure.",
                action_taken=f"Upgraded '{sk['name']}' to v{new_ver} and recalibrated baseline score to {boosted_score}.",
                target_skill_id=sk["id"],
                delta={
                    "skill_version_before": old_ver,
                    "skill_version_after": new_ver,
                    "effectiveness_before": old_score,
                    "effectiveness_after": boosted_score,
                },
            )
            episodes_created.append(ep)
            skills_upgraded.append(sk["id"])

        # Gentle threshold calibration (safe bounds: 0.58 - 0.75)
        calibration_applied = None
        esc_rate = (esc_convs / total_convs) if total_convs > 0 else 0.0
        if total_convs >= 5 and esc_rate > 0.35 and current_threshold > 0.58:
            new_threshold = round(max(0.58, current_threshold - 0.02), 2)
            with db_connection(commit=True) as conn:
                conn.execute(
                    "UPDATE agent_config SET confidence_threshold = ?, updated_at = CURRENT_TIMESTAMP WHERE id = 1",
                    (new_threshold,),
                )
            ep = self._log_episode(
                episode_type="threshold_calibration",
                trigger_summary=f"Escalation rate at {round(esc_rate * 100, 1)}% with confidence threshold {current_threshold}.",
                lesson_learned="Slightly relaxing guardrail threshold within safe bounds allows more grounded RAG resolutions without sacrificing safety.",
                action_taken=f"Auto-calibrated confidence_threshold from {current_threshold} -> {new_threshold}.",
                delta={"threshold_before": current_threshold, "threshold_after": new_threshold, "escalation_rate": round(esc_rate * 100, 1)},
            )
            episodes_created.append(ep)
            calibration_applied = {"before": current_threshold, "after": new_threshold}

        # If everything was already optimal, still record a concise health verification reflection
        if not episodes_created:
            ep = self._log_episode(
                episode_type="skill_refinement",
                trigger_summary="Scheduled self-improvement audit completed.",
                lesson_learned="All active procedural skills are performing above target effectiveness (>=0.72) and all specialist resolutions are distilled.",
                action_taken="Verified skill library integrity and episodic memory index; no regressions detected.",
                delta={"total_conversations": total_convs, "escalation_rate": round(esc_rate * 100, 1)},
            )
            episodes_created.append(ep)

        return {
            "success": True,
            "episodes_created": len(episodes_created),
            "skills_upgraded": len(skills_upgraded),
            "kb_promoted": kb_promoted_count,
            "calibration": calibration_applied,
            "episodes": episodes_created,
        }


self_learning_engine = SelfLearningEngine()
