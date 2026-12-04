/**
 * Ponte JARVIS <-> WhatsApp.
 *
 * Entra no WhatsApp como "dispositivo vinculado" (igual ao WhatsApp Web), então
 * funciona com o celular desligado ou longe, e sem WhatsApp aberto no PC.
 * Escuta SOMENTE em 127.0.0.1 e exige o token que o JARVIS gera a cada abertura.
 *
 * Variáveis de ambiente: WA_PORT, WA_TOKEN
 */
const fs = require('fs');
const path = require('path');
const http = require('http');
const pino = require('pino');
const QRCode = require('qrcode');
const baileys = require('@whiskeysockets/baileys');
const {
  makeWASocket, useMultiFileAuthState, DisconnectReason, fetchLatestBaileysVersion,
  downloadMediaMessage, normalizeMessageContent, getContentType, Browsers,
} = baileys;

const PORT = parseInt(process.env.WA_PORT || '0', 10);
const TOKEN = process.env.WA_TOKEN || '';
const DIR = __dirname;
const AUTH_DIR = path.join(DIR, 'auth');
const MEDIA_DIR = path.join(DIR, 'media');
const QR_PNG = path.join(DIR, 'qr.png');
const CONTACTS_FILE = path.join(DIR, 'contacts.json');
const BOOT = Date.now().toString(36);
const MAX_AUDIO_BYTES = 25 * 1024 * 1024;
const logger = pino({ level: 'silent' });

fs.mkdirSync(MEDIA_DIR, { recursive: true });

// ── Estado ───────────────────────────────────────────────────────────────────
let sock = null;
let state = 'starting';   // starting | qr | connecting | open | logged_out
let me = null;
let lastError = '';
let events = [];          // buffer circular de eventos para o Python
let nextId = 1;
const contacts = new Map(); // jid -> {jid, name, notify}
const lidToPn = new Map();  // lid -> jid de telefone
const groups = new Map();   // jid do grupo -> nome (assunto)
const GROUPS_FILE = path.join(DIR, 'groups.json');
try {
  const g = JSON.parse(fs.readFileSync(GROUPS_FILE, 'utf8'));
  for (const [k, v] of Object.entries(g)) groups.set(k, v);
} catch (_) { /* primeira execução */ }
let saveGroupsTimer = null;
function saveGroupsSoon() {
  if (saveGroupsTimer) return;
  saveGroupsTimer = setTimeout(() => {
    saveGroupsTimer = null;
    try { fs.writeFileSync(GROUPS_FILE, JSON.stringify(Object.fromEntries(groups))); } catch (_) {}
  }, 3000);
}
async function refreshGroups() {
  try {
    const all = await sock.groupFetchAllParticipating();
    for (const g of Object.values(all || {})) if (g && g.id && g.subject) groups.set(g.id, g.subject);
    saveGroupsSoon();
  } catch (e) { lastError = 'grupos: ' + e.message; }
}

try {
  const saved = JSON.parse(fs.readFileSync(CONTACTS_FILE, 'utf8'));
  for (const c of saved) contacts.set(c.jid, c);
} catch (_) { /* primeira execução */ }

let saveTimer = null;
function saveContactsSoon() {
  if (saveTimer) return;
  saveTimer = setTimeout(() => {
    saveTimer = null;
    try { fs.writeFileSync(CONTACTS_FILE, JSON.stringify([...contacts.values()])); } catch (_) {}
  }, 3000);
}

function push(ev) {
  ev.id = nextId++;
  events.push(ev);
  if (events.length > 800) events = events.slice(-500);
}

// ── Contatos ─────────────────────────────────────────────────────────────────
function numberOf(jid) {
  if (!jid) return '';
  if (jid.endsWith('@s.whatsapp.net')) return jid.split('@')[0].split(':')[0];
  return '';
}

function canonical(jid, alt) {
  // Se o WhatsApp mandar o id "@lid", prefira o jid de telefone quando conhecido.
  if (!jid) return jid;
  if (jid.endsWith('@lid')) {
    if (alt && alt.endsWith('@s.whatsapp.net')) { lidToPn.set(jid, alt); return alt; }
    if (lidToPn.has(jid)) return lidToPn.get(jid);
  }
  return jid;
}

function upsertContact(c) {
  if (!c || !c.id) return;
  let jid = c.id;
  if (jid.endsWith('@g.us') || jid === 'status@broadcast') return;
  if (jid.endsWith('@lid') && c.phoneNumber) { lidToPn.set(jid, c.phoneNumber); jid = c.phoneNumber; }
  const old = contacts.get(jid) || { jid };
  if (c.name) old.name = c.name;               // nome salvo na agenda
  if (c.notify) old.notify = c.notify;         // nome que a pessoa escolheu
  if (c.verifiedName && !old.name) old.name = c.verifiedName;
  contacts.set(jid, old);
  saveContactsSoon();
}

