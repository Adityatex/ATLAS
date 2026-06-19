const { Client, LocalAuth, MessageMedia } = require('whatsapp-web.js');

// ── Patch: Prevent crash on execution context destruction / protocol errors during inject & initialize ──
const originalInject = Client.prototype.inject;
Client.prototype.inject = async function (...args) {
    try {
        const res = await originalInject.apply(this, args);
        // ── Race Condition Patch: If already synced, trigger onAppStateHasSyncedEvent immediately ──
        try {
            await this.pupPage.evaluate(() => {
                const socket = window.require('WAWebSocketModel')?.Socket;
                if (socket && socket.hasSynced) {
                    window.onAppStateHasSyncedEvent();
                }
            });
        } catch (_) {}
        return res;
    } catch (err) {
        const errMsg = err.message || String(err);
        console.warn(`[WA Bridge Patch] Suppressed error during inject: ${errMsg}`);
    }
};

const originalInitialize = Client.prototype.initialize;
Client.prototype.initialize = async function (...args) {
    try {
        return await originalInitialize.apply(this, args);
    } catch (err) {
        console.error(`[WA Bridge Patch] Suppressed error during initialize:`, err);
    }
};

// ── Patch: Prevent crash on EBUSY locked files when logging out on Windows ──
const originalLogout = LocalAuth.prototype.logout;
LocalAuth.prototype.logout = async function (...args) {
    try {
        return await originalLogout.apply(this, args);
    } catch (err) {
        const errMsg = err.message || String(err);
        console.warn(`[WA Bridge Patch] Suppressed error during logout: ${errMsg}`);
    }
};

const express = require('express');
const http = require('http');
const { WebSocketServer } = require('ws');
const qrcode = require('qrcode');
const fs = require('fs');
const path = require('path');


// ── Config ──
const PORT = process.env.WA_BRIDGE_PORT || 8080;
const INVISIBLE = process.env.WA_INVISIBLE !== 'false'; // default: start off-screen
const CHROME_PATH = process.env.CHROME_PATH || '';

// ── Client Setup ──
// headless: false so we can manage the window via Win32.
// When INVISIBLE is true, window starts off-screen at -3000,0.
// WM_CLOSE is intercepted in Python via window subclassing → hides instead of closes.
// ── Reset Chrome Crash Exit Status ──
function resetExitType() {
    try {
        const prefPath = path.join(__dirname, 'session_data', 'session', 'Default', 'Preferences');
        if (fs.existsSync(prefPath)) {
            const data = fs.readFileSync(prefPath, 'utf8');
            const prefs = JSON.parse(data);
            let modified = false;
            if (prefs.profile && prefs.profile.exit_type && prefs.profile.exit_type !== 'Normal') {
                console.log(`[WA Bridge] Resetting exit_type from "${prefs.profile.exit_type}" to "Normal" in Preferences`);
                prefs.profile.exit_type = 'Normal';
                modified = true;
            }
            if (prefs.profile && prefs.profile.exit_status && prefs.profile.exit_status !== 'Normal') {
                prefs.profile.exit_status = 'Normal';
                modified = true;
            }
            if (!prefs.session) {
                prefs.session = {};
            }
            if (prefs.session.restore_on_startup !== 4) {
                console.log(`[WA Bridge] Setting restore_on_startup to 4 (was ${prefs.session.restore_on_startup})`);
                prefs.session.restore_on_startup = 4;
                modified = true;
            }
            if (modified) {
                fs.writeFileSync(prefPath, JSON.stringify(prefs), 'utf8');
            }
        }
        
        const localStatePath = path.join(__dirname, 'session_data', 'session', 'Local State');
        if (fs.existsSync(localStatePath)) {
            const data = fs.readFileSync(localStatePath, 'utf8');
            const state = JSON.parse(data);
            let modified = false;
            if (state.user_experience_metrics && state.user_experience_metrics.stability) {
                if (state.user_experience_metrics.stability.exited_cleanly === false) {
                    console.log('[WA Bridge] Resetting exited_cleanly to true in Local State');
                    state.user_experience_metrics.stability.exited_cleanly = true;
                    modified = true;
                }
            }
            if (modified) {
                fs.writeFileSync(localStatePath, JSON.stringify(state), 'utf8');
            }
        }
    } catch (e) {
        console.warn('[WA Bridge] Failed to reset exit_type:', e.message);
    }
}
resetExitType();

