const { app, BrowserWindow, ipcMain, globalShortcut, screen } = require('electron');
const path = require('path');
const http = require('node:http');

// Enable hot reloading for UI development — scoped to electron/ only
try {
  require('electron-reloader')(module, {
    watchRenderer: true,
    root: path.join(__dirname),          // watch only electron/
    ignore: [path.join(__dirname, '..')] // safety: never bubble up to project root
  });
} catch (_) {}

const BACKEND_HOST = process.env.ATLAS_HUD_HOST || '127.0.0.1';
const BACKEND_PORT = Number(process.env.ATLAS_HUD_PORT || 8765);
const BACKEND_BASE = `http://${BACKEND_HOST}:${BACKEND_PORT}`;

let mainWindow;
let orbWindow;
let pollTimer;
let lastConnected = false;
let clickThrough = false;

function requestJson(method, pathname, body) {
  const payload = body ? Buffer.from(JSON.stringify(body), 'utf8') : null;
  return new Promise((resolve, reject) => {
    const req = http.request(
      {
        host: BACKEND_HOST,
        port: BACKEND_PORT,
        path: pathname,
        method,
        headers: payload
          ? {
              'Content-Type': 'application/json',
              'Content-Length': payload.length,
            }
          : undefined,
      },
      (res) => {
        const chunks = [];
        res.on('data', (chunk) => chunks.push(chunk));
        res.on('end', () => {
          const text = Buffer.concat(chunks).toString('utf8');
          if (res.statusCode && res.statusCode >= 400) {
            reject(new Error(text || `HTTP ${res.statusCode}`));
            return;
          }
          try {
            resolve(text ? JSON.parse(text) : {});
          } catch (error) {
            reject(error);
          }
        });
      },
    );

    req.on('error', reject);
    if (payload) {
      req.write(payload);
    }
    req.end();
  });
}

function defaultState(status = 'connecting') {
  return {
    connection: { status, transport: 'http', port: BACKEND_PORT },
    microphone: { active: false, level: 12, device: 'Waiting for backend' },
    camera: { label: 'Camera offline', status: 'standby', source: 'Phone / webcam bridge' },
    browser: { status: 'idle', target: 'No backend connection', result: `Connect to ${BACKEND_BASE} to stream live state.` },
    system: { cpu: 0, memory: 0, latency: 0, model: 'Backend offline' },
    conversation: [
      {
        role: 'system',
        title: 'HUD disconnected',
        text: `Waiting for the Python assistant on ${BACKEND_BASE}.`,
        time: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      },
    ],
    memoryNotes: ['Start the Python assistant to stream real state.'],
    resultCards: [],
    pendingAction: null,
    recentEvents: [],
  };
}

function sendState(state) {
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send('hud:state', state);
  }
  if (orbWindow && !orbWindow.isDestroyed()) {
    orbWindow.webContents.send('hud:state', state);
  }
}

async function syncState() {
  try {
    const state = await requestJson('GET', '/api/state');
    if (!lastConnected) {
      lastConnected = true;
    }
    sendState(state);
  } catch (error) {
    lastConnected = false;
    sendState(defaultState('disconnected'));
  }
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1920,
    height: 1080,
    minWidth: 1200,
    minHeight: 820,
    transparent: true,
    frame: false,
    alwaysOnTop: true,
    fullscreen: false,
    resizable: true,
    autoHideMenuBar: true,
    title: 'ATLAS HUD',
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      enableRemoteModule: false,
    },
  });

  mainWindow.removeMenu();
  mainWindow.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true });
  mainWindow.setAlwaysOnTop(true, 'screen-saver');
  mainWindow.loadFile(path.join(__dirname, 'index.html'));
  mainWindow.on('closed', () => {
    mainWindow = null;
    if (orbWindow && !orbWindow.isDestroyed()) {
      orbWindow.close();
    }
    app.quit();
  });
}

const fs = require('fs');

function getPositionPath() {
  return path.join(app.getPath('userData'), 'orb-position.json');
}

function loadOrbPosition() {
  try {
    const p = getPositionPath();
    if (fs.existsSync(p)) {
      return JSON.parse(fs.readFileSync(p, 'utf8'));
    }
  } catch (e) {
    // Ignore error
  }
  return null;
}

function saveOrbPosition(pos) {
  try {
    fs.writeFileSync(getPositionPath(), JSON.stringify(pos), 'utf8');
  } catch (e) {
    // Ignore error
  }
}

function createOrbWindow() {
  const pos = loadOrbPosition() || (() => {
    const primaryDisplay = screen.getPrimaryDisplay();
    const { width, height } = primaryDisplay.workArea;
    return { x: width - 150, y: height - 150 };
  })();

  orbWindow = new BrowserWindow({
    width: 120,
    height: 120,
    x: pos.x,
    y: pos.y,
    transparent: true,
    frame: false,
    alwaysOnTop: true,
    resizable: false,
    movable: true,
    skipTaskbar: true,
    title: 'ATLAS Orb',
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      enableRemoteModule: false,
    },
  });

  orbWindow.removeMenu();
  orbWindow.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true });
  orbWindow.setAlwaysOnTop(true, 'screen-saver');
  orbWindow.loadFile(path.join(__dirname, 'orb.html'));
  orbWindow.on('closed', () => {
    orbWindow = null;
  });

  orbWindow.on('moved', () => {
    if (!orbWindow || orbWindow.isDestroyed()) return;
    const [x, y] = orbWindow.getPosition();
    saveOrbPosition({ x, y });
  });
}

