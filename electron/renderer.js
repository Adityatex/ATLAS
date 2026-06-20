const ui = {
  latest: null,
  mode: 'home',
  dormant: false,
  clickThrough: false,
  voicePhase: 0,
  notifications: [],
  panelCollapsed: false,
};

function $(id) {
  return document.getElementById(id);
}

function clamp(value, min = 0, max = 100) {
  return Math.max(min, Math.min(max, Number(value) || 0));
}

function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function setText(id, value) {
  const element = $(id);
  if (element) {
    element.textContent = value;
  }
}

function formatClock() {
  const now = new Date();
  
  // Update Time
  const timeStr = now.toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' }).toUpperCase();
  setText('current-time', timeStr);
  
  // Update Date
  const dateOptions = { month: 'short', day: '2-digit', year: 'numeric' };
  const dateStr = now.toLocaleDateString('en-US', dateOptions).toUpperCase();
  setText('current-date', dateStr);
  
  // Update Day
  const dayOptions = { weekday: 'long' };
  const dayStr = now.toLocaleDateString('en-US', dayOptions).toUpperCase();
  setText('day-display', dayStr);
}

function setMode(mode) {
  ui.mode = mode;
  // Navigation active state
  document.querySelectorAll('.nav-item').forEach((item) => {
    item.classList.toggle('active', item.dataset.modeButton === mode);
  });
  // Toggle workspace views
  document.querySelectorAll('.workspace-view').forEach((view) => {
    view.classList.toggle('active', view.id === `view-${mode}`);
  });
}

async function setDormant(dormant) {
  ui.dormant = dormant;
  const app = $('app');
  if (app) {
    app.classList.toggle('is-dormant', dormant);
  }
  if (window.atlasHud?.setHudMode) {
    await window.atlasHud.setHudMode(dormant ? 'dormant' : 'active');
  }
}

async function setClickThrough(enabled) {
  ui.clickThrough = enabled;
  if (window.atlasHud?.setClickThrough) {
    await window.atlasHud.setClickThrough(enabled);
  }
}

function updatePill(id, text, state) {
  const pill = $(id);
  if (!pill) return;
  pill.classList.toggle('ok', state === 'ok');
  pill.classList.toggle('alert', state === 'alert');
  pill.title = text;
}

function updateGauge(id, value) {
  const element = $(id);
  if (!element) return;
  
  const val = Math.round(clamp(value));
  element.style.setProperty('--value', String(val));
  
  const circle = element.querySelector('.val');
  if (circle) {
      // 283 is approx circumference for r=45
      const offset = 283 - (283 * val) / 100;
      circle.style.strokeDashoffset = offset;
  }
  
  const text = element.querySelector('.percent');
  if (text) text.textContent = `${val}%`;
}

function updateTaskRing(value) {
    const element = $('task-progress');
    if (!element) return;
    
    const val = Math.round(clamp(value));
    element.style.setProperty('--value', String(val));
    
    const circle = element.querySelector('.val');
    if (circle) {
        // 251 is approx circumference for r=40
        const offset = 251 - (251 * val) / 100;
        circle.style.strokeDashoffset = offset;
    }
    
    const text = $('task-percent');
    if (text) text.textContent = `${val}%`;
}

function renderConnection(nextState) {
  const connection = nextState.connection || {};
  const connected = connection.status === 'connected';
  setText('connection-label', connected ? 'HOW CAN I HELP YOU TODAY?' : 'WAITING FOR PYTHON BACKEND');
  setText('reactor-status', connected ? 'ONLINE' : 'OFFLINE');
  updatePill('model-pill', nextState.system?.model || 'LLM LOCAL', connected ? 'ok' : 'alert');
}

function renderTopStatus(nextState) {
  const mic = nextState.microphone || {};
  const vision = nextState.vision || nextState.camera || {};

  const isHotMic = mic.hot_mic;
  updatePill('mic-pill', isHotMic ? 'HOT MIC' : mic.active ? 'MIC ON' : 'MIC OFF', isHotMic ? 'alert' : mic.active ? 'ok' : '');

  const micIcon = $('mic-pill')?.querySelector('i');
  if (micIcon) {
    micIcon.setAttribute('data-lucide', isHotMic ? 'radio' : 'mic');
  }

  updatePill(
    'vision-pill',
    vision.status && vision.status !== 'standby' ? 'VISION ON' : 'VISION OFF',
    vision.status && vision.status !== 'standby' ? 'ok' : '',
  );

  const wave = $('top-wave');
  if (wave) {
    wave.classList.toggle('hot-mic-pulse', isHotMic);
    wave.style.opacity = mic.active ? '1' : '0.35';
    const level = clamp(mic.level || 8);
    wave.querySelectorAll('.v-bar').forEach((bar, i) => {
        const h = 5 + (level / 100) * 35 * (0.5 + Math.random() * 0.5);
        bar.style.height = `${h}px`;
    });
  }
}