// ── Mensagens ────────────────────────────────────────────────────────────────
function describe(m) {
  const msg = normalizeMessageContent(m.message);
  if (!msg) return null;
  const type = getContentType(msg);
  if (type === 'conversation') return { kind: 'text', text: msg.conversation };
  if (type === 'extendedTextMessage') return { kind: 'text', text: msg.extendedTextMessage.text || '' };
  if (type === 'audioMessage') {
    return { kind: 'audio', text: '', seconds: msg.audioMessage.seconds || 0, ptt: !!msg.audioMessage.ptt };
  }
  if (type === 'imageMessage') return { kind: 'image', text: msg.imageMessage.caption || '' };
  if (type === 'videoMessage') return { kind: 'video', text: msg.videoMessage.caption || '' };
  if (type === 'documentMessage') return { kind: 'document', text: msg.documentMessage.fileName || '' };
  if (type === 'stickerMessage') return { kind: 'sticker', text: '' };
  if (type === 'locationMessage') return { kind: 'location', text: '' };
  if (type === 'contactMessage') return { kind: 'contact', text: msg.contactMessage.displayName || '' };
  if (type === 'reactionMessage' || type === 'protocolMessage' || type === 'senderKeyDistributionMessage') return null;
  return { kind: 'other', text: '' };
}

async function handleMessage(m, live) {
  try {
    if (!m.message || !m.key || !m.key.remoteJid) return;
    const rawJid = m.key.remoteJid;
    if (rawJid === 'status@broadcast' || rawJid.endsWith('@newsletter')) return;
    const isGroup = rawJid.endsWith('@g.us');
    const jid = canonical(rawJid, m.key.remoteJidAlt);
    const d = describe(m);
    if (!d) return;

    if (m.pushName && !m.key.fromMe && !isGroup) upsertContact({ id: jid, notify: m.pushName });

    let audioPath = '';
    if (d.kind === 'audio' && !m.key.fromMe && live) {
      try {
        const buf = await downloadMediaMessage(m, 'buffer', {}, {
          logger, reuploadRequest: sock.updateMediaMessage,
        });
        if (buf && buf.length <= MAX_AUDIO_BYTES) {
          audioPath = path.join(MEDIA_DIR, `${m.key.id}.ogg`);
          fs.writeFileSync(audioPath, buf);
        }
      } catch (e) { lastError = 'audio: ' + e.message; }
    }

    push({
      type: 'msg', live: !!live, msg_id: m.key.id, jid, group: isGroup,
      participant: m.key.participant ? canonical(m.key.participant, m.key.participantAlt) : '', from_me: !!m.key.fromMe,
      push_name: m.pushName || '', ts: Number(m.messageTimestamp) || Math.floor(Date.now() / 1000),
      kind: d.kind, text: d.text || '', seconds: d.seconds || 0, audio_path: audioPath,
      key: { remoteJid: m.key.remoteJid, id: m.key.id, fromMe: !!m.key.fromMe, participant: m.key.participant || undefined },
    });
  } catch (e) { lastError = 'msg: ' + e.message; }
}

// ── Conexão ──────────────────────────────────────────────────────────────────
async function connect() {
  const { state: auth, saveCreds } = await useMultiFileAuthState(AUTH_DIR);
  let version;
  try { ({ version } = await fetchLatestBaileysVersion()); } catch (_) { /* usa a padrão */ }

  sock = makeWASocket({
    version,
    auth,
    logger,
    browser: Browsers.windows('JARVIS'),
    printQRInTerminal: false,
    markOnlineOnConnect: false,   // o celular continua recebendo as notificações normais
    syncFullHistory: false,
    generateHighQualityLinkPreview: false,
  });

  sock.ev.on('creds.update', saveCreds);

  sock.ev.on('connection.update', async (u) => {
    const { connection, lastDisconnect, qr } = u;
    if (qr) {
      state = 'qr';
      try { await QRCode.toFile(QR_PNG, qr, { width: 420, margin: 2 }); } catch (e) { lastError = 'qr: ' + e.message; }
    }
    if (connection === 'connecting' && state !== 'qr') state = 'connecting';
    if (connection === 'open') {
      state = 'open';
      me = sock.user ? sock.user.id : null;
      try { fs.unlinkSync(QR_PNG); } catch (_) {}
      push({ type: 'state', state });
      setTimeout(refreshGroups, 4000);
    }
    if (connection === 'close') {
      const code = lastDisconnect && lastDisconnect.error && lastDisconnect.error.output
        ? lastDisconnect.error.output.statusCode : 0;
      if (code === DisconnectReason.loggedOut) {
        state = 'logged_out';
        push({ type: 'state', state });
        try { fs.rmSync(AUTH_DIR, { recursive: true, force: true }); } catch (_) {}
        setTimeout(connect, 2000);      // gera um QR novo
      } else {
        if (state === 'open') state = 'connecting';
        setTimeout(connect, 3000);
      }
    }
  });

  sock.ev.on('contacts.upsert', (list) => list.forEach(upsertContact));
  sock.ev.on('contacts.update', (list) => list.forEach(upsertContact));
  sock.ev.on('groups.upsert', (list) => {
    for (const g of list || []) if (g && g.id && g.subject) groups.set(g.id, g.subject);
    saveGroupsSoon();
  });
  sock.ev.on('groups.update', (list) => {
    for (const g of list || []) if (g && g.id && g.subject) groups.set(g.id, g.subject);
    saveGroupsSoon();
  });
  sock.ev.on('lid-mapping.update', (m) => {
    try { if (m && m.lid && m.pn) lidToPn.set(m.lid, m.pn); } catch (_) {}
  });
  sock.ev.on('messaging-history.set', ({ contacts: cs, messages }) => {
    (cs || []).forEach(upsertContact);
    (messages || []).slice(-1500).forEach((m) => handleMessage(m, false));
  });
  sock.ev.on('messages.upsert', ({ messages, type }) => {
    // 'notify' = mensagem nova (inclusive as que chegaram com o JARVIS fechado)
    for (const m of messages) handleMessage(m, type === 'notify');
  });
  sock.ev.on('call', (calls) => {
    for (const c of calls || []) {
      if (c.status === 'offer') {
        push({ type: 'call', jid: canonical(c.from, null), video: !!c.isVideo, ts: Math.floor(Date.now() / 1000) });
      }
    }
  });
}

