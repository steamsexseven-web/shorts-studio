// Co-op networking over WebRTC data channels (PeerJS). The host is authoritative.
// A 4-digit room code maps to a PeerJS id. Internet is needed only for the signalling handshake;
// on the same Wi-Fi the data channel normally connects directly between devices.
const PREFIX = 'lastbell-v1-';
let PeerCls = null;
async function loadPeer() {
  if (!PeerCls) { const m = await import('https://esm.sh/peerjs@1.5.4?bundle'); PeerCls = m.Peer || m.default; }
  return PeerCls;
}
const withTimeout = (p, ms, msg) => Promise.race([p, new Promise((_, rej) => setTimeout(() => rej(new Error(msg)), ms))]);

export class Net {
  constructor() {
    this.peer = null; this.conns = new Map(); this.host = null; this.isHost = false;
    this.roster = []; this.myId = null; this.code = null; this.started = false; this.n = 0; this.h = {};
  }
  on(t, fn) { this.h[t] = fn; return this; }
  fire(t, ...a) { this.h[t]?.(...a); }

  async hostRoom(name) {
    const Peer = await loadPeer();
    for (let attempt = 0; attempt < 4; attempt++) {
      const code = String(1000 + Math.floor(Math.random() * 9000));
      try {
        this.peer = await withTimeout(new Promise((res, rej) => {
          const p = new Peer(PREFIX + code);
          p.on('open', () => res(p)); p.on('error', (e) => rej(e));
        }), 10000, 'Сервер соединения не отвечает. Проверьте интернет.');
        this.code = code; break;
      } catch (e) { if (this.peer) this.peer.destroy(); this.peer = null; if (!String(e.type || '').includes('unavailable-id')) throw e; }
    }
    if (!this.peer) throw new Error('Не удалось создать комнату. Попробуйте ещё раз.');
    this.isHost = true; this.myId = 'p0'; this.roster = [{ id: 'p0', name }];
    this.peer.on('connection', (c) => this.accept(c));
    this.peer.on('disconnected', () => { try { this.peer.reconnect(); } catch { /* ignore */ } });
    return this.code;
  }
  accept(conn) {
    conn.on('open', () => {
      if (this.started) { conn.send({ t: 'reject', reason: 'Игра уже началась.' }); setTimeout(() => conn.close(), 300); return; }
      if (this.roster.length >= 4) { conn.send({ t: 'reject', reason: 'Комната заполнена (4 игрока).' }); setTimeout(() => conn.close(), 300); return; }
      const pid = 'p' + (++this.n);
      this.conns.set(pid, conn);
      conn.on('data', (d) => {
        if (d && d.t === 'hello') {
          this.roster.push({ id: pid, name: String(d.name || 'Игрок').slice(0, 14) });
          conn.send({ t: 'welcome', pid, roster: this.roster });
          this.broadcast({ t: 'roster', roster: this.roster });
          this.fire('roster', this.roster);
        } else if (d) this.fire('msg', pid, d);
      });
      const gone = () => {
        if (!this.conns.has(pid)) return;
        this.conns.delete(pid); this.roster = this.roster.filter((r) => r.id !== pid);
        this.broadcast({ t: 'roster', roster: this.roster }); this.fire('roster', this.roster); this.fire('left', pid);
      };
      conn.on('close', gone); conn.on('error', gone);
    });
  }
  async join(code, name) {
    const Peer = await loadPeer();
    this.peer = await withTimeout(new Promise((res, rej) => { const p = new Peer(); p.on('open', () => res(p)); p.on('error', rej); }), 10000, 'Сервер соединения не отвечает. Проверьте интернет.');
    return withTimeout(new Promise((res, rej) => {
      const conn = this.peer.connect(PREFIX + code, { reliable: true });
      this.peer.on('error', (e) => rej(new Error(String(e.type) === 'peer-unavailable' ? 'Комната с таким кодом не найдена.' : 'Ошибка соединения: ' + e.type)));
      conn.on('open', () => conn.send({ t: 'hello', name }));
      conn.on('data', (d) => {
        if (!d) return;
        if (d.t === 'welcome') { this.myId = d.pid; this.roster = d.roster; this.host = conn; res(d); }
        else if (d.t === 'reject') rej(new Error(d.reason));
        else if (d.t === 'roster') { this.roster = d.roster; this.fire('roster', d.roster); }
        else this.fire('msg', 'p0', d);
      });
      conn.on('close', () => this.fire('hostlost'));
      conn.on('error', () => this.fire('hostlost'));
    }), 12000, 'Хост не ответил. Проверьте код и что вы в одной сети.');
  }
  send(d) { if (this.host && this.host.open) this.host.send(d); }
  broadcast(d) { for (const c of this.conns.values()) if (c.open) c.send(d); }
  close() { this.started = false; try { this.peer?.destroy(); } catch { /* ignore */ } this.peer = null; this.conns.clear(); this.host = null; this.h = {}; }
}
