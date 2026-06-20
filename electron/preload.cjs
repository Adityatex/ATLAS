const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('atlasHud', {
  submitCommand: (command) => ipcRenderer.invoke('hud:submit-command', command),
  confirmAction: () => ipcRenderer.invoke('hud:confirm-action'),
  denyAction: () => ipcRenderer.invoke('hud:deny-action'),
  getState: () => ipcRenderer.invoke('hud:get-state'),
  setClickThrough: (enabled) => ipcRenderer.invoke('hud:set-click-through', Boolean(enabled)),
  setHudMode: (mode) => ipcRenderer.invoke('hud:set-mode', mode),
  minimize: () => ipcRenderer.invoke('hud:minimize'),
  controlSpotify: (action) => ipcRenderer.invoke('hud:control-spotify', action),
  updateEmailSession: (sessionData) => ipcRenderer.invoke('hud:update-email-session', sessionData),
  commitEmailAction: (action, instruction) => ipcRenderer.invoke('hud:commit-email-action', action, instruction),
  onState: (callback) => {
    const listener = (_event, state) => callback(state);
    ipcRenderer.on('hud:state', listener);
    return () => ipcRenderer.removeListener('hud:state', listener);
  },
  onSummon: (callback) => {
    const listener = () => callback();
    ipcRenderer.on('hud:summon', listener);
    return () => ipcRenderer.removeListener('hud:summon', listener);
  },
  // Orb specific IPC
  startOrbDrag: () => ipcRenderer.send('orb:start-drag'),
  moveOrb: (x, y) => ipcRenderer.send('orb:move', x, y),
  resizeOrb: (w, h, anchor) => ipcRenderer.invoke('orb:resize', w, h, anchor),
  setOrbIgnoreMouse: (ignore) => ipcRenderer.invoke('orb:set-ignore-mouse', ignore),
  openHud: () => ipcRenderer.invoke('hud:summon'),
  sendWhatsappReply: (chatId, text, tone) => ipcRenderer.invoke('hud:whatsapp-reply', chatId, text, tone)
});

