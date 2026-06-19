// State management for ATLAS Orb
const state = {
  mode: 'idle', // idle, listening, working, notifying, error
  unreadCount: 0,
  isDragging: false,
  dragStart: { x: 0, y: 0 },
  winStart: { x: 0, y: 0 },
  dragMoved: false,
  menuOpen: false,
  composerOpen: false,
  activeReplyChatId: null,
  activeReplyContactName: '',
  notifications: []
};

// Select DOM elements
const $ = (id) => document.getElementById(id);
const orbCore = $('orb-core-container');
const orbBadge = $('orb-badge');
const radialMenu = $('radial-menu');
const replyComposer = $('reply-composer');
const notifStack = $('notification-stack');

// Initialize Lucide icons
function refreshIcons() {
  if (window.lucide) {
    window.lucide.createIcons();
  }
}

// Window Mouse Ignore Handler for Click-through
window.addEventListener('mousemove', (event) => {
  const isOverInteractive = event.target.closest('.interactive');
  if (window.atlasHud && window.atlasHud.setOrbIgnoreMouse) {
    window.atlasHud.setOrbIgnoreMouse(!isOverInteractive);
  }
});

// Dragging Logic
orbCore.addEventListener('mousedown', (event) => {
  if (event.button !== 0) return; // Only left click for drag
  state.isDragging = true;
  state.dragMoved = false;
  state.dragStart = { x: event.screenX, y: event.screenY };
  state.winStart = { x: window.screenX, y: window.screenY };
  event.preventDefault();
});

window.addEventListener('mousemove', (event) => {
  if (!state.isDragging) return;
  const dx = event.screenX - state.dragStart.x;
  const dy = event.screenY - state.dragStart.y;
  
  if (Math.abs(dx) > 4 || Math.abs(dy) > 4) {
    state.dragMoved = true;
  }
  
  if (state.dragMoved) {
    const newX = state.winStart.x + dx;
    const newY = state.winStart.y + dy;
    if (window.atlasHud && window.atlasHud.moveOrb) {
      window.atlasHud.moveOrb(newX, newY);
    }
  }
});

window.addEventListener('mouseup', () => {
  if (!state.isDragging) return;
  state.isDragging = false;
  
  if (!state.dragMoved) {
    // It's a click!
    handleOrbClick();
  }
});

// Right click for Radial Menu
orbCore.addEventListener('contextmenu', (event) => {
  event.preventDefault();
  toggleRadialMenu();
});

// Handle Orb click: Summon HUD
function handleOrbClick() {
  if (state.menuOpen) {
    closeRadialMenu();
    return;
  }
  if (window.atlasHud && window.atlasHud.openHud) {
    window.atlasHud.openHud();
  }
}

// Radial Actions Menu
const radialActions = [
  { icon: 'message-square', name: 'WhatsApp', action: 'whatsapp' },
  { icon: 'globe', name: 'Browser', action: 'browser' },
  { icon: 'check-square', name: 'Tasks', action: 'tasks' },
  { icon: 'database', name: 'Memory', action: 'memory' },
  { icon: 'camera', name: 'Vision', action: 'vision' },
  { icon: 'settings', name: 'Settings', action: 'settings' },
  { icon: 'layout', name: 'Open HUD', action: 'hud' }
];

function toggleRadialMenu() {
  if (state.menuOpen) {
    closeRadialMenu();
  } else {
    openRadialMenu();
  }
}

async function openRadialMenu() {
  state.menuOpen = true;
  radialMenu.style.display = 'block';
  
  // Resize Orb window to 300x300 centered on Orb
  if (window.atlasHud && window.atlasHud.resizeOrb) {
    await window.atlasHud.resizeOrb(320, 320, 'bottom-right');
  }
  
  // Inject buttons in top-left arc
  const r = 110; // Radius in pixels
  const N = radialActions.length;
  radialMenu.innerHTML = '<div class="radial-center-anchor"></div>';
  
  radialActions.forEach((item, i) => {
    // alpha from 0 (up) to 90deg (left)
    const alpha = (i / (N - 1)) * (Math.PI / 2);
    const right = 60 + r * Math.sin(alpha);
    const bottom = 60 + r * Math.cos(alpha);
    
    const btn = document.createElement('button');
    btn.className = 'radial-btn interactive';
    btn.style.right = `${right}px`;
    btn.style.bottom = `${bottom}px`;
    btn.title = item.name;
    btn.innerHTML = `<i data-lucide="${item.icon}"></i><span class="radial-tooltip">${item.name}</span>`;
    
    btn.addEventListener('click', () => {
      handleRadialAction(item.action);
      closeRadialMenu();
    });
    
    radialMenu.appendChild(btn);
  });
  
  refreshIcons();
}