// ── Envio ────────────────────────────────────────────────────────────────────
async function resolveJid(to) {
  to = String(to || '').trim();
  if (to.includes('@')) return to;
  const digits = to.replace(/\D/g, '');
  if (digits.length < 8) throw new Error('número inválido');
  // onWhatsApp acerta detalhes como o 9º dígito de celulares do Brasil
  const r = await sock.onWhatsApp(digits + '@s.whatsapp.net');
  if (!r || !r[0] || !r[0].exists) throw new Error('esse número não tem WhatsApp');
  return r[0].jid;
}

// ── HTTP local ───────────────────────────────────────────────────────────────
function reply(res, code, obj) {
  const body = JSON.stringify(obj);
  res.writeHead(code, { 'Content-Type': 'application/json; charset=utf-8' });
  res.end(body);
}

function readBody(req) {
  return new Promise((resolve) => {
    let b = '';
    req.on('data', (c) => { b += c; if (b.length > 1e6) req.destroy(); });
    req.on('end', () => { try { resolve(JSON.parse(b || '{}')); } catch (_) { resolve({}); } });
  });
}

const server = http.createServer(async (req, res) => {
  if (!TOKEN || req.headers['x-token'] !== TOKEN) return reply(res, 401, { error: 'não autorizado' });
  const url = new URL(req.url, 'http://127.0.0.1');
  try {
    if (url.pathname === '/status') {
      return reply(res, 200, { state, me, boot: BOOT, error: lastError, qr: fs.existsSync(QR_PNG) ? QR_PNG : '' });
    }
    if (url.pathname === '/events') {
      const after = parseInt(url.searchParams.get('after') || '0', 10);
      return reply(res, 200, { boot: BOOT, events: events.filter((e) => e.id > after) });
    }
    if (url.pathname === '/contacts') {
      return reply(res, 200, { contacts: [...contacts.values()].map((c) => ({ ...c, number: numberOf(c.jid) })) });
    }
    if (url.pathname === '/groups') {
      if (!groups.size && state === 'open') await refreshGroups();
      return reply(res, 200, { groups: [...groups.entries()].map(([jid, name]) => ({ jid, name })) });
    }
    if (url.pathname === '/send' && req.method === 'POST') {
      if (state !== 'open') return reply(res, 503, { error: 'WhatsApp ainda não está conectado' });
      const { to, text } = await readBody(req);
      if (!text || !String(text).trim()) return reply(res, 400, { error: 'mensagem vazia' });
      const jid = await resolveJid(to);
      const sent = await sock.sendMessage(jid, { text: String(text) });
      push({
        type: 'msg', live: true, msg_id: sent.key.id, jid, group: jid.endsWith('@g.us'), participant: '',
        from_me: true, push_name: '', ts: Math.floor(Date.now() / 1000), kind: 'text',
        text: String(text), seconds: 0, audio_path: '', key: sent.key,
      });
      return reply(res, 200, { ok: true, jid });
    }
    if (url.pathname === '/read' && req.method === 'POST') {
      const { keys } = await readBody(req);
      if (state === 'open' && Array.isArray(keys) && keys.length) await sock.readMessages(keys);
      return reply(res, 200, { ok: true });
    }
    if (url.pathname === '/logout' && req.method === 'POST') {
      try { await sock.logout(); } catch (_) {}
      return reply(res, 200, { ok: true });
    }
    return reply(res, 404, { error: 'rota inexistente' });
  } catch (e) {
    return reply(res, 500, { error: String(e && e.message || e) });
  }
});

server.listen(PORT, '127.0.0.1', () => {
  console.log('[ponte-whatsapp] pronta em 127.0.0.1:' + server.address().port);
  connect().catch((e) => { lastError = 'connect: ' + e.message; console.error(e); });
});

process.on('unhandledRejection', (e) => { lastError = 'rejection: ' + (e && e.message || e); });
process.on('uncaughtException', (e) => { lastError = 'exception: ' + (e && e.message || e); });