const chromeArgs = [
    '--window-size=1280,800',
    INVISIBLE ? '--window-position=-3000,0' : '--window-position=0,0',
    '--disable-dev-shm-usage',
    '--no-sandbox',
    '--disable-session-crashed-bubble',
    '--hide-crash-restore-bubble',
    '--disable-infobars',
    '--disable-background-timer-throttling',
    '--disable-backgrounding-occluded-windows',
    '--disable-renderer-backgrounding',
    '--disable-features=CalculateOcclusion',
];

const launchOptions = {
    headless: false,
    args: chromeArgs,
    defaultViewport: null,
};
if (CHROME_PATH) {
    launchOptions.executablePath = CHROME_PATH;
}

const client = new Client({
    authStrategy: new LocalAuth({ dataPath: './session_data' }),
    puppeteer: launchOptions,
});

// ── State & Broadcast ──
const bridgeStartTime = Math.floor(Date.now() / 1000);
let sessionState = 'INITIALIZING';
let lastQrDataUrl = null;
const wsClients = new Set();

function broadcast(data) {
    const payload = JSON.stringify(data);
    for (const ws of wsClients) {
        if (ws.readyState === 1) {
            try { ws.send(payload); } catch (_) {}
        }
    }
}

async function cleanUpTabs() {
    try {
        if (!client || !client.pupBrowser || !client.pupPage) return;
        const pages = await client.pupBrowser.pages();
        for (const page of pages) {
            if (page !== client.pupPage) {
                console.log('[WA Bridge] Closing extra browser tab');
                await page.close().catch(() => {});
            }
        }
    } catch (e) {
        console.warn('[WA Bridge] Tab cleanup error:', e.message);
    }
}

function serializeMsg(msg) {
    return {
        id: msg.id._serialized,
        body: msg.body,
        from: msg.from,
        to: msg.to,
        fromMe: msg.fromMe,
        timestamp: msg.timestamp,
        hasMedia: msg.hasMedia,
        type: msg.type,
        author: msg.author || null,
    };
}

// ── whatsapp-web.js Events ──

client.on('qr', async (qr) => {
    sessionState = 'QR_REQUIRED';
    try {
        lastQrDataUrl = await qrcode.toDataURL(qr);
    } catch (_) {
        lastQrDataUrl = `data:text/plain,${qr}`;
    }
    broadcast({ type: 'qr', data: lastQrDataUrl });
    await cleanUpTabs();
});

client.on('authenticated', async () => {
    sessionState = 'AUTHENTICATING';
    broadcast({ type: 'state', state: sessionState });
    await cleanUpTabs();
});

client.on('ready', async () => {
    sessionState = 'CONNECTED';
    lastQrDataUrl = null;
    broadcast({ type: 'state', state: sessionState });
    await cleanUpTabs();

    // Inject manual typing listener
    try {
        const isExposed = await client.pupPage.evaluate(() => typeof window.onUserTyping !== 'undefined');
        if (!isExposed) {
            await client.pupPage.exposeFunction('onUserTyping', () => {
                console.log('[WA Bridge] User started typing manually');
                broadcast({ type: 'user_typing', data: {} });
            });
        }

        await client.pupPage.evaluateOnNewDocument(() => {
            document.addEventListener('input', (e) => {
                const isComposition = e.target.closest('div[contenteditable="true"]');
                if (isComposition && !window.atlasIsTyping) {
                    window.onUserTyping();
                }
            });
        });

        await client.pupPage.evaluate(() => {
            document.addEventListener('input', (e) => {
                const isComposition = e.target.closest('div[contenteditable="true"]');
                if (isComposition && !window.atlasIsTyping) {
                    window.onUserTyping();
                }
            });
        });
    } catch (e) {
        console.warn('[WA Bridge] Failed to inject typing listener:', e.message);
    }
});

client.on('disconnected', (reason) => {
    sessionState = 'DISCONNECTED';
    broadcast({ type: 'state', state: sessionState, reason });
});

client.on('message_create', (msg) => {
    if (msg.timestamp < bridgeStartTime - 60) {
        return;
    }
    broadcast({ type: 'message_create', data: serializeMsg(msg) });
});