async function closeRadialMenu() {
  state.menuOpen = false;
  radialMenu.style.display = 'none';
  radialMenu.innerHTML = '';
  
  // Restore normal size
  await updateWindowSize();
}

function handleRadialAction(action) {
  if (action === 'hud') {
    if (window.atlasHud && window.atlasHud.openHud) window.atlasHud.openHud();
  } else {
    // Send command to backend
    if (window.atlasHud && window.atlasHud.submitCommand) {
      if (action === 'whatsapp') window.atlasHud.submitCommand('check whatsapp');
      else if (action === 'browser') window.atlasHud.submitCommand('open browser');
      else if (action === 'tasks') window.atlasHud.submitCommand('show tasks');
      else if (action === 'memory') window.atlasHud.submitCommand('view memory');
      else if (action === 'vision') window.atlasHud.submitCommand('run vision task');
      else if (action === 'settings') window.atlasHud.submitCommand('open settings');
    }
  }
}

// Window Resizing State Machine
async function updateWindowSize() {
  if (!window.atlasHud || !window.atlasHud.resizeOrb) return;
  
  if (state.composerOpen) {
    await window.atlasHud.resizeOrb(520, 420, 'bottom-right');
  } else if (state.notifications.length > 0) {
    await window.atlasHud.resizeOrb(420, 520, 'bottom-right');
  } else if (state.menuOpen) {
    // Kept at 320x320
  } else {
    await window.atlasHud.resizeOrb(120, 120, 'bottom-right');
  }
}

function startNotifTimer(notif) {
  if (notif.timerId) return;
  notif.startedAt = Date.now();
  notif.timerId = setTimeout(() => {
    dismissNotification(notif.id);
  }, notif.timeLeft);
}

function pauseNotifTimer(notif) {
  if (!notif.timerId) return;
  clearTimeout(notif.timerId);
  notif.timerId = null;
  notif.timeLeft -= (Date.now() - notif.startedAt);
  if (notif.timeLeft < 1000) notif.timeLeft = 1000;
}

// Notification Cards Handler
function renderNotifications() {
  notifStack.innerHTML = '';
  
  // Show up to 3 cards
  const visibleNotifs = state.notifications.slice(-3).reverse();
  
  visibleNotifs.forEach((notif) => {
    const card = document.createElement('div');
    card.className = 'notif-card interactive';
    
    let mediaGlyph = '';
    if (notif.messageType === 'image') mediaGlyph = '📎 Image';
    else if (notif.messageType === 'voice') mediaGlyph = '🎤 Voice Note';
    else if (notif.messageType === 'file') mediaGlyph = '📁 File';

    card.innerHTML = `
      <div class="card-glow"></div>
      <div class="notif-card-header">
        <span class="notif-sender">${notif.contactName || 'WhatsApp Message'}</span>
        <span class="notif-source">whatsapp</span>
      </div>
      <div class="notif-card-body">
        ${mediaGlyph ? `<span class="media-badge">${mediaGlyph}</span>` : ''}
        <p class="notif-preview">${notif.preview || ''}</p>
      </div>
      <div class="notif-card-actions">
        <button class="notif-action-btn reply-btn"><i data-lucide="message-square"></i> Reply</button>
        <button class="notif-action-btn dismiss-btn"><i data-lucide="x"></i> Dismiss</button>
      </div>
    `;
    
    // Wire actions
    card.querySelector('.reply-btn').addEventListener('click', () => {
      openComposer(notif.contactName, notif.id || notif.chat_id || notif.contactName);
    });
    
    card.querySelector('.dismiss-btn').addEventListener('click', () => {
      dismissNotification(notif.id);
    });

    card.addEventListener('mouseenter', () => {
      pauseNotifTimer(notif);
    });

    card.addEventListener('mouseleave', () => {
      startNotifTimer(notif);
    });
    
    notifStack.appendChild(card);
  });
  
  refreshIcons();
}

function dismissNotification(id) {
  const notif = state.notifications.find(n => n.id === id);
  if (notif && notif.timerId) {
    clearTimeout(notif.timerId);
  }
  state.notifications = state.notifications.filter(n => n.id !== id);
  renderNotifications();
  updateWindowSize();
}