function renderSystem(nextState) {
  const system = nextState.system || {};
  updateGauge('cpu-mini', system.cpu ?? 0);
  updateGauge('ram-mini', system.memory ?? 0);
  updateGauge('gpu-mini', system.gpu ?? 0);
  updateGauge('disk-mini', system.disk ?? 18);
}

function renderMemory(nextState) {
  const notes = nextState.memory_items || nextState.memoryNotes || [];
  const container = $('memory-list');
  if (!container) return;

  const normalized = notes.slice(0, 3).map((item) => {
    if (typeof item === 'string') {
      return { text: item, time: 'RECENT' };
    }
    return { text: item.text || item.title || 'Memory item', time: (item.time || 'RECENT').toUpperCase() };
  });

  container.innerHTML = (normalized.length ? normalized : [{ text: 'Memory core awaiting context.', time: 'STANDBY' }])
    .map((item) => `
      <div class="memory-item">
        <span class="mem-icon">💠</span>
        <div class="mem-text">
            <p>${escapeHtml(item.text)}</p>
            <span class="mem-time">${escapeHtml(item.time)}</span>
        </div>
      </div>
    `)
    .join('');
}

function renderVision(nextState) {
  const vision = nextState.vision || {};
  const status = (vision.status || nextState.camera?.status || 'standby').toUpperCase();
  const frame = vision.frame;
  const summary = vision.summary || nextState.camera?.label || 'Waiting for Moondream analysis.';
  const feed = $('vision-feed');

  setText('mini-live', `● ${status}`);
  setText('vision-summary', summary);

  if (feed) {
    feed.style.backgroundImage = frame ? `url("${frame}")` : '';
    const message = $('feed-msg');
    if (message) message.style.display = frame ? 'none' : 'block';
  }
}

function renderTask(nextState) {
  const pending = nextState.pendingAction;
  const card = nextState.current_task || {};
  const browser = nextState.browser || {};
  const busy = browser.status === 'executing' || Boolean(pending);
  const progress = clamp(card.progress ?? (busy ? 62 : 0));

  setText('task-name', (pending?.title || card.name || (busy ? 'Executing task' : 'Idle')).toUpperCase());
  let subtext = pending?.preview || card.subtext || browser.result || 'No task executing.';
  if (browser.pip) {
    subtext += ' [PiP]';
  }
  setText('task-subtext', subtext);
  updateTaskRing(progress);

  const pipPill = $('pip-pill');
  if (pipPill) {
    pipPill.style.display = browser.pip ? '' : 'none';
    pipPill.classList.toggle('ok', browser.pip);
  }
}

function renderGreeting(nextState) {
  const name = nextState.system?.user_name || 'ADITYA';
  setText('greeting', `HELLO, ${name.toUpperCase()}`);
}