client.on('message', async (msg) => {
    if (msg.timestamp < bridgeStartTime - 60) {
        return;
    }
    if (!msg.fromMe) {
        let contactName = null;
        try {
            const contact = await msg.getContact();
            contactName = contact.name || contact.pushname || contact.shortName || contact.number;
        } catch (e) {
            console.warn('[WA Bridge] Could not fetch contact for message:', e.message);
        }
        
        const data = serializeMsg(msg);
        if (contactName) {
            data.contactName = contactName;
        }
        broadcast({ type: 'message_incoming', data });
    }
});

// ── Express REST API ──

const app = express();
app.use(express.json({ limit: '50mb' }));

// Status
app.get('/status', (_req, res) => {
    res.json({ state: sessionState, qr: lastQrDataUrl });
});

// Contacts (for resolver cache) with retry logic
app.get('/contacts', async (_req, res) => {
    if (sessionState !== 'CONNECTED') {
        return res.status(400).json({ error: 'WhatsApp client is not connected' });
    }
    
    let retries = 5;
    let lastError = null;
    while (retries > 0) {
        try {
            const contacts = await client.getContacts();
            const mapped = contacts.map((c) => ({
                id: c.id._serialized,
                name: c.name || c.pushname || c.shortName || c.formattedName || c.id.user,
                pushname: c.pushname,
                shortName: c.shortName,
                number: c.number || c.id.user,
                isGroup: c.isGroup,
                isUser: c.isUser,
            }));
            return res.json(mapped);
        } catch (e) {
            lastError = e;
            console.warn(`[WA Bridge] getContacts failed: ${e.message}. Retrying in 2s... (${retries} retries left)`);
            retries--;
            if (retries > 0) {
                await new Promise((resolve) => setTimeout(resolve, 2000));
            }
        }
    }
    res.status(500).json({ error: lastError ? lastError.message : 'Unknown error' });
});

// Send text (bypasses browser UI, uses protocol directly)
app.post('/send-text', async (req, res) => {
    try {
        const { chatId, text } = req.body;
        if (!chatId || !text) {
            return res.status(400).json({ error: 'chatId and text required' });
        }
        const msg = await client.sendMessage(chatId, text);
        res.json({ status: 'sent', messageId: msg.id._serialized });
    } catch (e) {
        res.status(500).json({ error: e.message });
    }
});

// Send media / voice note
app.post('/send-media', async (req, res) => {
    try {
        const { chatId, base64Data, mimetype, filename, caption, ptt } = req.body;
        if (!chatId || !base64Data || !mimetype) {
            return res.status(400).json({ error: 'chatId, base64Data, mimetype required' });
        }
        const media = new MessageMedia(mimetype, base64Data, filename);
        const opts = {};
        if (caption) opts.caption = caption;
        if (ptt) opts.sendAudioAsVoice = true;
        const msg = await client.sendMessage(chatId, media, opts);
        res.json({ status: 'sent', messageId: msg.id._serialized });
    } catch (e) {
        res.status(500).json({ error: e.message });
    }
});

// Debug: list all chats with unread count and archived status
app.get('/debug-chats', async (req, res) => {
    if (sessionState !== 'CONNECTED') {
        return res.status(400).json({ error: 'WhatsApp client is not connected' });
    }
    try {
        const chats = await client.getChats();
        const info = chats
            .filter(c => c.unreadCount > 0)
            .map(c => ({
                name: c.name || '(no name)',
                id: c.id._serialized,
                unreadCount: c.unreadCount,
                archived: c.archived,
                typeof_archived: typeof c.archived,
                isGroup: c.isGroup
            }))
            .sort((a, b) => b.unreadCount - a.unreadCount);
        res.json({ total: info.length, chats: info });
    } catch (e) {
        res.status(500).json({ error: e.message });
    }
});

