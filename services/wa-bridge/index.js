const { Client, LocalAuth, MessageMedia } = require('whatsapp-web.js');
const express = require('express');
const http = require('http');
const { WebSocketServer } = require('ws');
const qrcode = require('qrcode');

// ── Config ──
const PORT = process.env.WA_BRIDGE_PORT || 8080;

// ── Client Setup ──
// headless: false = shared visible browser so ATLAS and user see the same UI
const client = new Client({
    authStrategy: new LocalAuth({ dataPath: './session_data' }),
    puppeteer: {
        headless: false,
        args: [
            '--window-size=1280,800',
            '--window-position=0,0',
            '--disable-dev-shm-usage',
            '--no-sandbox',
        ],
        defaultViewport: null,
    },
});

// ── State & Broadcast ──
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
});

client.on('authenticated', () => {
    sessionState = 'AUTHENTICATING';
    broadcast({ type: 'state', state: sessionState });
});

client.on('ready', () => {
    sessionState = 'CONNECTED';
    lastQrDataUrl = null;
    broadcast({ type: 'state', state: sessionState });
});

client.on('disconnected', (reason) => {
    sessionState = 'DISCONNECTED';
    broadcast({ type: 'state', state: sessionState, reason });
});

client.on('message_create', (msg) => {
    broadcast({ type: 'message_create', data: serializeMsg(msg) });
});

client.on('message', async (msg) => {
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

// Navigate to a specific chat via deep link
app.post('/browser/navigate', async (req, res) => {
    try {
        const { phone } = req.body;
        if (!phone) return res.status(400).json({ error: 'phone required' });
        const url = `https://web.whatsapp.com/send?phone=${phone}&text&type=phone_number&app_absent=0`;
        await client.pupPage.goto(url, { waitUntil: 'networkidle0' });
        res.json({ status: 'navigated', url });
    } catch (e) {
        res.status(500).json({ error: e.message });
    }
});

// Type text into the composition box
app.post('/browser/type', async (req, res) => {
    try {
        const { text } = req.body;
        if (!text) return res.status(400).json({ error: 'text required' });
        const result = await client.pupPage.evaluate((msgText) => {
            const sel = 'div[contenteditable="true"][data-tab="1"], div[contenteditable="true"][data-tab="0"], div[contenteditable="true"]';
            const input = document.querySelector(sel);
            if (!input) return { success: false, error: 'Composition box not found' };
            input.innerHTML = '';
            const textNode = document.createTextNode(msgText);
            input.appendChild(textNode);
            input.dispatchEvent(new Event('input', { bubbles: true }));
            input.dispatchEvent(new Event('change', { bubbles: true }));
            return { success: true };
        }, text);
        res.json(result);
    } catch (e) {
        res.status(500).json({ error: e.message });
    }
});

// Press a key (Enter, Escape, etc.)
app.post('/browser/press-key', async (req, res) => {
    try {
        const { key } = req.body;
        if (!key) return res.status(400).json({ error: 'key required' });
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
            const privateHeader = document.querySelector('header [data-testid="conversation-info-header"] [title]');
            if (privateHeader) return { type: 'name', value: privateHeader.getAttribute('title') || privateHeader.textContent };
            const groupHeader = document.querySelector('header [data-testid="conversation-group-info-header"] [title]');
            if (groupHeader) return { type: 'name', value: groupHeader.getAttribute('title') || groupHeader.textContent };
            const match = window.location.search.match(/phone=(\d+)/);
            if (match) return { type: 'phone', value: match[1] };
            const activeList = document.querySelector('[data-testid="chat-list"] [aria-selected="true"] [title]');
            if (activeList) return { type: 'name', value: activeList.getAttribute('title') || activeList.textContent };
            return { type: 'none' };
        });
        res.json(result);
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
