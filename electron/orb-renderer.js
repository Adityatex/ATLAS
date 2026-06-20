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

// Window Mouse Ignore Handler removed because dynamic window resizing makes it unnecessary and it breaks clickability on Windows.

let dragStart = null;
let winStart = null;
let dragMoved = false;

orbCore.addEventListener('pointerdown', (event) => {
  if (event.button !== 0) return; // Only left click for drag
  dragStart = { x: event.screenX, y: event.screenY };
  winStart = { x: window.screenX, y: window.screenY };
  dragMoved = false;
  orbCore.setPointerCapture(event.pointerId);
  event.preventDefault();
});

orbCore.addEventListener('pointermove', (event) => {
  if (!dragStart) return;
  
  const dx = event.screenX - dragStart.x;
  const dy = event.screenY - dragStart.y;
  
  if (Math.abs(dx) > 4 || Math.abs(dy) > 4) {
    dragMoved = true;
  }
  
  if (dragMoved) {
    const newX = winStart.x + dx;
    const newY = winStart.y + dy;
    if (window.atlasHud && window.atlasHud.moveOrb) {
      // Direct, unthrottled send for zero-latency tracking
      window.atlasHud.moveOrb(newX, newY);
    }
  }
});

orbCore.addEventListener('pointerup', (event) => {
  if (!dragStart) return;
  
  try {
    orbCore.releasePointerCapture(event.pointerId);
  } catch (e) {}
  
  dragStart = null;
  
  if (!dragMoved) {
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
    await window.atlasHud.resizeOrb(150, 150, 'bottom-right');
  }
}

function startNotifTimer(notif) {
  if (notif.timerId) return;
  notif.startedAt = Date.now();
  
  const fill = document.getElementById('progress-fill-' + notif.id);
  if (fill) {
    fill.style.transition = `width ${notif.timeLeft}ms linear`;
    // Force reflow
    void fill.offsetWidth;
    fill.style.width = '0%';
  }
  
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
  
  const fill = document.getElementById('progress-fill-' + notif.id);
  if (fill) {
    const computedWidth = window.getComputedStyle(fill).width;
    fill.style.transition = 'none';
    fill.style.width = computedWidth;
  }
}

// Notification Cards Handler
function renderNotifications() {
  notifStack.innerHTML = '';
  
  // Show up to 3 cards
  const visibleNotifs = state.notifications.slice(-3).reverse();
  
  visibleNotifs.forEach((notif) => {
    const card = document.createElement('div');
    card.className = 'notif-card interactive';
    
    let mediaIcon = 'message-square';
    let mediaLabel = '';
    if (notif.messageType === 'image') { mediaIcon = 'image'; mediaLabel = 'Image'; }
    else if (notif.messageType === 'voice') { mediaIcon = 'mic'; mediaLabel = 'Voice Note'; }
    else if (notif.messageType === 'file') { mediaIcon = 'paperclip'; mediaLabel = 'File'; }

    card.innerHTML = `
      <div class="card-glow"></div>
      <div class="notif-card-content">
        <div class="notif-top-row">
          <div class="notif-icon-box">
            <i data-lucide="${mediaIcon}"></i>
          </div>
          <span class="notif-sender">${notif.contactName || 'WhatsApp Message'}</span>
        </div>
        <div class="notif-divider"></div>
        <div class="notif-message-row">
          <span class="notif-preview">${notif.preview || (mediaLabel ? mediaLabel : 'New message')}</span>
          <span class="notif-time">Just now</span>
        </div>
      </div>
      <div class="notif-card-actions">
        <button class="notif-action-btn open-btn">OPEN</button>
        <button class="notif-action-btn reply-btn">REPLY</button>
        <button class="notif-action-btn dismiss-btn"><i data-lucide="x"></i></button>
      </div>
      <div class="notif-progress-bar">
        <div class="notif-progress-fill" id="progress-fill-${notif.id}" style="width: ${(notif.timeLeft / 15000) * 100}%;"></div>
      </div>
    `;
    
    // Wire actions
    card.querySelector('.open-btn').addEventListener('click', () => {
      if (window.atlasHud && window.atlasHud.openHud) window.atlasHud.openHud();
      dismissNotification(notif.id);
    });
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

// Tone cycling
const TONES = ['casual', 'formal', 'urgent'];
let currentToneIndex = 0;

// Reply Composer
function openComposer(contactName, chatId) {
  state.composerOpen = true;
  state.activeReplyChatId = chatId;
  state.activeReplyContactName = contactName;
  
  $('composer-title').textContent = `REPLY TO ${contactName.toUpperCase()}`;
  $('composer-textarea').value = '';
  $('composer-char-count').textContent = '0 chars';
  $('composer-char-count').style.color = 'var(--accent-cyan)';
  
  currentToneIndex = 0;
  $('composer-tone-indicator').textContent = TONES[currentToneIndex];
  
  $('composer-recording-ui').style.display = 'none';
  $('composer-voice-status').textContent = 'Voice: Ready';
  $('composer-attach-status').textContent = 'Attach: 0 files';
  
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
  const countEl = $('composer-char-count');
  countEl.textContent = `${len} chars`;
  if (len > 4096) {
    countEl.style.color = 'var(--danger-red)';
  } else if (len > 400) {
    countEl.style.color = '#ffaa00'; // Amber
  } else {
    countEl.style.color = 'var(--accent-cyan)';
  }
});

$('composer-tone-indicator')?.addEventListener('click', () => {
  currentToneIndex = (currentToneIndex + 1) % TONES.length;
  $('composer-tone-indicator').textContent = TONES[currentToneIndex];
});

let isRecording = false;
let recordingTimer = null;
let recordingTime = 0;

$('composer-voice-btn')?.addEventListener('click', () => {
  isRecording = !isRecording;
  if (isRecording) {
    $('composer-recording-ui').style.display = 'flex';
    $('composer-voice-btn').classList.add('recording-active');
    $('composer-voice-status').textContent = 'Voice: Recording...';
    $('composer-textarea').disabled = true;
    recordingTime = 0;
    $('recording-time').textContent = '0:00';
    recordingTimer = setInterval(() => {
      recordingTime++;
      const m = Math.floor(recordingTime / 60);
      const s = recordingTime % 60;
      $('recording-time').textContent = `${m}:${s.toString().padStart(2, '0')}`;
    }, 1000);
  } else {
    $('composer-recording-ui').style.display = 'none';
    $('composer-voice-btn').classList.remove('recording-active');
    $('composer-voice-status').textContent = `Voice: Attached (${Math.floor(recordingTime/60)}:${(recordingTime%60).toString().padStart(2, '0')})`;
    $('composer-textarea').disabled = false;
    clearInterval(recordingTimer);
  }
});

$('composer-send-btn').addEventListener('click', async () => {
  const text = $('composer-textarea').value.trim();
  if (!text && !recordingTime) return;
  
  const tone = TONES[currentToneIndex];
  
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
  const isWorking = nextState.status === 'working' || 
                    browser.status === 'executing' || 
                    (pending === true) || 
                    (typeof pending === 'string' && pending.length > 0) || 
                    (pending && typeof pending === 'object' && Object.keys(pending).length > 0);

  if (nextState.connection?.status === 'disconnected') {
    mode = 'error';
  } else if (mic.active || mic.hot_mic) {
    mode = 'listening';
  } else if (isWorking) {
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
  const outerGlow = document.querySelector('.orb-outer-glow');
  if (outerGlow) {
    if (mode === 'listening') {
      // If we have motion library loaded, we could use it here. For audio visualizers, raw CSS transforms are faster.
      outerGlow.style.transform = `scale(${1 + level / 100})`;
      outerGlow.style.opacity = '0.8';
      outerGlow.style.transition = 'transform 0.1s ease-out';
      // Add color change for listening mode
      outerGlow.style.background = 'radial-gradient(circle, rgba(0, 229, 255, 0.4) 0%, rgba(0, 229, 255, 0) 70%)';
    } else {
      outerGlow.style.transform = '';
      outerGlow.style.opacity = '';
      outerGlow.style.transition = 'all 0.3s ease';
      outerGlow.style.background = ''; // Revert to stylesheet default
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