function moveToCursorDisplay() {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  const point = screen.getCursorScreenPoint();
  const display = screen.getDisplayNearestPoint(point);
  const { x, y, width, height } = display.bounds;
  mainWindow.setBounds({ x, y, width, height });
}

function summonHud() {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  moveToCursorDisplay();
  mainWindow.show();
  mainWindow.focus();
  mainWindow.setIgnoreMouseEvents(false);
  clickThrough = false;
  mainWindow.webContents.send('hud:summon');
}

app.whenReady().then(() => {
  ipcMain.handle('hud:summon', summonHud);

  ipcMain.handle('hud:submit-command', async (_event, command) => {
    if (!command || !command.trim()) {
      return defaultState();
    }

    try {
      return await requestJson('POST', '/api/command', { command });
    } catch (error) {
      return defaultState('disconnected');
    }
  });

  ipcMain.handle('hud:confirm-action', async () => {
    try {
      return await requestJson('POST', '/api/confirm', {});
    } catch (error) {
      return defaultState('disconnected');
    }
  });

  ipcMain.handle('hud:deny-action', async () => {
    try {
      return await requestJson('POST', '/api/deny', {});
    } catch (error) {
      return defaultState('disconnected');
    }
  });

  ipcMain.handle('hud:get-state', async () => {
    try {
      return await requestJson('GET', '/api/state');
    } catch (error) {
      return defaultState('disconnected');
    }
  });

  ipcMain.handle('hud:set-click-through', (_event, enabled) => {
    clickThrough = Boolean(enabled);
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.setIgnoreMouseEvents(clickThrough, { forward: true });
    }
    return { clickThrough };
  });

  ipcMain.handle('hud:set-mode', (_event, mode) => {
    if (mainWindow && !mainWindow.isDestroyed()) {
      if (mode === 'dormant') {
        mainWindow.blur();
        mainWindow.setIgnoreMouseEvents(true, { forward: true });
      } else {
        mainWindow.setIgnoreMouseEvents(clickThrough, { forward: true });
      }
    }
    return { mode };
  });

  ipcMain.handle('hud:minimize', () => {
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.minimize();
    }
  });

  ipcMain.handle('hud:control-spotify', async (_event, action) => {
    try {
      return await requestJson('POST', '/api/spotify/control', { action });
    } catch (error) {
      return { ok: false, error: error.message };
    }
  });

  ipcMain.handle('hud:update-email-session', async (_event, sessionData) => {
    try {
      return await requestJson('POST', '/api/email-session/update', sessionData);
    } catch (error) {
      return defaultState('disconnected');
    }
  });

  ipcMain.handle('hud:commit-email-action', async (_event, action, instruction) => {
    try {
      return await requestJson('POST', '/api/email-session/action', { action, instruction });
    } catch (error) {
      return defaultState('disconnected');
    }
  });

  let dragSaveTimeout = null;
  ipcMain.on('orb:move', (_event, x, y) => {
    if (orbWindow && !orbWindow.isDestroyed()) {
      orbWindow.setPosition(Math.round(x), Math.round(y));
      if (dragSaveTimeout) clearTimeout(dragSaveTimeout);
      dragSaveTimeout = setTimeout(() => {
        saveOrbPosition({ x: Math.round(x), y: Math.round(y) });
      }, 500);
    }
  });

  ipcMain.handle('orb:resize', (_event, width, height, anchor = 'bottom-right') => {
    if (!orbWindow || orbWindow.isDestroyed()) return;
    const [currentX, currentY] = orbWindow.getPosition();
    const [currentW, currentH] = orbWindow.getSize();
    
    let newX = currentX;
    let newY = currentY;
    
    if (anchor === 'bottom-right') {
      newX = currentX + currentW - width;
      newY = currentY + currentH - height;
    } else if (anchor === 'center') {
      newX = currentX + (currentW - width) / 2;
      newY = currentY + (currentH - height) / 2;
    }
    
    orbWindow.setBounds({
      x: Math.round(newX),
      y: Math.round(newY),
      width: Math.round(width),
      height: Math.round(height)
    });
    return { width, height };
  });

  ipcMain.handle('orb:set-ignore-mouse', (_event, ignore) => {
    if (orbWindow && !orbWindow.isDestroyed()) {
      orbWindow.setIgnoreMouseEvents(Boolean(ignore), { forward: true });
    }
    return { ignore };
  });

  ipcMain.handle('hud:whatsapp-reply', async (_event, { chatId, text, tone }) => {
    try {
      return await requestJson('POST', '/api/whatsapp/reply', { chatId, text, tone });
    } catch (error) {
      return defaultState('disconnected');
    }
  });

  createWindow();
  createOrbWindow();
  globalShortcut.register('Control+Shift+Space', summonHud);
  syncState();
  pollTimer = setInterval(syncState, 500);

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createWindow();
      createOrbWindow();
    }
  });
});

app.on('window-all-closed', () => {
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
  if (process.platform !== 'darwin') {
    app.quit();
  }
});

app.on('will-quit', () => {
  globalShortcut.unregisterAll();
});