// Debug: show message timestamps to verify 24h filter
app.get('/debug-timestamps', async (req, res) => {
    if (sessionState !== 'CONNECTED') {
        return res.status(400).json({ error: 'WhatsApp client is not connected' });
    }
    try {
        const chats = await client.getChats();
        const unreadChats = chats.filter(c => c.unreadCount > 0 && c.archived !== true);
        const cutoff = (Date.now() / 1000) - (24 * 3600);
        const cutoffDate = new Date(cutoff * 1000).toISOString();
        const now = new Date().toISOString();

        let results = [];
        for (const chat of unreadChats.slice(0, 3)) {  // first 3 chats for brevity
            try {
                const limit = Math.min(chat.unreadCount, 10);
                const msgs = await Promise.race([
                    chat.fetchMessages({ limit }),
                    new Promise((_, reject) => setTimeout(() => reject(new Error('Timeout')), 5000))
                ]);
                const chatMsgs = [];
                for (const msg of msgs) {
                    const ts = msg.timestamp;
                    const tsDate = new Date(ts * 1000).toISOString();
                    chatMsgs.push({
                        id: msg.id ? msg.id.id || msg.id : null,
                        timestamp: ts,
                        timestamp_iso: tsDate,
                        fromMe: msg.fromMe,
                        body: (msg.body || '').slice(0, 40),
                        within_24h: ts > cutoff,
                        passed_filter: !msg.fromMe && ts > cutoff,
                    });
                }
                results.push({
                    chat: chat.name || '(no name)',
                    unreadCount: chat.unreadCount,
                    messages: chatMsgs,
                });
            } catch (e) {
                results.push({ chat: chat.name || '(no name)', error: e.message });
            }
        }
        res.json({ cutoff_timestamp: cutoff, cutoff_iso: cutoffDate, now_iso: now, chats: results });
    } catch (e) {
        res.status(500).json({ error: e.message });
    }
});

// Get unread messages from the last 24 hours
app.get('/unread-messages', async (req, res) => {
    if (sessionState !== 'CONNECTED') {
        return res.status(400).json({ error: 'WhatsApp client is not connected' });
    }
    try {
        const chats = await client.getChats();
        const unreadChats = chats.filter(c => c.unreadCount > 0 && c.archived !== true);
        const cutoff = (Date.now() / 1000) - (24 * 3600);
        
        let allUnread = [];
        for (const chat of unreadChats) {
            // Cheap pre-filter: if the latest message in the chat is older than 24h,
            // all messages (including unread) are old — skip fetching entirely
            if (chat.timestamp && chat.timestamp < cutoff) {
                continue;
            }

            try {
                const limit = Math.min(chat.unreadCount, 50);
                
                const msgs = await Promise.race([
                    chat.fetchMessages({ limit }),
                    new Promise((_, reject) => setTimeout(() => reject(new Error('Timeout fetching messages')), 5000))
                ]);
                
                // For groups: use group name. For 1:1: use contact name (or number if unsaved).
                const chatContactName = chat.name || "Unknown";
                
                for (const msg of msgs) {
                    if (!msg.fromMe && msg.timestamp > cutoff) {
                        const data = serializeMsg(msg);
                        data.contactName = chatContactName;
                        data.isGroup = chat.isGroup || false;
                        allUnread.push(data);
                    }
                }
            } catch (e) {
                console.warn(`[WA Bridge] Failed to fetch messages for chat ${chat.id._serialized}: ${e.message}`);
            }
        }
        
        allUnread.sort((a, b) => a.timestamp - b.timestamp);
        res.json(allUnread);
    } catch (e) {
        console.error('[WA Bridge] get unread messages error:', e);
        res.status(500).json({ error: e.message });
    }
});

// ── Browser Control (Puppeteer Page) ──