// Reply Composer
function openComposer(contactName, chatId) {
  state.composerOpen = true;
  state.activeReplyChatId = chatId;
  state.activeReplyContactName = contactName;
  
  $('composer-title').innerHTML = `<i data-lucide="message-square"></i> Reply to ${contactName}`;
  $('composer-textarea').value = '';
  $('composer-char-count').textContent = '0 / 500';
  replyComposer.style.display = 'flex';
  
  updateWindowSize();
  $('composer-textarea').focus();
  refreshIcons();
}

function closeComposer() {
  state.composerOpen = false;
  state.activeReplyChatId = null;
  replyComposer.style.display = 'none';
  updateWindowSize();
}

$('composer-close-btn').addEventListener('click', closeComposer);

$('composer-textarea').addEventListener('input', (e) => {
  const len = e.target.value.length;
  $('composer-char-count').textContent = `${len} / 500`;
});

$('composer-send-btn').addEventListener('click', async () => {
  const text = $('composer-textarea').value.trim();
  if (!text) return;
  
  const tone = $('composer-tone').value;
  
  if (window.atlasHud && window.atlasHud.sendWhatsappReply) {
    const nextState = await window.atlasHud.sendWhatsappReply({
      chatId: state.activeReplyChatId,
      text: text,
      tone: tone
    });
    // Sync state
    updateState(nextState);
  }
  closeComposer();
});

// AI Rewrite
$('composer-rewrite-btn').addEventListener('click', async () => {
  const text = $('composer-textarea').value.trim();
  if (!text) return;
  const tone = $('composer-tone').value;
  
  // Submit command for rewrite
  if (window.atlasHud && window.atlasHud.submitCommand) {
    // Send standard command for AI rewrite
    await window.atlasHud.submitCommand(`rewrite this message as ${tone}: ${text}`);
    // State sync will update the emailSession/Composer draft if configured,
    // or we can hook replyDraftService.
  }
});

// Voice note triggers physical recorder
$('composer-voice-btn').addEventListener('click', async () => {
  if (window.atlasHud && window.atlasHud.submitCommand) {
    // Trigger existing AHK/Python PTT voice note recording
    await window.atlasHud.submitCommand("record voice note");
  }
});

// State synchronization mapping
function updateState(nextState) {
  if (!nextState) return;
  
  // Resolve Orb state
  const mic = nextState.microphone || {};
  const browser = nextState.browser || {};
  const pending = nextState.pendingAction;
  const wa = nextState.whatsapp || {};
  
  // Determine mode
  let mode = 'idle';
  if (nextState.connection?.status === 'disconnected') {
    mode = 'error';
  } else if (mic.active || mic.hot_mic) {
    mode = 'listening';
  } else if (browser.status === 'executing' || pending) {
    mode = 'working';
  } else if (wa.unread > 0) {
    mode = 'notifying';
  }
  
  state.mode = mode;
  state.unreadCount = wa.unread || 0;
  
  // Update UI Elements
  const container = $('orb-core-container');
  container.className = `interactive state-${mode}`;
  
  // Unread badge
  if (state.unreadCount > 0) {
    orbBadge.textContent = state.unreadCount;
    orbBadge.style.display = 'flex';
  } else {
    orbBadge.style.display = 'none';
  }
  
  // Microphone visualizer pulse scale
  const level = mic.level || 12;
  const pulseRing = document.querySelector('.orb-pulse-ring');
  if (pulseRing) {
    if (mode === 'listening') {
      pulseRing.style.transform = `scale(${1 + level / 120})`;
      pulseRing.style.opacity = '0.8';
    } else {
      pulseRing.style.transform = 'scale(1)';
      pulseRing.style.opacity = '0.2';
    }
  }

  // Handle incoming WhatsApp notification popups
  // Only pop up if show_notifications is true
  if (wa.show_notifications && wa.last_message && wa.last_contact) {
    const existing = state.notifications.find(n => n.preview === wa.last_message && n.contactName === wa.last_contact);
    if (!existing) {
      const newNotif = {
        id: Date.now().toString(),
        contactName: wa.last_contact,
        preview: wa.last_message,
        messageType: 'text', // Fallback text
        timestamp: Date.now(),
        timeLeft: 15000,
        timerId: null,
        startedAt: Date.now()
      };
      state.notifications.push(newNotif);
      renderNotifications();
      updateWindowSize();
      
      startNotifTimer(newNotif);
    }
  }
}

// Bind main window state callback
if (window.atlasHud && window.atlasHud.onState) {
  window.atlasHud.onState((nextState) => {
    updateState(nextState);
  });
}

// Initial size update
window.addEventListener('DOMContentLoaded', () => {
  updateWindowSize();
  refreshIcons();
});