function formatDuration(ms) {
  if (!ms || isNaN(ms)) return '00:00';
  const totalSeconds = Math.floor(ms / 1000);
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${minutes.toString().padStart(2, '0')}:${seconds.toString().padStart(2, '0')}`;
}

function renderSpotify(nextState) {
  const spotify = nextState.spotify || {};
  const player = $('spotify-player');
  if (!player) return;

  // Update Metadata
  setText('spotify-track', spotify.track || 'NOT PLAYING');
  setText('spotify-artist', spotify.artist || 'Connect Spotify to begin.');
  
  const art = $('spotify-art');
  if (art && spotify.cover) {
    const coverUrl = spotify.cover.startsWith('http') ? spotify.cover : spotify.cover;
    if (art.style.backgroundImage !== `url("${coverUrl}")`) {
        art.style.backgroundImage = `url("${coverUrl}")`;
    }
  }

  // Update Progress
  const progress = spotify.progress_ms || 0;
  const duration = spotify.duration_ms || 1; // avoid div by zero
  const pct = clamp((progress / duration) * 100);
  
  const fill = $('spotify-seek-fill');
  if (fill) fill.style.width = `${pct}%`;
  
  setText('spotify-current-time', formatDuration(progress));
  setText('spotify-total-time', formatDuration(duration));

  // Update Toggle Icon
  const toggle = $('spotify-toggle');
  if (toggle) {
    const isPlaying = spotify.playing;
    const currentIcon = toggle.querySelector('i, svg');
    const targetIconName = isPlaying ? 'pause' : 'play';
    
    // Only update if the icon actually needs to change
    if (currentIcon && currentIcon.getAttribute('data-lucide') !== targetIconName) {
      toggle.innerHTML = `<i data-lucide="${targetIconName}"></i>`;
      lucide.createIcons();
    }
  }
}

function renderPhone(nextState) {
  // Legacy — kept for backward compat, now a no-op.
  // Phone info migrated to renderWhatsApp.
}

function renderWhatsApp(nextState) {
  const wa = nextState.whatsapp || {};
  const dot = $('wa-status-dot');
  if (dot) {
    const status = wa.status || 'disconnected';
    const isConnected = status === 'connected';
    const isQR = status === 'qr';
    dot.className = `live-tag ${isConnected ? 'linked' : ''}`;
    dot.textContent = isConnected ? '● CONNECTED' : isQR ? '● SCAN QR' : '○ DISCONNECTED';
  }

  setText('wa-active-chat', wa.active_chat || '—');
  setText('wa-unread', String(wa.unread ?? 0));
  setText('wa-last-contact', wa.last_contact || '');
  setText('wa-last-message', wa.last_message || 'No messages yet.');
}

function renderEmailSession(nextState) {
  const session = nextState.emailSession;
  const overlay = $('email-compose-overlay');
  if (!overlay) return;

  if (session) {
    overlay.style.display = 'flex';
    
    const emailTo = $('email-to');
    if (emailTo && document.activeElement !== emailTo) {
      emailTo.value = session.recipient || '';
    }
    const emailFrom = $('email-from');
    if (emailFrom && document.activeElement !== emailFrom) {
      emailFrom.value = session.sender || '';
    }
    
    const emailSubject = $('email-subject');
    if (emailSubject && document.activeElement !== emailSubject) {
      emailSubject.value = session.subject || '';
    }
    
    const emailBody = $('email-body');
    if (emailBody && document.activeElement !== emailBody) {
      emailBody.value = session.body || '';
    }
    
    if (emailTo) {
      const isInvalid = session.recipient && !session.recipient.includes('@');
      emailTo.classList.toggle('invalid-field', isInvalid);
    }
  } else {
    overlay.style.display = 'none';
    const card = overlay.querySelector('.email-card');
    if (card) {
      card.classList.remove('unsaved-edits', 'sent-success');
    }
  }
}

function renderStatusChips(nextState) {
  const wa = nextState.whatsapp || {};
  const waChip = $('wa-status-chip');
  if (waChip) {
    const status = wa.status || 'disconnected';
    waChip.className = `status-chip ${status === 'connected' ? 'connected' : status === 'qr' ? 'qr_required' : 'disconnected'}`;
    const dot = waChip.querySelector('.chip-dot');
    if (dot) {
      dot.style.background = status === 'connected' ? 'var(--success-green)' : status === 'qr' ? '#ffaa00' : 'var(--danger-red)';
    }
  }

  const browser = nextState.browser || {};
  const browserChip = $('browser-status-chip');
  if (browserChip) {
    const bStatus = browser.status || 'disconnected';
    const isConn = nextState.connection?.status === 'connected';
    const finalStatus = isConn ? (bStatus === 'executing' ? 'initializing' : 'connected') : 'disconnected';
    browserChip.className = `status-chip ${finalStatus}`;
  }
}

function renderLargeVision(nextState) {
  const vision = nextState.vision || {};
  const largeFeed = $('vision-large-feed');
  const largeMsg = $('vision-large-msg');
  if (largeFeed) {
    const frame = vision.frame;
    largeFeed.style.backgroundImage = frame ? `url("${frame}")` : '';
    if (largeMsg) largeMsg.style.display = frame ? 'none' : 'block';
    setText('vision-large-summary', vision.summary || 'Awaiting visual capture.');
  }
}

function renderAgentWorkspace(nextState) {
  const browser = nextState.browser || {};
  setText('agent-status-text', browser.status || 'idle');
  setText('agent-target-text', browser.target || 'No active target');
  setText('agent-result-text', browser.result || 'No recent actions');
}

function renderTasksWorkspace(nextState) {
  const pending = nextState.pendingAction;
  const card = nextState.current_task || {};
  setText('tasks-title', pending?.title || card.name || 'Idle');
  setText('tasks-subtext', pending?.preview || card.subtext || 'No tasks active.');
  
  const tasksPercent = $('tasks-percent-large');
  if (tasksPercent) {
    const progress = clamp(card.progress ?? (pending ? 62 : 0));
    tasksPercent.textContent = `${progress}%`;
  }
}

function renderSystemWorkspace(nextState) {
  const recentEvents = nextState.recentEvents || [];
  const eventsLog = $('system-events-log');
  if (eventsLog) {
    eventsLog.innerHTML = recentEvents.map(ev => `
      <div class="log-item">
        <span class="time">[${ev.time || '00:00'}]</span>
        <span class="text">${escapeHtml(ev.description || ev.type)}</span>
      </div>
    `).join('') || '<div style="opacity:0.5; padding:10px;">No recent events.</div>';
  }
  
  const memoryNotes = nextState.memoryNotes || nextState.memory_items || [];
  const memoryLog = $('system-memory-log');
  if (memoryLog) {
    memoryLog.innerHTML = memoryNotes.map((note, idx) => `
      <div class="log-item">
        <span class="time">[NOTE #${idx+1}]</span>
        <span class="text">${escapeHtml(typeof note === 'string' ? note : (note.text || note.title))}</span>
      </div>
    `).join('') || '<div style="opacity:0.5; padding:10px;">Memory is empty.</div>';
  }
}

function renderConfigWorkspace(nextState) {
  setText('current-persona-val', nextState.persona || 'Butler');
}

function renderBottomStrip(nextState) {
  const sys = nextState.system || {};
  const mic = nextState.microphone || {};
  setText('strip-cpu', `CPU ${Math.round(sys.cpu || 0)}%`);
  setText('strip-ram', `RAM ${Math.round(sys.memory || 0)}%`);
  setText('strip-voice-status', mic.active ? 'Recording / Listening' : 'Armed');
  setText('strip-sync-port', `PORT ${sys.port || 8765}`);
}

function timeAgo(ms) {
  const seconds = Math.floor((Date.now() - ms) / 1000);
  if (seconds < 60) return `${seconds}s ago`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  return `Yesterday`;
}

function renderMainNotifications(nextState) {
  const wa = nextState.whatsapp || {};
  if (wa.show_notifications && wa.last_message && wa.last_contact) {
    const existing = ui.notifications.find(n => n.preview === wa.last_message && n.contactName === wa.last_contact);
    if (!existing) {
      ui.notifications.push({
        id: Date.now().toString(),
        contactName: wa.last_contact,
        preview: wa.last_message,
        timestamp: Date.now(),
        read: false
      });
    }
  }

  const list = $('main-notif-list');
  if (!list) return;

  if (ui.notifications.length === 0) {
    list.innerHTML = `<div style="font-size: 11px; opacity: 0.5; padding: 10px;">No notifications.</div>`;
    const countEl = $('main-notif-unread-count');
    if (countEl) countEl.textContent = '0 unread';
    return;
  }

  const unreadCount = ui.notifications.filter(n => !n.read).length;
  const countEl = $('main-notif-unread-count');
  if (countEl) countEl.textContent = `${unreadCount} unread`;

  // Render recent first
  list.innerHTML = ui.notifications.slice().reverse().map(notif => `
    <div class="panel-notif-item ${notif.read ? 'read' : 'unread'}">
      <div class="panel-notif-top">
        <span class="panel-notif-contact">
          <span class="dot"></span> ${escapeHtml(notif.contactName.substring(0, 20))}${notif.contactName.length > 20 ? '…' : ''}
        </span>
        <span class="panel-notif-time">${timeAgo(notif.timestamp)}</span>
      </div>
      <div class="panel-notif-line"></div>
      <div class="panel-notif-preview">${escapeHtml(notif.preview)}</div>
      ${!notif.read ? `
      <div class="panel-notif-actions">
        <button class="pn-btn" onclick="openReply('${escapeHtml(notif.contactName)}')">[Reply]</button>
        <button class="pn-btn" onclick="dismissMainNotif('${notif.id}')">[Dismiss]</button>
      </div>` : `<div class="panel-notif-actions"><span style="opacity:0.5; font-size:10px;">(dismissed)</span></div>`}
    </div>
  `).join('');
}

window.dismissMainNotif = (id) => {
  const notif = ui.notifications.find(n => n.id === id);
  if (notif) notif.read = true;
  renderMainNotifications(ui.latest || {});
};

window.openReply = (contact) => {
  if (window.atlasHud && window.atlasHud.submitCommand) {
    window.atlasHud.submitCommand(`reply to ${contact}`);
  }
};

function renderWhatsAppInbox(nextState) {
  const wa = nextState.whatsapp || {};
  const unreadList = $('wa-inbox-unread-list');
  if (!unreadList) return;

  if (wa.last_contact && wa.last_message) {
    unreadList.innerHTML = `
      <div class="wa-inbox-item" id="inbox-item-last">
        <span class="sender">${escapeHtml(wa.last_contact)}</span>
        <span class="preview">${escapeHtml(wa.last_message)}</span>
      </div>
    `;
    
    // Wire click selector
    $('inbox-item-last')?.addEventListener('click', () => {
      setText('inbox-active-contact', wa.last_contact);
      setText('inbox-active-chat-id', wa.active_chat || 'Active Chat');
      setText('inbox-last-message', wa.last_message);
    });
  } else {
    unreadList.innerHTML = `<div style="font-size: 11px; opacity: 0.5; padding: 10px;">No messages in history.</div>`;
  }
}

function renderState(nextState = {}) {
  ui.latest = nextState;
  renderConnection(nextState);
  renderTopStatus(nextState);
  renderSystem(nextState);
  renderMemory(nextState);
  renderVision(nextState);
  renderTask(nextState);
  renderGreeting(nextState);
  renderSpotify(nextState);
  renderPhone(nextState);
  renderWhatsApp(nextState);
  renderEmailSession(nextState);
  
  // Render new tab details
  renderStatusChips(nextState);
  renderLargeVision(nextState);
  renderAgentWorkspace(nextState);
  renderTasksWorkspace(nextState);
  renderSystemWorkspace(nextState);
  renderConfigWorkspace(nextState);
  renderBottomStrip(nextState);
  renderWhatsAppInbox(nextState);
  renderMainNotifications(nextState);
  
  formatClock();
}

async function submitCommand(commandText) {
  const input = $('chat-input');
  const command = commandText || input?.value || '';
  if (!command.trim()) return;

  if (input) input.value = '';
  const nextState = await window.atlasHud.submitCommand(command.trim());
  renderState(nextState);
}

async function hydrate() {
  try {
    renderState(await window.atlasHud.getState());
  } catch (error) {
    renderState({});
  }
}

function bindEvents() {
  document.querySelectorAll('[data-mode-button]').forEach((button) => {
    button.addEventListener('click', () => setMode(button.dataset.modeButton));
  });

  document.querySelectorAll('[data-command]').forEach((button) => {
    button.addEventListener('click', () => submitCommand(button.dataset.command));
  });

  $('send-button')?.addEventListener('click', () => submitCommand());
  $('chat-input')?.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') submitCommand();
  });

  $('minimize-tray')?.addEventListener('click', async () => {
    if (window.atlasHud?.minimize) await window.atlasHud.minimize();
  });

  $('minimize-button')?.addEventListener('click', async () => {
    if (window.atlasHud?.minimize) await window.atlasHud.minimize();
  });

  $('mic-toggle')?.addEventListener('click', () => {
    $('chat-input')?.focus();
  });

  // Spotify Controls
  $('spotify-prev')?.addEventListener('click', () => window.atlasHud?.controlSpotify('prev'));
  $('spotify-toggle')?.addEventListener('click', () => {
    const isPlaying = ui.latest?.spotify?.playing;
    window.atlasHud?.controlSpotify(isPlaying ? 'pause' : 'play');
  });
  $('spotify-next')?.addEventListener('click', () => window.atlasHud?.controlSpotify('next'));

  $('focus-toggle')?.addEventListener('click', () => {
    document.body.classList.toggle('focus-mode-active');
  });

  window.atlasHud?.onState((nextState) => {
    renderState(nextState);
  });

  window.atlasHud?.onSummon(async () => {
    await setDormant(false);
    $('chat-input')?.focus();
  });

  window.addEventListener('keydown', async (event) => {
    if (event.key === 'Escape') {
      if (window.atlasHud?.minimize) await window.atlasHud.minimize();
    }
  });

  // Email Composition Events
  const getEmailData = () => {
    return {
      recipient: $('email-to')?.value || '',
      sender: $('email-from')?.value || '',
      subject: $('email-subject')?.value || '',
      body: $('email-body')?.value || ''
    };
  };

  const handleEmailFieldUpdate = async () => {
    if (window.atlasHud?.updateEmailSession) {
      const card = $('email-compose-overlay')?.querySelector('.email-card');
      if (card) {
        card.classList.add('unsaved-edits');
      }
      const nextState = await window.atlasHud.updateEmailSession(getEmailData());
      renderState(nextState);
    }
  };

  ['email-to', 'email-subject', 'email-body'].forEach(id => {
    const el = $(id);
    if (el) {
      el.addEventListener('blur', handleEmailFieldUpdate);
      el.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && id !== 'email-body') {
          handleEmailFieldUpdate();
        }
      });
    }
  });

  $('email-send')?.addEventListener('click', async () => {
    const card = $('email-compose-overlay')?.querySelector('.email-card');
    if (card) {
      card.classList.remove('unsaved-edits');
      card.classList.add('sent-success');
    }
    setTimeout(async () => {
      if (window.atlasHud?.commitEmailAction) {
        const nextState = await window.atlasHud.commitEmailAction('send');
        renderState(nextState);
      }
    }, 800);
  });

  $('email-draft')?.addEventListener('click', async () => {
    if (window.atlasHud?.commitEmailAction) {
      const nextState = await window.atlasHud.commitEmailAction('draft');
      renderState(nextState);
    }
  });

  $('email-discard')?.addEventListener('click', async () => {
    if (window.atlasHud?.commitEmailAction) {
      const nextState = await window.atlasHud.commitEmailAction('discard');
      renderState(nextState);
    }
  });

  $('email-regenerate')?.addEventListener('click', async () => {
    const instruction = prompt("How would you like to modify the email? (e.g. make it shorter, make it formal, casual etc.)");
    if (instruction !== null && window.atlasHud?.commitEmailAction) {
      const nextState = await window.atlasHud.commitEmailAction('regenerate', instruction);
      renderState(nextState);
    }
  });

  $('email-append')?.addEventListener('click', async () => {
    if (window.atlasHud?.commitEmailAction) {
      const nextState = await window.atlasHud.commitEmailAction('append');
      renderState(nextState);
    }
  });

  // WhatsApp History Inbox Quick Reply Bindings
  $('wa-inbox-reply-send')?.addEventListener('click', async () => {
    const input = $('wa-inbox-reply-input');
    const text = input?.value.trim();
    if (!text) return;
    
    const contact = $('inbox-active-contact').textContent;
    if (contact && contact !== '—') {
      if (input) input.value = '';
      await submitCommand(`tell ${contact} saying ${text}`);
    }
  });

  $('wa-inbox-reply-input')?.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      $('wa-inbox-reply-send')?.click();
    }
  });

  $('notif-collapse-btn')?.addEventListener('click', (e) => {
    e.stopPropagation();
    ui.panelCollapsed = !ui.panelCollapsed;
    const body = $('notif-panel-body');
    const btn = $('notif-collapse-btn');
    if (body) {
      if (ui.panelCollapsed) {
        body.style.maxHeight = '0px';
        body.style.marginTop = '0px';
        body.style.paddingTop = '0px';
        body.style.borderTop = 'none';
        btn.textContent = '[+]';
      } else {
        body.style.maxHeight = '500px';
        body.style.marginTop = '';
        body.style.paddingTop = '';
        body.style.borderTop = '';
        btn.textContent = '[−]';
      }
    }
  });

  $('notif-panel-header')?.addEventListener('click', () => {
    $('notif-collapse-btn')?.click();
  });

  $('main-notif-mark-read')?.addEventListener('click', () => {
    ui.notifications.forEach(n => n.read = true);
    renderMainNotifications(ui.latest || {});
  });
}

window.addEventListener('DOMContentLoaded', async () => {
  bindEvents();
  lucide.createIcons();
  setMode('home');
  await hydrate();
  formatClock();
  setInterval(formatClock, 1000);
});