// Navigate to a specific chat (uses instant in-page command, falls back to search, then deep link)
app.post('/browser/navigate', async (req, res) => {
    try {
        const { chatId, phone } = req.body;
        const targetId = chatId || (phone ? (phone.includes('@') ? phone : `${phone}@c.us`) : null);
        if (!targetId) return res.status(400).json({ error: 'chatId or phone required' });

        const cleanPhone = targetId.replace('@c.us', '').replace('@g.us', '').replace('@lid', '');

        // If the session is not connected, wait for it to connect (up to 15 seconds)
        if (sessionState !== 'CONNECTED') {
            console.log(`[WA Bridge] Session state is "${sessionState}". Waiting for CONNECTED...`);
            let waitTime = 15;
            while (sessionState !== 'CONNECTED' && waitTime > 0) {
                await new Promise(r => setTimeout(r, 1000));
                waitTime--;
            }
            if (sessionState !== 'CONNECTED') {
                return res.status(400).json({ error: 'WhatsApp is not connected yet. Please wait for initialization.' });
            }
            console.log('[WA Bridge] Session connected. Proceeding with navigation.');
        }

        // 1. Try opening via internal WhatsApp Web module WWebJS.getChat (instant, no page reload!)
        const internalOk = await client.pupPage.evaluate(async (id) => {
            try {
                if (window.WWebJS && typeof window.WWebJS.getChat === 'function') {
                    const chat = await window.WWebJS.getChat(id, { getAsModel: false });
                    if (chat) {
                        const WAWebCmd = window.require('WAWebCmd');
                        if (WAWebCmd && WAWebCmd.Cmd && typeof WAWebCmd.Cmd.openChatBottom === 'function') {
                            await WAWebCmd.Cmd.openChatBottom({ chat: chat });
                            return true;
                        }
                    }
                }
                return false;
            } catch (e) {
                console.error('[WA Bridge Page] Internal openChatBottom failed:', e.message);
                return false;
            }
        }, targetId);

        if (internalOk) {
            console.log(`[WA Bridge] Successfully navigated to ${targetId} using internal Cmd`);
            return res.json({ status: 'navigated', method: 'internalCmd', chatId: targetId });
        }

        console.log(`[WA Bridge] Internal navigate failed or unavailable. Falling back to search for ${cleanPhone}...`);

        // 2. Fallback to typing into the search box
        const searchOk = await client.pupPage.evaluate(async (searchQuery) => {
            const sleep = (ms) => new Promise(r => setTimeout(r, ms));
            try {
                // Selector matches role="textbox" or data-testid="chat-list-search", or falls back to first contenteditable div (which is the search input)
                const SEL_SEARCH = 'div[contenteditable="true"][role="textbox"], [data-testid="chat-list-search"], div[contenteditable="true"]';
                const SEL_CHAT_LIST = '[data-testid="chat-list"]';
                const SEL_CHAT_ITEM = '[data-testid="chat-list"] > div > div[role="button"], [data-testid="chat-list"] [role="button"]';

                const input = document.querySelector(SEL_SEARCH);
                if (!input) return false;

                input.focus();
                input.innerHTML = '';
                input.dispatchEvent(new Event('input', { bubbles: true }));
                await sleep(400);

                const textNode = document.createTextNode(searchQuery);
                input.appendChild(textNode);
                input.dispatchEvent(new Event('input', { bubbles: true }));
                await sleep(1500);

                const firstChat = document.querySelector(SEL_CHAT_ITEM);
                if (firstChat) { firstChat.click(); return true; }

                const chatList = document.querySelector(SEL_CHAT_LIST);
                if (chatList) {
                    const fallback = chatList.querySelector('[role="button"]');
                    if (fallback) { fallback.click(); return true; }
                }
                return false;
            } catch (_) {
                return false;
            }
        }, cleanPhone);

        if (searchOk) {
            return res.json({ status: 'navigated', method: 'search', chatId: targetId });
        }

        // 3. Ultimate Fallback: deep link URL (reloads page, only works for c.us/phone numbers, not lid or g.us)
        if (targetId.endsWith('@lid') || targetId.endsWith('@g.us')) {
            return res.status(404).json({ error: `Could not find chat ${targetId} and deep links are unsupported for LID/Groups` });
        }

        console.log(`[WA Bridge] Search failed. Reloading page via send?phone for ${cleanPhone}...`);
        const url = `https://web.whatsapp.com/send?phone=${cleanPhone}&text&type=phone_number&app_absent=0`;
        await client.pupPage.goto(url, { waitUntil: 'networkidle0' });
        res.json({ status: 'navigated_fallback', url });
    } catch (e) {
        res.status(500).json({ error: e.message });
    }
});

// Type text into the composition box
app.post('/browser/type', async (req, res) => {
    try {
        const { text } = req.body;
        if (text === undefined) return res.status(400).json({ error: 'text required' });

        const page = client.pupPage;
        const sel = '#main footer div[contenteditable="true"], footer div[contenteditable="true"], [data-testid="conversation-text-input"]';
        
        const inputHandle = await page.$(sel);
        if (!inputHandle) {
            return res.json({ success: false, error: 'Composition box not found' });
        }

        await page.evaluate((el) => {
            if (typeof el.focus === 'function') {
                el.focus();
            }
        }, inputHandle);

        await page.evaluate(() => {
            window.atlasIsTyping = true;
        });

        try {
            await page.evaluate((el, msgText) => {
                el.innerHTML = '';
                el.dispatchEvent(new Event('input', { bubbles: true }));
                if (msgText) {
                    document.execCommand('insertText', false, msgText);
                }
            }, inputHandle, text);
        } finally {
            await page.evaluate(() => {
                window.atlasIsTyping = false;
            });
        }

        res.json({ success: true });
    } catch (e) {
        res.status(500).json({ error: e.message });
    }
});

