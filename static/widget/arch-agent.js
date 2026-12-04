/**
 * Arch Agent — Professional-Grade Universal Embeddable Messenger
 * Zero-dependency enterprise widget with AI Chat, Instant Booking, Self-Service Help,
 * Live Human Takeover Sync, Proactive Follow-Up Polling, and CSAT Micro-Surveys.
 */
(function() {
  'use strict';

  if (window.__ArchAgentLoaded) return;
  window.__ArchAgentLoaded = true;

  const scriptTag =
    document.currentScript ||
    document.querySelector('script[src*="widget.js"], script[src*="arch-agent.js"]');
  const rawApiAttr = scriptTag ? (scriptTag.getAttribute('data-api-url') || '').trim() : '';
  const apiUrl = rawApiAttr !== '' ? rawApiAttr.replace(/\/+$/, '') : window.location.origin;

  const STORAGE_KEY = 'arch_agent_conv_id';
  function safeStorageGet(key) {
    try {
      return window.localStorage.getItem(key);
    } catch {
      return null;
    }
  }
  function safeStorageSet(key, val) {
    try {
      window.localStorage.setItem(key, val);
    } catch {
      // Ignore storage quota/privacy restrictions
    }
  }
  function safeStorageRemove(key) {
    try {
      window.localStorage.removeItem(key);
    } catch {
      // Ignore
    }
  }

  function generateConversationId() {
    return 'conv-' + Math.random().toString(36).substring(2, 10) + '-' + Date.now().toString(36);
  }

  const restoredConvId = safeStorageGet(STORAGE_KEY);
  let conversationId = restoredConvId || generateConversationId();
  let hasServerConversation = Boolean(restoredConvId);
  if (!restoredConvId) {
    safeStorageSet(STORAGE_KEY, conversationId);
  }

  const FALLBACK_AVATAR = `${apiUrl}/static/icon.svg`;

  let agentConfig = {
    agent_name: 'Archie',
    agent_title: 'AI Support & Concierge',
    organization_name: 'Arch Platform',
    greeting_message: 'Hello! I am Archie, your AI support concierge. How can I assist with your request, case status, appointment booking, or policies today?',
    proactive_message: 'Need help with a request, booking, or status update? Ask me anytime.',
    brand_color: '#4F46E5',
    avatar_url: FALLBACK_AVATAR,
    industry_profile: 'general'
  };

  const SECTOR_CHIPS = {
    general: [
      { label: 'Check Case #REC-1001', msg: 'Check status of case REC-1001' },
      { label: 'Book a Consultation', msg: 'What available slots do you have tomorrow?' },
      { label: 'Schedule Follow-Up', msg: 'Follow up with me in 20 minutes regarding case REC-1001' },
      { label: 'Human Specialist', msg: 'I want to speak with a human support specialist' }
    ],
    healthcare: [
      { label: 'Patient Case #PAT-3012', msg: 'Check patient case PAT-3012' },
      { label: 'Book Doctor Visit', msg: 'I need a telehealth doctor visit for lab results' },
      { label: 'Clinic Hours & Triage', msg: 'What are your clinic hours and telehealth triage policy?' },
      { label: 'On-Call Nurse', msg: 'I want to speak with a human support specialist' }
    ],
    fintech: [
      { label: 'Check Claim #CLM-7741', msg: 'Check insurance claim CLM-7741' },
      { label: 'Book Advisor', msg: 'I need help from a financial advisor for kyc onboarding' },
      { label: 'Disputes & KYC Policy', msg: 'How long do card disputes and KYC verification take?' },
      { label: 'Human Specialist', msg: 'I want to speak with a human support specialist' }
    ],
    saas: [
      { label: 'Check Ticket #TKT-9012', msg: 'Check status of ticket TKT-9012' },
      { label: 'SDK Walkthrough', msg: 'We need help with Flutter sdk integration and enterprise deployment' },
      { label: 'API Limits & SLA', msg: 'What are your API rate limits and SAML SSO uptime SLA?' },
      { label: 'Support Engineer', msg: 'I want to speak with a human support specialist' }
    ],
    hospitality: [
      { label: 'Reservation #RES-5520', msg: 'Check reservation RES-5520' },
      { label: 'Concierge Booking', msg: 'I need concierge itinerary planning and airport pickup' },
      { label: 'Check-In Policy', msg: 'What is your check-in time and cancellation policy?' },
      { label: 'Front Desk', msg: 'I want to speak with a human support specialist' }
    ],
    real_estate: [
      { label: 'Work Order #PRP-2041', msg: 'Check maintenance request PRP-2041' },
      { label: 'Book Viewing', msg: 'I want to book a property viewing and apartment tour' },
      { label: 'Leasing & SLA', msg: 'What is your emergency maintenance SLA and security deposit policy?' },
      { label: 'Property Manager', msg: 'I want to speak with a human support specialist' }
    ],
    education: [
      { label: 'Application #STU-4108', msg: 'Check student case STU-4108' },
      { label: 'Book Advising', msg: 'I need an admissions advisor and academic advising session' },
      { label: 'Tuition & Aid', msg: 'What are your admissions deadlines, tuition plans, and scholarships?' },
      { label: 'Admissions Team', msg: 'I want to speak with a human support specialist' }
    ],
    telecom: [
      { label: 'Dispatch #SRV-8810', msg: 'Check service ticket SRV-8810' },
      { label: 'Book Technician', msg: 'I need technician dispatch for fiber install' },
      { label: 'Outage & SLA Policy', msg: 'What is your fiber installation timeline and outage billing credit policy?' },
      { label: 'NOC Specialist', msg: 'I want to speak with a human support specialist' }
    ],
    ecommerce: [
      { label: 'Track #ORD-8821', msg: 'Track order ORD-8821' },
      { label: 'Track #ORD-9432', msg: 'Where is order ORD-9432?' },
      { label: 'Return Policy', msg: 'What is your return policy?' },
      { label: 'Human Specialist', msg: 'I want to speak with a human support specialist' }
    ]
  };

  let container = null;
  let linkEl = null;
  let isMounted = false;
  let isOpen = false;
  let isExpanded = false;
  let activeView = 'chat'; // 'chat' | 'book' | 'help'
  let hasShownTeaser = false;
  let teaserTimer = null;
  let csatTimer = null;
  let renderedMessageCount = 0;
  let unreadCount = 0;
  let pollTimer = null;
  let isSending = false;
  let cachedServices = [];
  let cachedDocs = [];
  let selectedBookingSlot = '';
  let sessionToken = 1;
  let historyReqId = 0;
  let slotsReqId = 0;
  const preInitQueue = [];

  // Expose queue-backed public API immediately so calls before DOMContentLoaded are never dropped
  window.ArchAgent = {
    open: () => preInitQueue.push(['open']),
    close: () => preInitQueue.push(['close']),
    sendMessage: (msg) => preInitQueue.push(['sendMessage', msg]),
    refreshConfig: () => preInitQueue.push(['refreshConfig']),
    destroy: () => {
      preInitQueue.length = 0;
      window.__ArchAgentLoaded = false;
    }
  };

  const SVG = {
    chat: '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z"/></svg>',
    chevronDown: '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 9 12 15 18 9"/></svg>',
    close: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>',
    expand: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="15 3 21 3 21 9"/><polyline points="9 21 3 21 3 15"/><line x1="21" y1="3" x2="14" y2="10"/><line x1="3" y1="21" x2="10" y2="14"/></svg>',
    reset: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/></svg>',
    send: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><line x1="22" y1="2" x2="11" y2="13"/><polygon points="22 2 15 22 11 13 2 9 22 2"/></svg>',
    bolt: '<svg viewBox="0 0 24 24" width="11" height="11" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg>',
    user: '<svg viewBox="0 0 24 24" width="11" height="11" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>',
    calendar: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="18" rx="2" ry="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/></svg>',
    help: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/></svg>',
    chatSm: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>',
    shield: '<svg viewBox="0 0 24 24" width="11" height="11" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>',
    star: '<svg viewBox="0 0 24 24" width="21" height="21" fill="currentColor"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/></svg>'
  };

  const TOOL_LABELS = {
    check_order_status: 'Order Lookup',
    process_refund: 'Refund Engine',
    schedule_callback: 'Callback Scheduled',
    escalate_to_human: 'Human Escalation',
    search_knowledge_base: 'Knowledge Search',
    create_booking: 'Appointment Confirmed',
    list_available_slots: 'Slot Availability',
    cancel_booking: 'Booking Cancelled',
    reschedule_booking: 'Booking Rescheduled',
    schedule_followup: 'Follow-Up Scheduled',
    automated_followup: 'Proactive Follow-Up',
    proactive_booking_subagent: 'Proactive Booking Subagent',
    assign_proactive_followup_subagent: 'Proactive Follow-Up Subagent',
    assign_proactive_booking_subagent: 'Proactive Booking Subagent',
    lookup_domain_record: 'Record Status Lookup',
    create_domain_record: 'Case Created'
  };

  function escapeHtml(str) {
    return String(str || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function formatTimeNow(iso) {
    try {
      let normalized = iso;
      if (typeof normalized === 'string' && /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}/.test(normalized)) {
        normalized = normalized.replace(' ', 'T') + (normalized.endsWith('Z') ? '' : 'Z');
      }
      const d = normalized ? new Date(normalized) : new Date();
      if (isNaN(d.getTime())) return 'Now';
      return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    } catch {
      return 'Now';
    }
  }

  function formatMarkdown(text) {
    if (!text) return '';
    const codeSpans = [];
    let safe = escapeHtml(text).replace(/`([^`]+)`/g, (_m, code) => {
      const idx = codeSpans.push(`<code class="arch-inline-code">${code}</code>`) - 1;
      return `@@ARCHCODE${idx}@@`;
    });
    safe = safe
      .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
      .replace(/\*(.*?)\*/g, '<em>$1</em>')
      .replace(/^(?:•|-)\s/gm, '&bull; ')
      .replace(/\n\n/g, '<br><br>')
      .replace(/\n/g, '<br>')
      .replace(/@@ARCHCODE(\d+)@@/g, (_m, i) => codeSpans[Number(i)] || '');
    return safe;
  }

  function todayUtcIso() {
    return new Date().toISOString().slice(0, 10);
  }

  function defaultTomorrowIso() {
    return new Date(Date.now() + 86400000).toISOString().slice(0, 10);
  }

  function bindAvatarFallback(imgEl) {
    if (!imgEl) return;
    imgEl.onerror = () => {
      if (imgEl.dataset.fallbackApplied) return;
      imgEl.dataset.fallbackApplied = '1';
      imgEl.src = FALLBACK_AVATAR;
    };
  }

  function setAvatarSrc(imgEl, url) {
    if (!imgEl) return;
    delete imgEl.dataset.fallbackApplied;
    imgEl.src = url || FALLBACK_AVATAR;
  }

  function greetingMarkup() {
    return `
      <div class="arch-msg-group arch-group-bot" id="arch-greeting-group">
        <div class="arch-msg-meta">
          <span id="arch-greeting-name">${escapeHtml(agentConfig.agent_name)}</span>
          <span>&middot;</span>
          <span>Just now</span>
        </div>
        <div class="arch-msg arch-msg-bot" id="arch-greeting-bubble">
          ${escapeHtml(agentConfig.greeting_message)}
        </div>
      </div>`;
  }

  function ensureStylesheet() {
    if (document.querySelector('link[data-arch-widget-css="1"]')) return;
    linkEl = document.createElement('link');
    linkEl.rel = 'stylesheet';
    linkEl.href = `${apiUrl}/widget.css?v=4`;
    linkEl.setAttribute('data-arch-widget-css', '1');
    (document.head || document.documentElement).appendChild(linkEl);
  }

  function renderWidget() {
    if (isMounted || !document.body) return;
    ensureStylesheet();

    container = document.getElementById('arch-widget-container');
    if (!container) {
      container = document.createElement('div');
      container.id = 'arch-widget-container';
      document.body.appendChild(container);
    }

    container.innerHTML = `
      <!-- Proactive Teaser Card -->
      <div id="arch-teaser-box" class="arch-teaser" role="button" tabindex="0" aria-label="Open support message">
        <button type="button" class="arch-teaser-close" id="arch-close-teaser" aria-label="Dismiss notification">${SVG.close}</button>
        <div class="arch-teaser-avatar-wrap">
          <img class="arch-teaser-avatar" id="arch-teaser-avatar" src="${escapeHtml(agentConfig.avatar_url)}" alt="">
          <span class="arch-teaser-online"></span>
        </div>
        <div class="arch-teaser-body">
          <div class="arch-teaser-label">
            <span id="arch-teaser-agent">${escapeHtml(agentConfig.agent_name)}</span>
            <span class="arch-teaser-pill">Online</span>
          </div>
          <div class="arch-teaser-msg" id="arch-teaser-text">${escapeHtml(agentConfig.proactive_message)}</div>
        </div>
      </div>

      <!-- Floating Launcher -->
      <button type="button" id="arch-launcher-btn" class="arch-launcher" aria-label="Open Customer Support Messenger">
        <span id="arch-icon-open" style="display:flex;">${SVG.chat}</span>
        <span id="arch-icon-close" style="display:none;">${SVG.chevronDown}</span>
        <span id="arch-unread-dot" class="arch-unread-dot">0</span>
      </button>

      <!-- Enterprise Messenger Drawer -->
      <div id="arch-chat-drawer" class="arch-chat-window" role="dialog" aria-label="Arch Agent Support Messenger">
        <!-- Header -->
        <div class="arch-header">
          <div class="arch-header-profile">
            <div class="arch-avatar-wrap">
              <img class="arch-avatar" id="arch-avatar-img" src="${escapeHtml(agentConfig.avatar_url)}" alt="">
              <span class="arch-avatar-status"></span>
            </div>
            <div class="arch-header-info">
              <div class="arch-header-title-row">
                <h4 id="arch-agent-name">${escapeHtml(agentConfig.agent_name)}</h4>
                <span class="arch-ai-pill">AI</span>
              </div>
              <div class="arch-status-badge" id="arch-agent-title">${escapeHtml(agentConfig.agent_title)}</div>
            </div>
          </div>
          <div class="arch-header-actions">
            <button type="button" id="arch-expand-chat" title="Expand / Compact" aria-label="Toggle expanded view">${SVG.expand}</button>
            <button type="button" id="arch-reset-chat" title="New conversation" aria-label="Start new conversation">${SVG.reset}</button>
            <button type="button" id="arch-minimize-chat" title="Close" aria-label="Close messenger">${SVG.close}</button>
          </div>
        </div>

        <!-- Inline Reset Confirmation Bar -->
        <div id="arch-reset-bar" class="arch-reset-confirm" style="display:none;">
          <span>Start a fresh conversation?</span>
          <div class="arch-reset-actions">
            <button type="button" id="arch-reset-yes" class="arch-reset-btn-yes">Reset</button>
            <button type="button" id="arch-reset-no" class="arch-reset-btn-no">Cancel</button>
          </div>
        </div>

        <!-- VIEW 1: LIVE CHAT -->
        <div id="arch-view-chat" class="arch-view arch-view-active">
          <div class="arch-messages" id="arch-messages-box">
            ${greetingMarkup()}
          </div>

          <div class="arch-quick-chips" id="arch-chips-box">
            <button type="button" class="arch-chip" data-msg="Check status of case REC-1001">Check Case #REC-1001</button>
            <button type="button" class="arch-chip" data-msg="What available slots do you have tomorrow?">Book a Consultation</button>
            <button type="button" class="arch-chip" data-msg="Follow up with me in 20 minutes regarding case REC-1001">Schedule Follow-Up</button>
            <button type="button" class="arch-chip" data-msg="I want to speak with a human support specialist">Human Specialist</button>
          </div>

          <div class="arch-composer-wrap">
            <form class="arch-footer" id="arch-chat-form">
              <input type="text" id="arch-chat-input" class="arch-input" placeholder="Ask about a case, booking, policy, or request..." autocomplete="off">
              <button type="submit" class="arch-send-btn" id="arch-send-btn" aria-label="Send message">
                ${SVG.send}
              </button>
            </form>
          </div>
        </div>

        <!-- VIEW 2: INSTANT BOOKING -->
        <div id="arch-view-book" class="arch-view">
          <div class="arch-panel-scroll">
            <div>
              <h5 class="arch-panel-title">Book an Appointment</h5>
              <p class="arch-panel-sub">Select a service and open time slot for instant confirmation.</p>
            </div>
            <form id="arch-book-form" style="display:flex;flex-direction:column;gap:11px;">
              <div>
                <label class="arch-field-label" for="arch-book-service">Service</label>
                <select id="arch-book-service" class="arch-field-select"></select>
              </div>
              <div>
                <label class="arch-field-label" for="arch-book-date">Date</label>
                <input type="date" id="arch-book-date" class="arch-field-input" min="${todayUtcIso()}" value="${defaultTomorrowIso()}" required>
              </div>
              <div>
                <label class="arch-field-label">Available Time Slots (UTC)</label>
                <div id="arch-book-slots" class="arch-slot-grid"></div>
              </div>
              <div>
                <label class="arch-field-label" for="arch-book-name">Your Name</label>
                <input type="text" id="arch-book-name" class="arch-field-input" placeholder="Full name" required>
              </div>
              <div>
                <label class="arch-field-label" for="arch-book-email">Email (for reminders)</label>
                <input type="email" id="arch-book-email" class="arch-field-input" placeholder="you@company.com">
              </div>
              <div id="arch-book-feedback" style="font-size:12px;display:none;"></div>
              <button type="submit" id="arch-book-submit" class="arch-primary-btn">Confirm Appointment</button>
            </form>
          </div>
        </div>

        <!-- VIEW 3: SELF-SERVICE HELP CENTER -->
        <div id="arch-view-help" class="arch-view">
          <div class="arch-panel-scroll">
            <div>
              <h5 class="arch-panel-title">Help Center &amp; Policies</h5>
              <p class="arch-panel-sub">Browse verified guides or ask our AI Concierge directly.</p>
            </div>
            <input type="search" id="arch-help-search" class="arch-field-input" placeholder="Search policies, SLAs, FAQs...">
            <div id="arch-help-list" style="display:flex;flex-direction:column;gap:8px;"></div>
          </div>
        </div>

        <!-- BOTTOM NAVIGATION DOCK -->
        <nav class="arch-dock" aria-label="Messenger Navigation">
          <button type="button" class="arch-dock-btn arch-dock-active" data-view="chat">
            ${SVG.chatSm}
            <span>Chat</span>
          </button>
          <button type="button" class="arch-dock-btn" data-view="book">
            ${SVG.calendar}
            <span>Book</span>
          </button>
          <button type="button" class="arch-dock-btn" data-view="help">
            ${SVG.help}
            <span>Help</span>
          </button>
        </nav>

        <div class="arch-powered">
          ${SVG.shield}
          <span>Protected by Arch AI &middot; Universal Support</span>
        </div>
      </div>
    `;

    bindAvatarFallback(document.getElementById('arch-avatar-img'));
    bindAvatarFallback(document.getElementById('arch-teaser-avatar'));

    isMounted = true;
    bindEvents();
    fetchConfig();
    if (hasServerConversation) {
      loadConversationHistory(true);
    }

    // Flush any queued calls invoked before DOMContentLoaded
    while (preInitQueue.length > 0) {
      const [method, arg] = preInitQueue.shift();
      if (window.ArchAgent && typeof window.ArchAgent[method] === 'function') {
        window.ArchAgent[method](arg);
      }
    }
  }

  function applyBrandColor(color) {
    if (color && container) {
      container.style.setProperty('--arch-primary', color);
      document.documentElement.style.setProperty('--arch-primary', color);
    }
  }

  function updateUnreadBadge(count) {
    unreadCount = Math.max(0, count);
    const dot = document.getElementById('arch-unread-dot');
    if (!dot) return;
    if (unreadCount > 0 && !isOpen) {
      dot.textContent = unreadCount > 9 ? '9+' : String(unreadCount);
      dot.classList.add('arch-visible');
    } else {
      dot.classList.remove('arch-visible');
    }
  }

  function switchView(viewName) {
    activeView = viewName;
    ['chat', 'book', 'help'].forEach(v => {
      const panel = document.getElementById(`arch-view-${v}`);
      if (panel) panel.classList.toggle('arch-view-active', v === viewName);
    });
    if (container) {
      container.querySelectorAll('.arch-dock-btn').forEach(btn => {
        btn.classList.toggle('arch-dock-active', btn.getAttribute('data-view') === viewName);
      });
    }
    if (viewName === 'book') loadBookingPanel();
    if (viewName === 'help') loadHelpPanel();
  }

  function clearTeaserTimer() {
    if (teaserTimer) {
      clearTimeout(teaserTimer);
      teaserTimer = null;
    }
  }

  function fetchConfig() {
    const prevIndustry = agentConfig.industry_profile;
    fetch(`${apiUrl}/api/widget/config`)
      .then(r => {
        if (!r.ok) return fetch(`${apiUrl}/api/agent/config`).then(r2 => (r2.ok ? r2.json() : null));
        return r.json();
      })
      .then(cfg => {
        if (!cfg || typeof cfg !== 'object' || cfg.detail) return;
        agentConfig = Object.assign(agentConfig, cfg);
        applyBrandColor(agentConfig.brand_color);

        const nameEl = document.getElementById('arch-agent-name');
        const titleEl = document.getElementById('arch-agent-title');
        const avatarEl = document.getElementById('arch-avatar-img');
        const teaserAvatar = document.getElementById('arch-teaser-avatar');
        const greetingEl = document.getElementById('arch-greeting-bubble');
        const greetingName = document.getElementById('arch-greeting-name');
        const teaserEl = document.getElementById('arch-teaser-text');
        const teaserAgent = document.getElementById('arch-teaser-agent');

        if (nameEl) nameEl.textContent = agentConfig.agent_name;
        if (greetingName) greetingName.textContent = agentConfig.agent_name;
        if (titleEl) titleEl.textContent = agentConfig.agent_title || 'Online · Replies instantly';
        if (avatarEl) setAvatarSrc(avatarEl, agentConfig.avatar_url);
        if (teaserAvatar) setAvatarSrc(teaserAvatar, agentConfig.avatar_url);
        if (greetingEl) greetingEl.textContent = agentConfig.greeting_message;
        if (teaserEl) teaserEl.textContent = agentConfig.proactive_message;
        if (teaserAgent) teaserAgent.textContent = agentConfig.agent_name;

        const chipsBox = document.getElementById('arch-chips-box');
        const chips = SECTOR_CHIPS[agentConfig.industry_profile || 'general'] || SECTOR_CHIPS.general;
        if (chipsBox && chips) {
          chipsBox.innerHTML = chips.map(c =>
            `<button type="button" class="arch-chip" data-msg="${escapeHtml(c.msg)}">${escapeHtml(c.label)}</button>`
          ).join('');
        }

        // Refresh active secondary panels if industry or config changed
        if (prevIndustry !== agentConfig.industry_profile) {
          cachedServices = [];
          cachedDocs = [];
        }
        if (activeView === 'book') loadBookingPanel();
        if (activeView === 'help') loadHelpPanel();

        if (!hasShownTeaser && !isOpen && !teaserTimer) {
          teaserTimer = setTimeout(() => {
            teaserTimer = null;
            const teaserBox = document.getElementById('arch-teaser-box');
            if (teaserBox && !isOpen && !hasShownTeaser) {
              teaserBox.style.display = 'flex';
            }
            hasShownTeaser = true;
          }, 2200);
        }
      })
      .catch(() => {});
  }

  function loadBookingPanel() {
    const sel = document.getElementById('arch-book-service');
    const dateInput = document.getElementById('arch-book-date');
    const slotsBox = document.getElementById('arch-book-slots');
    if (!sel || !dateInput) return;

    fetch(`${apiUrl}/api/bookings/services`)
      .then(r => {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
      })
      .then(data => {
        cachedServices = data.services || [];
        if (cachedServices.length === 0) {
          sel.innerHTML = '<option value="">No services configured</option>';
          if (slotsBox) {
            slotsBox.innerHTML = '<div style="font-size:11.5px;color:#64748B;grid-column:1/-1;">No bookable services available yet.</div>';
          }
          return;
        }
        sel.innerHTML = cachedServices.map(s =>
          `<option value="${escapeHtml(s.id)}">${escapeHtml(s.name)} (${s.duration_minutes}m)</option>`
        ).join('');
        loadBookingSlots();
      })
      .catch(() => {
        sel.innerHTML = '<option value="">Unable to load services</option>';
        if (slotsBox) {
          slotsBox.innerHTML = '<div style="font-size:11.5px;color:#E11D48;grid-column:1/-1;">Could not load services. Please retry.</div>';
        }
      });
  }

  function loadBookingSlots() {
    const sel = document.getElementById('arch-book-service');
    const dateInput = document.getElementById('arch-book-date');
    const slotsBox = document.getElementById('arch-book-slots');
    if (!slotsBox) return;
    const reqId = ++slotsReqId;
    slotsBox.innerHTML = '<div style="font-size:11.5px;color:#64748B;grid-column:1/-1;">Checking open slots...</div>';
    const qs = new URLSearchParams();
    if (dateInput && dateInput.value) qs.set('date', dateInput.value);
    if (sel && sel.value) qs.set('service_id', sel.value);

    fetch(`${apiUrl}/api/bookings/slots?${qs.toString()}`)
      .then(r => {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
      })
      .then(data => {
        if (reqId !== slotsReqId) return;
        const slots = data.available_slots || [];
        if (slots.length === 0) {
          selectedBookingSlot = '';
          slotsBox.innerHTML = '<div style="font-size:11.5px;color:#B45309;grid-column:1/-1;">No slots left on this date — try another date.</div>';
          return;
        }
        if (!slots.includes(selectedBookingSlot)) selectedBookingSlot = slots[0];
        slotsBox.innerHTML = slots.map(t =>
          `<button type="button" class="arch-slot-btn ${t === selectedBookingSlot ? 'arch-slot-active' : ''}" data-slot="${escapeHtml(t)}">${escapeHtml(t)}</button>`
        ).join('');
      })
      .catch(() => {
        if (reqId !== slotsReqId) return;
        selectedBookingSlot = '';
        slotsBox.innerHTML = '<div style="font-size:11.5px;color:#E11D48;grid-column:1/-1;">Could not load slots.</div>';
      });
  }

  function renderHelpDocs(filterText) {
    const list = document.getElementById('arch-help-list');
    if (!list) return;
    const q = (filterText || '').trim().toLowerCase();
    const filtered = cachedDocs.filter(d =>
      !q || (d.title || '').toLowerCase().includes(q) || (d.content || '').toLowerCase().includes(q)
    );
    if (filtered.length === 0) {
      list.innerHTML = '<div style="font-size:12px;color:#64748B;text-align:center;padding:18px 0;">No matching guides found. Ask our AI Concierge in Chat!</div>';
      return;
    }
    list.innerHTML = filtered.slice(0, 12).map(d => `
      <div class="arch-help-card">
        <div class="arch-help-card-title">${escapeHtml(d.title)}</div>
        <div class="arch-help-card-body">${escapeHtml(d.content)}</div>
        <button type="button" class="arch-help-ask-btn" data-ask="Tell me about ${escapeHtml(d.title)}">Ask ${escapeHtml(agentConfig.agent_name)} &rarr;</button>
      </div>
    `).join('');
  }

  function loadHelpPanel() {
    const list = document.getElementById('arch-help-list');
    if (list && cachedDocs.length === 0) {
      list.innerHTML = '<div style="font-size:12px;color:#64748B;text-align:center;padding:18px 0;">Loading help guides...</div>';
    }
    fetch(`${apiUrl}/api/knowledge`)
      .then(r => {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
      })
      .then(data => {
        cachedDocs = data.documents || [];
        const search = document.getElementById('arch-help-search');
        renderHelpDocs(search ? search.value : '');
      })
      .catch(() => {
        if (list) {
          list.innerHTML = '<div style="font-size:12px;color:#E11D48;text-align:center;padding:18px 0;">Unable to load help articles right now.</div>';
        }
      });
  }

  function startPolling() {
    stopPolling();
    pollTimer = setInterval(() => {
      if (!isSending && hasServerConversation && !document.hidden) {
        loadConversationHistory(false);
      }
    }, 4000);
  }

  function stopPolling() {
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  let keydownHandler = null;
  let visibilityHandler = null;

  function bindEvents() {
    const launcher = document.getElementById('arch-launcher-btn');
    const drawer = document.getElementById('arch-chat-drawer');
    const closeBtn = document.getElementById('arch-minimize-chat');
    const expandBtn = document.getElementById('arch-expand-chat');
    const iconOpen = document.getElementById('arch-icon-open');
    const iconClose = document.getElementById('arch-icon-close');
    const form = document.getElementById('arch-chat-form');
    const input = document.getElementById('arch-chat-input');
    const teaserBox = document.getElementById('arch-teaser-box');
    const closeTeaser = document.getElementById('arch-close-teaser');
    const resetBtn = document.getElementById('arch-reset-chat');
    const resetBar = document.getElementById('arch-reset-bar');
    const resetYes = document.getElementById('arch-reset-yes');
    const resetNo = document.getElementById('arch-reset-no');
    const bookForm = document.getElementById('arch-book-form');
    const bookService = document.getElementById('arch-book-service');
    const bookDate = document.getElementById('arch-book-date');
    const helpSearch = document.getElementById('arch-help-search');

    function toggleChat(open) {
      isOpen = typeof open === 'boolean' ? open : !isOpen;
      if (isOpen) {
        hasShownTeaser = true;
        clearTeaserTimer();
        drawer.classList.add('arch-open');
        iconOpen.style.display = 'none';
        iconClose.style.display = 'flex';
        if (teaserBox) teaserBox.style.display = 'none';
        updateUnreadBadge(0);
        if (activeView === 'chat' && input) input.focus();
      } else {
        drawer.classList.remove('arch-open');
        iconOpen.style.display = 'flex';
        iconClose.style.display = 'none';
      }
    }

    launcher.addEventListener('click', () => toggleChat());
    closeBtn.addEventListener('click', () => toggleChat(false));

    if (expandBtn) {
      expandBtn.addEventListener('click', () => {
        isExpanded = !isExpanded;
        drawer.classList.toggle('arch-expanded', isExpanded);
      });
    }

    keydownHandler = (e) => {
      if (e.key === 'Escape' && isOpen) toggleChat(false);
    };
    document.addEventListener('keydown', keydownHandler);

    visibilityHandler = () => {
      if (!document.hidden && hasServerConversation && !isSending) {
        loadConversationHistory(false);
      }
    };
    document.addEventListener('visibilitychange', visibilityHandler);

    if (closeTeaser) {
      closeTeaser.addEventListener('click', (e) => {
        e.stopPropagation();
        hasShownTeaser = true;
        clearTeaserTimer();
        teaserBox.style.display = 'none';
      });
    }
    if (teaserBox) {
      teaserBox.addEventListener('click', () => toggleChat(true));
      teaserBox.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          toggleChat(true);
        }
      });
    }

    if (resetBtn && resetBar) {
      resetBtn.addEventListener('click', () => {
        resetBar.style.display = resetBar.style.display === 'none' ? 'flex' : 'none';
      });
      resetNo.addEventListener('click', () => {
        resetBar.style.display = 'none';
      });
      resetYes.addEventListener('click', () => {
        resetBar.style.display = 'none';
        sessionToken += 1;
        historyReqId += 1;
        if (csatTimer) {
          clearTimeout(csatTimer);
          csatTimer = null;
        }
        isSending = false;
        const sendBtn = document.getElementById('arch-send-btn');
        if (sendBtn) sendBtn.disabled = false;
        updateUnreadBadge(0);

        safeStorageRemove(STORAGE_KEY);
        conversationId = generateConversationId();
        safeStorageSet(STORAGE_KEY, conversationId);
        hasServerConversation = false;
        renderedMessageCount = 0;

        const box = document.getElementById('arch-messages-box');
        if (box) box.innerHTML = greetingMarkup();
        switchView('chat');
      });
    }

    container.addEventListener('click', (e) => {
      const dockBtn = e.target.closest('.arch-dock-btn');
      if (dockBtn) {
        switchView(dockBtn.getAttribute('data-view'));
        return;
      }
      const chip = e.target.closest('.arch-chip');
      if (chip) {
        const msg = chip.getAttribute('data-msg');
        if (msg) {
          switchView('chat');
          sendUserMessage(msg);
        }
        return;
      }
      const slotBtn = e.target.closest('.arch-slot-btn');
      if (slotBtn) {
        selectedBookingSlot = slotBtn.getAttribute('data-slot') || '';
        container.querySelectorAll('.arch-slot-btn').forEach(b => {
          b.classList.toggle('arch-slot-active', b === slotBtn);
        });
        return;
      }
      const askBtn = e.target.closest('.arch-help-ask-btn');
      if (askBtn) {
        const q = askBtn.getAttribute('data-ask');
        if (q) {
          switchView('chat');
          sendUserMessage(q);
        }
      }
    });

    if (bookService) bookService.addEventListener('change', loadBookingSlots);
    if (bookDate) bookDate.addEventListener('change', loadBookingSlots);

    if (bookForm) {
      bookForm.addEventListener('submit', (e) => {
        e.preventDefault();
        const fb = document.getElementById('arch-book-feedback');
        const submitBtn = document.getElementById('arch-book-submit');
        const nameVal = (document.getElementById('arch-book-name')?.value || '').trim();
        const emailVal = (document.getElementById('arch-book-email')?.value || '').trim();
        const svcVal = bookService?.value || '';
        const dateVal = bookDate?.value || defaultTomorrowIso();
        const chosenSlot = selectedBookingSlot;
        const activeSession = sessionToken;

        if (!nameVal || !chosenSlot) {
          if (fb) {
            fb.style.display = 'block';
            fb.style.color = '#E11D48';
            fb.textContent = 'Please select an available time slot and enter your name.';
          }
          return;
        }
        if (submitBtn) submitBtn.disabled = true;

        fetch(`${apiUrl}/api/bookings`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            service_id: svcVal,
            customer_name: nameVal,
            customer_email: emailVal,
            booking_date: dateVal,
            start_time: chosenSlot,
            conversation_id: conversationId
          })
        })
          .then(async r => {
            const d = await r.json().catch(() => ({}));
            if (!r.ok) throw new Error(d.detail || `Could not confirm slot (HTTP ${r.status})`);
            return d;
          })
          .then(data => {
            if (activeSession !== sessionToken) return;
            const confirmedSlot = data.booking?.start_time || chosenSlot;
            const confirmedDate = data.booking?.booking_date || dateVal;
            const serviceName = data.booking?.service_name || 'Appointment';
            hasServerConversation = true;
            if (fb) {
              fb.style.display = 'block';
              fb.style.color = '#059669';
              fb.textContent = `Confirmed ${data.booking_id} on ${confirmedDate} at ${confirmedSlot} UTC!`;
            }
            switchView('chat');
            appendMessage(
              'ai_agent',
              `📅 **Appointment Confirmed (${data.booking_id})**\n\n• **Service:** ${serviceName}\n• **Date & Time:** ${confirmedDate} at \`${confirmedSlot}\` UTC\n• **Reminder:** Automated confirmation follow-up queued.`,
              { tool: 'create_booking' }
            );
            renderedMessageCount += 1;
            loadBookingSlots();
          })
          .catch(err => {
            if (fb) {
              fb.style.display = 'block';
              fb.style.color = '#E11D48';
              fb.textContent = err.message || 'Booking failed.';
            }
          })
          .finally(() => {
            if (submitBtn) submitBtn.disabled = false;
          });
      });
    }

    if (helpSearch) {
      helpSearch.addEventListener('input', (e) => renderHelpDocs(e.target.value));
    }

    form.addEventListener('submit', (e) => {
      e.preventDefault();
      const text = input.value.trim();
      if (!text || isSending) return;
      input.value = '';
      sendUserMessage(text);
    });

    startPolling();

    window.ArchAgent = {
      open: () => toggleChat(true),
      close: () => toggleChat(false),
      sendMessage: (msg) => {
        toggleChat(true);
        switchView('chat');
        sendUserMessage(msg);
      },
      refreshConfig: () => fetchConfig(),
      destroy: () => {
        stopPolling();
        clearTeaserTimer();
        if (csatTimer) {
          clearTimeout(csatTimer);
          csatTimer = null;
        }
        if (keydownHandler) document.removeEventListener('keydown', keydownHandler);
        if (visibilityHandler) document.removeEventListener('visibilitychange', visibilityHandler);
        if (container && container.parentNode) container.parentNode.removeChild(container);
        isMounted = false;
        window.__ArchAgentLoaded = false;
      }
    };
  }

  function isNearBottom(el) {
    return el.scrollHeight - el.scrollTop - el.clientHeight < 96;
  }

  function appendMessage(sender, content, toolCall, createdAt, forceScroll = true) {
    const box = document.getElementById('arch-messages-box');
    if (!box) return;
    const shouldScroll = forceScroll || isNearBottom(box);

    const group = document.createElement('div');
    const isUser = sender === 'customer';
    const isHuman = sender === 'human_agent';
    group.className = `arch-msg-group ${isUser ? 'arch-group-user' : 'arch-group-bot'}`;

    const senderLabel = isUser ? 'You' : isHuman ? 'Human Specialist' : agentConfig.agent_name;
    const meta = document.createElement('div');
    meta.className = 'arch-msg-meta';
    meta.innerHTML = `<span>${escapeHtml(senderLabel)}</span><span>&middot;</span><span>${escapeHtml(formatTimeNow(createdAt))}</span>`;

    const msgDiv = document.createElement('div');
    if (isUser) {
      msgDiv.className = 'arch-msg arch-msg-user';
      msgDiv.textContent = content;
    } else if (isHuman) {
      msgDiv.className = 'arch-msg arch-msg-human-agent';
      msgDiv.innerHTML = `
        <div class="arch-human-tag">${SVG.user}<span>Live Specialist</span></div>
        <div>${formatMarkdown(content)}</div>
      `;
    } else {
      msgDiv.className = 'arch-msg arch-msg-bot';
      let toolHtml = '';
      if (toolCall && toolCall.tool) {
        const label = TOOL_LABELS[toolCall.tool] || toolCall.tool;
        toolHtml = `<div class="arch-tool-badge">${SVG.bolt}<span>${escapeHtml(label)}</span></div><br>`;
      }
      msgDiv.innerHTML = toolHtml + formatMarkdown(content);
    }

    group.appendChild(meta);
    group.appendChild(msgDiv);
    const csatCard = box.querySelector('.arch-csat-card');
    if (csatCard) {
      box.insertBefore(group, csatCard);
    } else {
      box.appendChild(group);
    }
    if (shouldScroll) {
      box.scrollTop = box.scrollHeight;
    }
  }

  function showTypingIndicator() {
    const box = document.getElementById('arch-messages-box');
    if (!box || document.getElementById('arch-typing-indicator')) return;
    const typing = document.createElement('div');
    typing.id = 'arch-typing-indicator';
    typing.className = 'arch-typing';
    typing.innerHTML = `
      <span class="arch-typing-dots">
        <span class="arch-dot"></span>
        <span class="arch-dot"></span>
        <span class="arch-dot"></span>
      </span>
      <span>${escapeHtml(agentConfig.agent_name)} is thinking…</span>
    `;
    box.appendChild(typing);
    box.scrollTop = box.scrollHeight;
  }

  function hideTypingIndicator() {
    const typing = document.getElementById('arch-typing-indicator');
    if (typing) typing.remove();
  }

  function showCSATPrompt() {
    const box = document.getElementById('arch-messages-box');
    if (!box || box.querySelector('.arch-csat-card')) return;

    const csatDiv = document.createElement('div');
    csatDiv.className = 'arch-csat-card';
    csatDiv.innerHTML = `
      <div style="font-weight:700;font-size:12.5px;color:#0F172A;">How was this experience?</div>
      <div style="font-size:11px;color:#64748B;">Your rating trains ${escapeHtml(agentConfig.agent_name)}'s self-learning loop</div>
      <div class="arch-csat-stars" id="arch-csat-star-row">
        ${[1, 2, 3, 4, 5].map(v => `<button type="button" class="arch-csat-star" data-val="${v}" aria-label="Rate ${v} stars">${SVG.star}</button>`).join('')}
      </div>
      <div id="arch-csat-feedback-box" style="display:none;margin-top:8px;">
        <input type="text" id="arch-csat-input" class="arch-field-input" placeholder="Optional feedback..." style="margin-bottom:7px;">
        <div id="arch-csat-err" style="display:none;color:#E11D48;font-size:11px;margin-bottom:6px;"></div>
        <button type="button" id="arch-csat-submit-btn" class="arch-primary-btn" style="padding:7px 12px;">Submit Rating</button>
      </div>
    `;
    box.appendChild(csatDiv);
    box.scrollTop = box.scrollHeight;

    let selectedRating = 5;
    const stars = csatDiv.querySelectorAll('.arch-csat-star');
    stars.forEach(s => {
      s.addEventListener('click', () => {
        selectedRating = parseInt(s.getAttribute('data-val'), 10);
        stars.forEach(st => {
          st.classList.toggle('active', parseInt(st.getAttribute('data-val'), 10) <= selectedRating);
        });
        const fbBox = csatDiv.querySelector('#arch-csat-feedback-box');
        if (fbBox) fbBox.style.display = 'block';
      });
    });

    const submitBtn = csatDiv.querySelector('#arch-csat-submit-btn');
    if (submitBtn) {
      submitBtn.addEventListener('click', () => {
        if (submitBtn.disabled) return;
        submitBtn.disabled = true;
        const fbInput = csatDiv.querySelector('#arch-csat-input');
        const errBox = csatDiv.querySelector('#arch-csat-err');
        const fb = fbInput ? fbInput.value : '';
        if (errBox) errBox.style.display = 'none';

        fetch(`${apiUrl}/api/conversations/${conversationId}/csat`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ rating: selectedRating, feedback: fb })
        })
          .then(async r => {
            if (!r.ok) {
              const d = await r.json().catch(() => ({}));
              throw new Error(d.detail || 'Could not submit rating');
            }
            csatDiv.innerHTML = '<div style="color:#059669;font-size:12px;font-weight:700;">Thank you — feedback recorded!</div>';
          })
          .catch(err => {
            submitBtn.disabled = false;
            if (errBox) {
              errBox.style.display = 'block';
              errBox.textContent = err.message || 'Unable to submit rating. Please try again.';
            }
          });
      });
    }
  }

  function sendUserMessage(msgText) {
    const cleanText = String(msgText || '').trim();
    if (!cleanText || isSending) return;

    const activeSession = sessionToken;
    historyReqId += 1; // Invalidate any in-flight history poll
    isSending = true;
    const sendBtn = document.getElementById('arch-send-btn');
    if (sendBtn) sendBtn.disabled = true;

    appendMessage('customer', cleanText);
    showTypingIndicator();

    fetch(`${apiUrl}/api/chat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        conversation_id: conversationId,
        message: cleanText,
        customer_info: {
          channel: 'web_widget',
          userAgent: navigator.userAgent
        }
      })
    })
      .then(async r => {
        const data = await r.json().catch(() => ({}));
        if (!r.ok) {
          const msg = data.detail || `Request failed (HTTP ${r.status})`;
          throw new Error(msg);
        }
        return data;
      })
      .then(data => {
        if (activeSession !== sessionToken) return;
        hasServerConversation = true;
        hideTypingIndicator();
        appendMessage('ai_agent', data.reply || 'I received your message—how else can I help?', data.tool_called);
        renderedMessageCount += 2;

        if (data.tool_called && ['check_order_status', 'process_refund', 'lookup_domain_record', 'create_booking'].includes(data.tool_called.tool)) {
          if (csatTimer) clearTimeout(csatTimer);
          csatTimer = setTimeout(() => {
            csatTimer = null;
            if (activeSession === sessionToken) showCSATPrompt();
          }, 900);
        }
      })
      .catch(err => {
        if (activeSession !== sessionToken) return;
        hideTypingIndicator();
        const errMsg = err && err.message && !err.message.startsWith('Failed to fetch')
          ? err.message
          : 'We are having trouble connecting right now. Please check your connection and try again.';
        appendMessage('ai_agent', errMsg);
      })
      .finally(() => {
        if (activeSession === sessionToken) {
          isSending = false;
          if (sendBtn) sendBtn.disabled = false;
        }
      });
  }

  function loadConversationHistory(forceRender) {
    const reqId = ++historyReqId;
    const activeSession = sessionToken;

    fetch(`${apiUrl}/api/conversations/${conversationId}`)
      .then(r => {
        if (r.status === 404) {
          if (activeSession === sessionToken) hasServerConversation = false;
          return null;
        }
        if (!r.ok) return null;
        return r.json();
      })
      .then(data => {
        if (reqId !== historyReqId || activeSession !== sessionToken || isSending) return;
        if (!data || !Array.isArray(data.messages) || data.messages.length === 0) return;
        hasServerConversation = true;
        if (!forceRender && data.messages.length <= renderedMessageCount) return;

        const box = document.getElementById('arch-messages-box');
        if (!box) return;

        if (forceRender || renderedMessageCount === 0) {
          const csatCard = box.querySelector('.arch-csat-card');
          box.innerHTML = '';
          data.messages.forEach(m => {
            appendMessage(m.sender, m.content, m.tool_call, m.created_at, true);
          });
          if (csatCard) box.appendChild(csatCard);
          renderedMessageCount = data.messages.length;
        } else {
          const newMsgs = data.messages.slice(renderedMessageCount);
          newMsgs.forEach(m => {
            appendMessage(m.sender, m.content, m.tool_call, m.created_at, false);
          });
          renderedMessageCount = data.messages.length;
          if (!isOpen && newMsgs.length > 0) {
            updateUnreadBadge(unreadCount + newMsgs.length);
          }
        }
      })
      .catch(() => {});
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', renderWidget);
  } else {
    renderWidget();
  }
})();