// Press a key (Enter, Escape, etc.)
app.post('/browser/press-key', async (req, res) => {
    try {
        const { key } = req.body;
        if (!key) return res.status(400).json({ error: 'key required' });

        if (key === 'Enter') {
            const sel = '#main footer div[contenteditable="true"], footer div[contenteditable="true"], [data-testid="conversation-text-input"]';
            const inputHandle = await client.pupPage.$(sel);
            if (inputHandle) {
                await inputHandle.focus();
            }
        }

        await client.pupPage.keyboard.press(key);
        res.json({ status: 'pressed', key });
    } catch (e) {
        res.status(500).json({ error: e.message });
    }
});

// Read the currently active chat from the DOM
app.get('/browser/active-chat', async (_req, res) => {
    try {
        const result = await client.pupPage.evaluate(() => {
            const headerTitleEl = document.querySelector('header [data-testid="conversation-info-header"] span[dir="auto"], header [data-testid="conversation-group-info-header"] span[dir="auto"]');
            if (headerTitleEl) {
                const val = (headerTitleEl.getAttribute('title') || headerTitleEl.textContent || '').trim();
                if (val) return { type: 'name', value: val };
            }
            const match = window.location.search.match(/phone=(\d+)/);
            if (match) return { type: 'phone', value: match[1] };
            const activeList = document.querySelector('[data-testid="chat-list"] [aria-selected="true"] [title]');
            if (activeList) {
                const val = (activeList.getAttribute('title') || activeList.textContent || '').trim();
                if (val) return { type: 'name', value: val };
            }
            return { type: 'none' };
        });
        res.json(result);
    } catch (e) {
        res.status(500).json({ error: e.message });
    }
});

// Check if composition box is non-empty
app.get('/browser/active-chat-has-text', async (_req, res) => {
    try {
        const result = await client.pupPage.evaluate(() => {
            const sel = '#main footer div[contenteditable="true"], footer div[contenteditable="true"], [data-testid="conversation-text-input"]';
            const input = document.querySelector(sel);
            return input ? input.textContent.trim().length > 0 : false;
        });
        res.json({ hasText: result });
    } catch (e) {
        res.status(500).json({ error: e.message });
    }
});

// Bring the browser window to front
app.post('/browser/show', async (_req, res) => {
    try {
        await client.pupPage.bringToFront();
        res.json({ status: 'shown' });
    } catch (e) {
        res.status(500).json({ error: e.message });
    }
});

// Get browser pid
app.get('/browser/pid', (req, res) => {
    try {
        if (client.pupBrowser) {
            const proc = client.pupBrowser.process();
            if (proc) {
                return res.json({ pid: proc.pid });
            }
        }
        res.status(404).json({ error: 'Browser process not available' });
    } catch (e) {
        res.status(500).json({ error: e.message });
    }
});

// Shut down the bridge gracefully
app.post('/shutdown', async (_req, res) => {
    try {
        res.json({ status: 'shutting down' });
        await shutdown();
    } catch (e) {
        res.status(500).json({ error: e.message });
    }
});

// ── WebSocket Server ──

const server = http.createServer(app);
const wss = new WebSocketServer({ server });

wss.on('connection', (ws) => {
    wsClients.add(ws);
    ws.send(JSON.stringify({ type: 'state', state: sessionState, qr: lastQrDataUrl }));
    ws.on('close', () => wsClients.delete(ws));
});

// ── Start ──

client.initialize();

server.listen(PORT, () => {
    console.log(`[ATLAS WA Bridge] Running on port ${PORT}`);
});

// ── Graceful Shutdown ──
async function shutdown() {
    console.log('[ATLAS WA Bridge] Shutting down. Closing browser...');
    try {
        if (client) {
            await client.destroy();
        }
    } catch (e) {
        console.error('Error during shutdown:', e);
    }
    process.exit(0);
}

process.on('SIGINT', shutdown);
process.on('SIGTERM', shutdown);
