/* ShepherdStream studio: receives phone cameras over WebRTC, switches between sources with overlays,
   and sends the program feed to the local server, which streams it with FFmpeg. */
(() => {
  const C = window.SS_CONFIG, T = window.SS_TOKEN;
  const $ = (id) => document.getElementById(id);
  const api = (path, opts = {}) => fetch(path, { ...opts, headers: { "X-SS-Token": T, ...(opts.headers || {}) } });
  const sb = supabase.createClient(C.supabaseUrl, C.supabaseKey, { auth: { persistSession: false } });

  let settings = {};
  let channel = null;
  const sources = [];          // {id, kind, name, el (video/canvas), stream, pc, online}
  let previewId = null, programId = null, prevProgramId = null, fadeStart = 0, fadeMs = 0;
  const overlay = { lower: false, lowerT: 0, logo: false, logoT: 0, lyricsT: 0, pLowerT: 0, fullT: 0 };
  let logoImg = null, titleCanvas = document.createElement("canvas");
  let W = 1280, H = 720;
  const program = $("program"), pctx = program.getContext("2d");
  const preview = $("preview"), vctx = preview.getContext("2d");

  // ---------------------------------------------------------------- helpers
  function toast(msg, bad) {
    const t = $("toast"); t.textContent = msg; t.className = "toast" + (bad ? " bad" : "");
    clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.add("hidden"), bad ? 9000 : 4500);
  }
  function fmt(sec) { sec = Math.max(0, Math.floor(sec)); return `${Math.floor(sec / 3600)}:${String(Math.floor(sec % 3600 / 60)).padStart(2, "0")}:${String(sec % 60).padStart(2, "0")}`; }
  const byId = (id) => sources.find((s) => s.id === id);
  document.querySelectorAll("dialog [data-close]").forEach((b) => b.addEventListener("click", () => b.closest("dialog").close()));
  function confirmBox(title, text, ok) {
    return new Promise((res) => {
      $("confirm-title").textContent = title; $("confirm-text").textContent = text; $("confirm-ok").textContent = ok;
      const d = $("dlg-confirm");
      const done = (v) => { d.removeEventListener("close", onClose); $("confirm-ok").onclick = null; res(v); };
      const onClose = () => done(false);
      d.addEventListener("close", onClose);
      $("confirm-ok").onclick = () => { d.removeEventListener("close", onClose); d.close(); done(true); };
      d.showModal();
    });
  }

  // ---------------------------------------------------------------- settings
  async function loadSettings() {
    settings = await (await api("/api/settings")).json();
    W = settings.quality === "1080" ? 1920 : 1280; H = settings.quality === "1080" ? 1080 : 720;
    program.width = preview.width = W; program.height = preview.height = H;
    $("title-text").value = settings.title_text || "";
    $("title-bg").innerHTML = (settings.backgrounds || []).map((b) => `<option ${b === settings.title_background ? "selected" : ""}>${b}</option>`).join("") || "<option value=''>Plain</option>";
    logoImg = null;
    if (settings.has_logo) { const i = new Image(); i.onload = () => (logoImg = i); i.src = "/api/logo?t=" + T + "&v=" + Date.now(); }
    $("logo-hint").textContent = settings.has_logo ? "" : "Add your logo in Settings";
    if (!settings.ffmpeg) toast("FFmpeg isn't installed, so streaming and recording won't work.", true);
    renderTitle();
  }
  async function saveSettings(patch) {
    Object.assign(settings, patch);
    await api("/api/settings", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(settings) });
  }
  function openSettings() {
    const d = settings.destinations;
    $("yt-on").checked = d.youtube.enabled; $("yt-key").value = d.youtube.key || "";
    $("fb-on").checked = d.facebook.enabled; $("fb-key").value = d.facebook.key || "";
    $("cu-on").checked = d.custom.enabled; $("cu-url").value = d.custom.url || ""; $("cu-key").value = d.custom.key || "";
    $("quality").value = settings.quality; $("kbps").value = String(settings.video_kbps);
    $("church").value = settings.church_name || ""; $("logo-corner").value = settings.logo_corner || "top-right";
    $("rec-dir").textContent = settings.record_dir;
    $("dlg-settings").showModal();
  }
  $("show-keys").addEventListener("change", (e) => ["yt-key", "fb-key", "cu-key"].forEach((i) => ($(i).type = e.target.checked ? "text" : "password")));
  $("btn-settings").onclick = openSettings;
  $("btn-save").onclick = async () => {
    if (live.on) { toast("Stop the livestream before changing settings.", true); return; }
    const f = $("logo-file").files[0];
    if (f) await api("/api/logo", { method: "POST", body: f });
    await saveSettings({
      destinations: {
        youtube: { enabled: $("yt-on").checked, key: $("yt-key").value.trim() },
        facebook: { enabled: $("fb-on").checked, key: $("fb-key").value.trim() },
        custom: { enabled: $("cu-on").checked, url: $("cu-url").value.trim(), key: $("cu-key").value.trim() },
      },
      quality: $("quality").value, video_kbps: Number($("kbps").value), church_name: $("church").value.trim(),
      logo_corner: $("logo-corner").value,
    });
    $("logo-file").value = ""; $("dlg-settings").close(); await loadSettings(); toast("Settings saved.");
  };
  $("btn-logo-remove").onclick = async () => { await api("/api/logo", { method: "POST", body: "" }); await loadSettings(); toast("Logo removed."); };

  // ---------------------------------------------------------------- title card source
  function renderTitle() {
    titleCanvas.width = W; titleCanvas.height = H;
    const c = titleCanvas.getContext("2d");
    const draw = (img) => {
      c.fillStyle = "#071920"; c.fillRect(0, 0, W, H);
      if (img) { const s = Math.max(W / img.width, H / img.height); c.drawImage(img, (W - img.width * s) / 2, (H - img.height * s) / 2, img.width * s, img.height * s); }
      c.fillStyle = "rgba(5,15,20,.35)"; c.fillRect(0, 0, W, H);
      const text = $("title-text").value.trim() || "Our service will begin shortly";
      c.textAlign = "center"; c.textBaseline = "middle"; c.fillStyle = "white";
      c.shadowColor = "rgba(0,0,0,.5)"; c.shadowBlur = H * 0.02;
      let size = H * 0.085; c.font = `700 ${size}px Inter, sans-serif`;
      while (c.measureText(text).width > W * 0.84 && size > 20) { size -= 2; c.font = `700 ${size}px Inter, sans-serif`; }
      c.fillText(text, W / 2, H * 0.46);
      if (settings.church_name) { c.font = `500 ${H * 0.04}px Inter, sans-serif`; c.fillStyle = "#D4A843"; c.fillText(settings.church_name, W / 2, H * 0.58); }
      c.shadowBlur = 0;
      const t = byId("title"); if (t) t.el.getContext("2d").drawImage(titleCanvas, 0, 0, t.el.width, t.el.height);
    };
    const bg = $("title-bg").value;
    if (bg) { const i = new Image(); i.onload = () => draw(i); i.onerror = () => draw(null); i.src = "/backgrounds/" + encodeURIComponent(bg); } else draw(null);
  }
  $("title-text").addEventListener("input", () => { clearTimeout(renderTitle.t); renderTitle.t = setTimeout(() => { renderTitle(); saveSettings({ title_text: $("title-text").value }); }, 300); });
  $("title-bg").addEventListener("change", () => { renderTitle(); saveSettings({ title_background: $("title-bg").value }); });

  // ---------------------------------------------------------------- sources
  function addSource(src) {
    sources.push(src);
    renderSources();
    if (!previewId) setPreview(src.id);
    return src;
  }
  function removeSource(id) {
    const i = sources.findIndex((s) => s.id === id); if (i < 0) return;
    const s = sources[i];
    if (s.pc) try { s.pc.close(); } catch (e) {}
    if (s.stream && s.kind !== "phone") s.stream.getTracks().forEach((t) => t.stop());
    removeAudio(id);
    sources.splice(i, 1);
    if (previewId === id) previewId = null;
    if (programId === id) programId = null;
    renderSources(); sendTally();
  }
  function renderSources() {
    const box = $("sources");
    box.innerHTML = "";
    sources.forEach((s, n) => {
      const tile = document.createElement("div");
      tile.className = "src" + (s.id === previewId ? " preview" : "") + (s.id === programId ? " program" : "") + (s.online === false ? " offline" : "");
      tile.appendChild(s.el);
      const lab = document.createElement("div"); lab.className = "label";
      lab.innerHTML = `<span class="num">${n + 1}</span><span class="nm"></span><span class="state"></span>`;
      lab.querySelector(".nm").textContent = s.name;
      lab.querySelector(".state").textContent = s.kind === "phone" ? (s.online === false ? "Reconnecting…" : "Phone") : s.kind === "title" ? "" : s.kind === "screen" ? "Window" : "USB";
      tile.appendChild(lab);
      if (s.kind !== "title") {
        const x = document.createElement("button"); x.className = "x"; x.textContent = "✕"; x.title = "Remove";
        x.onclick = (e) => { e.stopPropagation(); if (s.kind === "phone") send("kick", { to: s.id }); removeSource(s.id); };
        tile.appendChild(x);
      }
      tile.onclick = () => setPreview(s.id);
      tile.ondblclick = () => { setPreview(s.id); take(0); };
      box.appendChild(tile);
      if (s.el.tagName === "VIDEO" && s.el.paused) s.el.play().catch(() => {});
    });
    const phones = sources.filter((s) => s.kind === "phone").length;
    if (!phones) {
      const e = document.createElement("div"); e.className = "empty";
      e.innerHTML = `No phone cameras yet. Click <b>Phone code</b> at the top and scan it with a phone to add one.`;
      box.appendChild(e);
    }
    $("pv-name").textContent = byId(previewId)?.name || "";
    $("pg-name").textContent = byId(programId)?.name || "";
  }
  function setPreview(id) { previewId = id; renderSources(); sendTally(); }
  function take(ms) {
    if (!previewId || previewId === programId) return;
    prevProgramId = programId; programId = previewId; fadeMs = ms; fadeStart = performance.now();
    // swap: the old program becomes the next preview, like a classic switcher
    previewId = prevProgramId || previewId;
    renderSources(); sendTally();
  }
  $("btn-cut").onclick = () => take(0);
  $("btn-fade").onclick = () => take(Number($("fade-ms").value));

  function makeVideo(stream, muted = true) {
    const v = document.createElement("video");
    v.autoplay = true; v.playsInline = true; v.muted = muted; v.srcObject = stream;
    v.play().catch(() => {});
    return v;
  }
  // built-in title card source
  (() => { const c = document.createElement("canvas"); c.width = 320; c.height = 180; addSource({ id: "title", kind: "title", name: "Title card", el: c, online: true }); })();

  $("btn-add-cam").onclick = async () => {
    try {
      const tmp = await navigator.mediaDevices.getUserMedia({ video: true }); tmp.getTracks().forEach((t) => t.stop());
      const cams = (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "videoinput");
      const used = sources.filter((s) => s.kind === "device").map((s) => s.deviceId);
      const cam = cams.find((c) => !used.includes(c.deviceId)) || cams[0];
      if (!cam) { toast("No USB camera or capture card found.", true); return; }
      const stream = await navigator.mediaDevices.getUserMedia({ video: { deviceId: { exact: cam.deviceId }, width: { ideal: 1920 }, height: { ideal: 1080 }, frameRate: { ideal: 30 } } });
      addSource({ id: "dev-" + cam.deviceId.slice(0, 8), kind: "device", deviceId: cam.deviceId, name: cam.label || "USB camera", el: makeVideo(stream), stream, online: true });
    } catch (e) { toast("Couldn't open the camera: " + e.message, true); }
  };
  $("btn-add-screen").onclick = async () => {
    try {
      const stream = await navigator.mediaDevices.getDisplayMedia({ video: { frameRate: 30 }, audio: false });
      const track = stream.getVideoTracks()[0];
      const src = addSource({ id: "scr-" + Date.now(), kind: "screen", name: track.label || "Window", el: makeVideo(stream), stream, online: true });
      track.onended = () => removeSource(src.id);
    } catch (e) { if (e.name !== "NotAllowedError") toast("Couldn't capture the window: " + e.message, true); }
  };

  // ---------------------------------------------------------------- phone connection (signaling via Supabase Realtime)
  const ALPHA = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";
  let code = localStorage.getItem("ss-studio-code");
  if (!code) { code = Array.from(crypto.getRandomValues(new Uint8Array(8)), (b) => ALPHA[b % ALPHA.length]).join(""); localStorage.setItem("ss-studio-code", code); }
  const pretty = (c) => c.slice(0, 4) + "-" + c.slice(4);
  function send(event, payload) { if (channel) channel.send({ type: "broadcast", event, payload }); }
  function sendTally() { send("tally", { program: programId ? [programId] : [], preview: previewId ? [previewId] : [] }); }
  setInterval(sendTally, 4000);

  function joinChannel() {
    if (channel) sb.removeChannel(channel);
    $("code-chip").textContent = pretty(code);
    channel = sb.channel("studio:" + code, { config: { broadcast: { self: false, ack: false } } });
    channel
      .on("broadcast", { event: "join" }, ({ payload }) => {
        const s = byId(payload.id);
        if (s && s.pc && s.pc.connectionState === "connected") return;
        send("welcome", { to: payload.id });
      })
      .on("broadcast", { event: "offer" }, ({ payload }) => answer(payload))
      .on("broadcast", { event: "bye" }, ({ payload }) => removeSource(payload.from))
      .on("broadcast", { event: "presents" }, ({ payload }) => onPresents(payload || {}))
      .subscribe((st) => {
        if (st === "SUBSCRIBED") { $("net").textContent = "Ready for phones"; send("studio-hello", {}); shareCode(); }
        else if (st === "CHANNEL_ERROR" || st === "TIMED_OUT") $("net").textContent = "No internet: phones can't find the studio";
      });
  }

  async function answer({ from, name, sdp }) {
    let s = byId(from);
    if (s && s.pc) { try { s.pc.close(); } catch (e) {} }
    const pc = new RTCPeerConnection({ iceServers: C.iceServers });
    const stream = new MediaStream();
    pc.ontrack = (e) => {
      stream.addTrack(e.track);
      if (e.track.kind === "audio") addAudio(from, name + " (phone mic)", new MediaStream([e.track]));
      const src = byId(from); if (src) { src.el.srcObject = stream; src.el.play().catch(() => {}); }
    };
    pc.onconnectionstatechange = () => {
      const src = byId(from); if (!src) return;
      const st = pc.connectionState;
      src.online = st === "connected";
      if (st === "connected") toast(`${src.name} connected.`);
      if (st === "failed") toast(`${src.name} lost connection. Check that the phone is on the same Wi-Fi.`, true);
      renderSources();
    };
    if (!s) s = addSource({ id: from, kind: "phone", name: name || "Phone", el: makeVideo(stream), stream, online: false });
    else { s.name = name || s.name; s.stream = stream; s.el.srcObject = stream; }
    s.pc = pc;
    await pc.setRemoteDescription({ type: "offer", sdp });
    await pc.setLocalDescription(await pc.createAnswer());
    await new Promise((res) => {
      if (pc.iceGatheringState === "complete") return res();
      const t = setTimeout(res, 2500);
      pc.addEventListener("icegatheringstatechange", () => { if (pc.iceGatheringState === "complete") { clearTimeout(t); res(); } });
    });
    send("answer", { to: from, sdp: pc.localDescription.sdp });
  }

  // ShepherdPresents on this same computer reads the code from here and links by itself
  function shareCode() { api("/api/studio-code", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code }) }).catch(() => {}); }

  function showConnect() {
    const url = C.camUrl + "/?s=" + code;
    const qr = qrcode(0, "M"); qr.addData(url); qr.make();
    $("qr").innerHTML = qr.createSvgTag({ cellSize: 6, margin: 0, scalable: true });
    $("big-code").textContent = pretty(code); $("cam-url").textContent = C.camUrl.replace("https://", "");
    $("dlg-connect").showModal();
  }
  $("btn-connect").onclick = showConnect;
  $("btn-newcode").onclick = async () => {
    if (!(await confirmBox("Make a new phone code?", "Phones connected with the old code will need to scan the new one.", "Make new code"))) return;
    code = Array.from(crypto.getRandomValues(new Uint8Array(8)), (b) => ALPHA[b % ALPHA.length]).join("");
    localStorage.setItem("ss-studio-code", code); joinChannel(); showConnect();
  };

  // ---------------------------------------------------------------- audio mixer
  const actx = new AudioContext({ sampleRate: 48000 });
  const master = actx.createGain(), dest = actx.createMediaStreamDestination(), masterAn = actx.createAnalyser();
  master.connect(dest); master.connect(masterAn); masterAn.fftSize = 512;
  // a silent tone keeps the audio track running even when nothing else is connected
  const keep = actx.createConstantSource(); keep.offset.value = 0; keep.connect(master); keep.start();
  const channels = new Map();
  function addAudio(id, name, stream) {
    removeAudio(id);
    const srcNode = actx.createMediaStreamSource(stream), gain = actx.createGain(), an = actx.createAnalyser();
    an.fftSize = 512; srcNode.connect(gain); gain.connect(an); gain.connect(master);
    const row = document.createElement("div"); row.className = "ch";
    row.innerHTML = `<span class="nm"></span><button class="btn mute">Mute</button><input type="range" min="0" max="1.5" step="0.01" value="1"><div class="meter"><span></span></div>`;
    row.querySelector(".nm").textContent = name;
    const btn = row.querySelector(".mute"), sl = row.querySelector("input");
    let muted = false;
    btn.onclick = () => { muted = !muted; btn.classList.toggle("on", muted); btn.textContent = muted ? "Muted" : "Mute"; gain.gain.value = muted ? 0 : Number(sl.value); };
    sl.oninput = () => { if (!muted) gain.gain.value = Number(sl.value); };
    $("mixer").appendChild(row);
    channels.set(id, { srcNode, gain, an, row, stream });
    actx.resume();
  }
  function removeAudio(id) {
    const c = channels.get(id); if (!c) return;
    try { c.srcNode.disconnect(); c.gain.disconnect(); } catch (e) {}
    if (id.startsWith("in-")) c.stream.getTracks().forEach((t) => t.stop());
    c.row.remove(); channels.delete(id);
  }
  async function listInputs() {
    try {
      const devs = (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "audioinput");
      $("audio-in").innerHTML = `<option value="">Add computer audio input…</option>` + devs.map((d, i) => `<option value="${d.deviceId}">${d.label || "Audio input " + (i + 1)}</option>`).join("");
    } catch (e) {}
  }
  $("audio-in").addEventListener("focus", listInputs);
  $("audio-in").addEventListener("change", async (e) => {
    const id = e.target.value; if (!id) return;
    try {
      const st = await navigator.mediaDevices.getUserMedia({ audio: { deviceId: { exact: id }, echoCancellation: false, noiseSuppression: false, autoGainControl: false, channelCount: 2 } });
      addAudio("in-" + id.slice(0, 8), e.target.selectedOptions[0].textContent, st);
    } catch (err) { toast("Couldn't open that audio input: " + err.message, true); }
    e.target.value = ""; listInputs();
  });
  const buf = new Uint8Array(512);
  function level(an) { an.getByteTimeDomainData(buf); let m = 0; for (let i = 0; i < buf.length; i++) m = Math.max(m, Math.abs(buf[i] - 128)); return Math.min(1, m / 110); }
  setInterval(() => {
    channels.forEach((c) => (c.row.querySelector(".meter span").style.width = (level(c.an) * 100).toFixed(0) + "%"));
    $("master-meter").style.width = (level(masterAn) * 100).toFixed(0) + "%";
  }, 60);
  document.addEventListener("click", () => actx.resume(), { once: true });

  // ---------------------------------------------------------------- overlays
  $("btn-lt").onclick = () => toggleLower();
  function toggleLower() {
    overlay.lower = !overlay.lower;
    $("btn-lt").textContent = overlay.lower ? "Hide" : "Show";
    $("btn-lt").classList.toggle("primary", !overlay.lower); $("btn-lt").classList.toggle("on", overlay.lower);
  }
  $("btn-logo").onclick = () => {
    if (!logoImg) { toast("Add your logo in Settings first."); return; }
    overlay.logo = !overlay.logo; $("btn-logo").textContent = overlay.logo ? "Hide logo" : "Show logo"; $("btn-logo").classList.toggle("on", overlay.logo);
  };

  // ---------------------------------------------------------------- compositor
  function drawSource(ctx, s, alpha = 1) {
    if (!s) return;
    const el = s.kind === "title" ? titleCanvas : s.el;
    const w = el.videoWidth || el.width, h = el.videoHeight || el.height;
    if (!w || !h) return;
    const sc = Math.min(W / w, H / h), dw = w * sc, dh = h * sc;
    ctx.globalAlpha = alpha;
    try { ctx.drawImage(el, (W - dw) / 2, (H - dh) / 2, dw, dh); } catch (e) {}
    ctx.globalAlpha = 1;
  }
  const ease = (t) => t < .5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
  function drawOverlays(ctx, dt) {
    overlay.lowerT = Math.max(0, Math.min(1, overlay.lowerT + (overlay.lower ? dt : -dt) / 400));
    overlay.logoT = Math.max(0, Math.min(1, overlay.logoT + (overlay.logo ? dt : -dt) / 400));
    if (overlay.logoT > 0 && logoImg) {
      const lh = H * 0.1, lw = logoImg.width * (lh / logoImg.height), m = H * 0.045;
      const corner = settings.logo_corner || "top-right";
      const x = corner.endsWith("left") ? m : W - lw - m, y = corner.startsWith("bottom") ? H - lh - m : m;
      ctx.globalAlpha = 0.9 * overlay.logoT; ctx.drawImage(logoImg, x, y, lw, lh); ctx.globalAlpha = 1;
    }
    drawLyrics(ctx, dt);
    // a lower third from ShepherdPresents replaces the one typed here while it's showing
    const pl = pres.allow ? pres.lower : null;
    overlay.pLowerT = Math.max(0, Math.min(1, overlay.pLowerT + (pl ? dt : -dt) / 400));
    if (pl) pres.lowerShown = pl;
    if (overlay.pLowerT > 0 && pres.lowerShown) {
      const l = pres.lowerShown;
      if (l.img) drawGraphic(ctx, l.img, ease(overlay.pLowerT));
      else drawLowerThird(ctx, l.line1 || "", l.line2 || "", ease(overlay.pLowerT));
    }
    if (overlay.lowerT > 0 && overlay.pLowerT < 0.05) drawLowerThird(ctx, $("lt1").value.trim(), $("lt2").value.trim(), ease(overlay.lowerT));
  }
  function drawLowerThird(ctx, l1, l2, t) {
    if (!l1 && !l2) return;
    const x = W * 0.06, y = H * 0.74, h1 = H * 0.072, h2 = H * 0.05;
    ctx.font = `700 ${h1 * 0.56}px Inter, sans-serif`; const w1 = ctx.measureText(l1).width;
    ctx.font = `500 ${h2 * 0.58}px Inter, sans-serif`; const w2 = ctx.measureText(l2).width;
    const bw = Math.max(w1, w2) + H * 0.07;
    ctx.save(); ctx.beginPath(); ctx.rect(x, 0, bw * t + 8, H); ctx.clip();
    ctx.fillStyle = "rgba(7,25,32,.9)"; ctx.fillRect(x, y, bw, h1 + (l2 ? h2 : 0));
    ctx.fillStyle = "#2FA4B5"; ctx.fillRect(x, y, H * 0.008, h1 + (l2 ? h2 : 0));
    ctx.textBaseline = "middle"; ctx.fillStyle = "white"; ctx.font = `700 ${h1 * 0.56}px Inter, sans-serif`;
    ctx.fillText(l1, x + H * 0.035, y + h1 / 2 + 1);
    if (l2) { ctx.fillStyle = "#c9d3e6"; ctx.font = `500 ${h2 * 0.58}px Inter, sans-serif`; ctx.fillText(l2, x + H * 0.035, y + h1 + h2 * 0.42); }
    ctx.restore();
  }
  // A lower-third graphic: a full-frame 16:9 PNG with transparency is laid over the whole picture;
  // anything else sits in the lower left.
  function drawGraphic(ctx, img, t) {
    const w = img.naturalWidth || img.width, h = img.naturalHeight || img.height;
    if (!w || !h) return;
    ctx.globalAlpha = t;
    if (Math.abs(w / h - 16 / 9) < 0.02) ctx.drawImage(img, 0, 0, W, H);
    else {
      const sc = Math.min((W * 0.6) / w, (H * 0.24) / h), dw = w * sc, dh = h * sc;
      ctx.drawImage(img, W * 0.06, H * 0.92 - dh, dw, dh);
    }
    ctx.globalAlpha = 1;
  }
  // Lyrics and Bible verses from ShepherdPresents, as a band across the bottom of the picture
  function wrapLines(ctx, text, maxW) {
    const out = [];
    for (const para of String(text).split("\n")) {
      if (!para.trim()) continue;
      let line = "";
      for (const word of para.trim().split(/\s+/)) {
        const tryLine = line ? line + " " + word : word;
        if (ctx.measureText(tryLine).width > maxW && line) { out.push(line); line = word; } else line = tryLine;
      }
      if (line) out.push(line);
    }
    return out;
  }
  function drawLyrics(ctx, dt) {
    // a lower third takes the bottom of the picture while it's showing
    const lowerUp = (pres.allow && pres.lower) || overlay.lower;
    const L = pres.allow && pres.allowLyrics && !lowerUp ? pres.lyrics : null;
    overlay.lyricsT = Math.max(0, Math.min(1, overlay.lyricsT + (L ? dt : -dt) / 300));
    if (L) pres.lyricsShown = L;
    const S = pres.lyricsShown;
    if (overlay.lyricsT <= 0 || !S || !S.text) return;
    const maxW = W * 0.86, isVerse = S.kind === "scripture";
    let size = H * 0.05, lines;
    for (;;) {
      ctx.font = `600 ${size}px Inter, sans-serif`;
      lines = isVerse ? wrapLines(ctx, S.text, maxW) : String(S.text).split("\n").filter((x) => x.trim());
      const widest = Math.max(...lines.map((x) => ctx.measureText(x).width));
      if ((widest <= maxW && lines.length <= 4) || size <= H * 0.03) break;
      size -= 1;
    }
    if (!isVerse) lines = lines.flatMap((x) => (ctx.measureText(x).width > maxW ? wrapLines(ctx, x, maxW) : [x]));
    lines = lines.slice(0, 5);
    const lh = size * 1.22, refH = S.ref ? H * 0.04 : 0, pad = H * 0.03;
    const bandH = lines.length * lh + refH + pad * 2, y0 = H - bandH;
    const t = ease(overlay.lyricsT);
    ctx.save();
    ctx.globalAlpha = t;
    const g = ctx.createLinearGradient(0, y0, 0, H);
    g.addColorStop(0, "rgba(4,14,18,0)"); g.addColorStop(0.25, "rgba(4,14,18,.78)"); g.addColorStop(1, "rgba(4,14,18,.9)");
    ctx.fillStyle = g; ctx.fillRect(0, y0 - H * 0.03, W, bandH + H * 0.03);
    ctx.textAlign = "center"; ctx.textBaseline = "top"; ctx.fillStyle = "#fff";
    ctx.shadowColor = "rgba(0,0,0,.6)"; ctx.shadowBlur = H * 0.006;
    ctx.font = `600 ${size}px Inter, sans-serif`;
    lines.forEach((x, i) => ctx.fillText(x, W / 2, y0 + pad + i * lh));
    if (S.ref) { ctx.font = `500 ${H * 0.028}px Inter, sans-serif`; ctx.fillStyle = "#D4A843"; ctx.fillText(S.ref, W / 2, y0 + pad + lines.length * lh + H * 0.008); }
    ctx.restore();
  }
  let last = performance.now();
  function frame() {
    const now = performance.now(), dt = now - last; last = now;
    pctx.fillStyle = "#000"; pctx.fillRect(0, 0, W, H);
    const fadeT = fadeMs ? Math.min(1, (now - fadeStart) / fadeMs) : 1;
    if (fadeT < 1 && prevProgramId) { drawSource(pctx, byId(prevProgramId), 1); drawSource(pctx, byId(programId), ease(fadeT)); }
    else drawSource(pctx, byId(programId), 1);
    drawFull(pctx, dt);
    drawOverlays(pctx, dt);
    vctx.fillStyle = "#000"; vctx.fillRect(0, 0, W, H);
    drawSource(vctx, byId(previewId), 1);
  }
  // setInterval keeps running when the window is in the background (the launcher turns off throttling)
  setInterval(frame, 1000 / 30);

  // ---------------------------------------------------------------- outputs
  const programStream = program.captureStream(30);
  function pickMime(kind) {
    const list = kind === "record"
      ? ["video/mp4;codecs=avc1.640028,mp4a.40.2", "video/webm;codecs=h264,opus", "video/webm;codecs=vp9,opus", "video/webm;codecs=vp8,opus", "video/webm"]
      : ["video/webm;codecs=vp8,opus", "video/webm;codecs=h264,opus", "video/webm"];
    return list.find((m) => MediaRecorder.isTypeSupported(m)) || "";
  }
  function makeOutput(kind) {
    const o = { kind, on: false, rec: null, ws: null, t0: 0, state: "idle" };
    o.start = () => new Promise((resolve) => {
      actx.resume();
      const mime = pickMime(kind);
      const media = new MediaStream([programStream.getVideoTracks()[0], dest.stream.getAudioTracks()[0]]);
      const ws = new WebSocket(`ws://${location.host}/ws/output?t=${encodeURIComponent(T)}`);
      ws.binaryType = "arraybuffer"; o.ws = ws;
      ws.onopen = () => {
        ws.send(JSON.stringify({ type: "start", kind, mime }));
        const kbps = Number(settings.video_kbps || 4500);
        o.rec = new MediaRecorder(media, { mimeType: mime, videoBitsPerSecond: kind === "record" ? kbps * 1500 : Math.max(8000, kbps * 2) * 1000, audioBitsPerSecond: 192000 });
        o.rec.ondataavailable = async (e) => { if (e.data.size && ws.readyState === 1) ws.send(await e.data.arrayBuffer()); };
        o.rec.onstop = () => setTimeout(() => { if (ws.readyState === 1) ws.send(JSON.stringify({ type: "stop" })); }, 300);
        o.rec.start(500); o.on = true; o.t0 = Date.now(); resolve(true); updateButtons();
      };
      ws.onmessage = (e) => { const m = JSON.parse(e.data); if (m.type === "status") onStatus(o, m); };
      ws.onerror = () => { toast("Lost contact with the streaming engine.", true); };
      ws.onclose = () => { if (o.on) { o.on = false; updateButtons(); } };
      setTimeout(() => resolve(false), 5000);
    });
    o.stop = () => { if (o.rec && o.rec.state !== "inactive") o.rec.stop(); o.on = false; updateButtons(); setTimeout(() => o.ws && o.ws.close(), 25000); };
    return o;
  }
  const live = makeOutput("stream"), rec = makeOutput("record");
  function onStatus(o, m) {
    const el = $(o.kind === "stream" ? "out-stream" : "out-record"), txt = $(o.kind === "stream" ? "out-stream-text" : "out-record-text");
    if (m.state === "starting") {
      txt.textContent = o.kind === "stream" ? "Connecting to " + (m.destinations || []).map((d) => ({ youtube: "YouTube", facebook: "Facebook", custom: "your RTMP server" }[d])).join(", ") + "…" : "Saving to " + (m.file || "").split("/").pop();
      o.dest = m.destinations; o.file = m.file;
    } else if (m.state === "running") {
      el.className = "out ok";
      txt.textContent = o.kind === "stream"
        ? `Live on ${(o.dest || []).map((d) => ({ youtube: "YouTube", facebook: "Facebook", custom: "RTMP" }[d])).join(" + ")} · ${m.fps ? m.fps.toFixed(0) + " fps · " : ""}${m.bitrate || ""}`
        : `${(o.file || "").split("/").pop()} · ${m.size || ""}`;
    } else if (m.state === "warning") {
      el.className = "out bad"; txt.textContent = m.message; console.warn(m.message);
    } else if (m.state === "error") {
      el.className = "out bad"; txt.textContent = m.message; toast(m.message, true); o.stop();
    } else if (m.state === "stopped") {
      el.className = "out";
      if (o.kind === "record") { txt.textContent = m.file ? "Saved " + m.file.split("/").pop() : "Not recording"; if (m.file && m.code === 0) toast("Recording saved: " + m.file.split("/").pop()); }
      else txt.textContent = m.code === 0 ? "Not live" : "Stopped: " + (m.message || "");
      if (m.code !== 0 && m.message) toast((o.kind === "stream" ? "Livestream stopped: " : "Recording stopped: ") + m.message, true);
      o.on = false; updateButtons();
      if (o.ws) o.ws.close();
    }
  }
  function updateButtons() {
    $("btn-live").textContent = live.on ? "End livestream" : "Go live";
    $("btn-record").textContent = rec.on ? "Stop recording" : "Record";
    $("btn-record").classList.toggle("btn-live", rec.on);
    $("live-pill").classList.toggle("hidden", !live.on); $("rec-pill").classList.toggle("hidden", !rec.on);
  }
  setInterval(() => {
    if (live.on) $("live-time").textContent = fmt((Date.now() - live.t0) / 1000);
    if (rec.on) $("rec-time").textContent = fmt((Date.now() - rec.t0) / 1000);
  }, 500);
  const destNames = () => {
    const d = settings.destinations || {}, out = [];
    if (d.youtube?.enabled && d.youtube.key) out.push("YouTube");
    if (d.facebook?.enabled && d.facebook.key) out.push("Facebook");
    if (d.custom?.enabled && d.custom.url) out.push("your RTMP server");
    return out;
  };
  $("btn-live").onclick = async () => {
    if (live.on) {
      if (await confirmBox("End the livestream?", "Viewers will see the stream end.", "End livestream")) live.stop();
      return;
    }
    const names = destNames();
    if (!names.length) { toast("Add a stream key for YouTube, Facebook or another server in Settings first.", true); openSettings(); return; }
    if (!programId) toast("Nothing is on Program yet. Viewers will see black until you cut to a camera.");
    if (await confirmBox("Go live?", `ShepherdStream will start streaming the Program picture to ${names.join(" and ")}.`, "Go live")) live.start();
  };
  $("btn-record").onclick = () => (rec.on ? rec.stop() : rec.start());
  $("btn-folder").onclick = () => api("/api/open-recordings", { method: "POST" });
  window.addEventListener("beforeunload", (e) => { if (live.on || rec.on) { e.preventDefault(); e.returnValue = ""; } });

  // ---------------------------------------------------------------- ShepherdPresents link and pictures over the camera
  const pres = {
    linked: null, last: 0, ackAt: 0, lyrics: null, lyricsShown: null, lower: null, lowerShown: null,
    allowLyrics: localStorage.getItem("ss-pres-lyrics") !== "0", allow: localStorage.getItem("ss-pres-allow") !== "0",
  };
  $("pres-lyrics").checked = pres.allowLyrics; $("pres-allow").checked = pres.allow;
  $("pres-lyrics").onchange = (e) => { pres.allowLyrics = e.target.checked; localStorage.setItem("ss-pres-lyrics", e.target.checked ? "1" : "0"); ack(true); };
  $("pres-allow").onchange = (e) => {
    pres.allow = e.target.checked; localStorage.setItem("ss-pres-allow", e.target.checked ? "1" : "0");
    if (!pres.allow && full && full.by === "presents") hideFull();
    ack(true);
  };
  const media = [];            // {id, name, kind: image|video, url, loop, from: presents|computer}
  let mediaSel = null, full = null;
  const mediaById = (id) => media.find((m) => m.id === id);

  // Built-in ShepherdPresents backgrounds and loops come from this computer; church uploads from their web link.
  function mediaUrl(m) {
    const ref = m.ref || "";
    const sys = ref.match(/^sys:(backgrounds|loops)\/(.+)$/);
    if (sys) return `/presents-assets/${sys[1]}/${encodeURIComponent(sys[2])}`;
    return /^https:\/\//.test(m.url || "") ? m.url : null;
  }
  function onPresents(p) {
    const isNew = !pres.linked || pres.linked.id !== p.from;
    pres.linked = { id: p.from, name: p.name || "ShepherdPresents" }; pres.last = Date.now();
    if (p.library) setLibrary(p.library);
    if ("lyrics" in p) pres.lyrics = p.lyrics && p.lyrics.text ? p.lyrics : null;
    if ("lower" in p) setPresLower(p.lower);
    if ("full" in p && pres.allow) {
      const f = p.full;
      if (!f) { if (full && full.by === "presents") hideFull(); }
      else {
        const url = mediaUrl(f);
        const key = f.id || f.ref || url;
        if (url && !(full && full.on && full.key === key)) showFull({ id: key, name: f.name || "Picture", kind: f.kind === "video" ? "video" : "image", url, fit: f.fit, loop: /^sys:loops\//.test(f.ref || "") }, "presents");
      }
    }
    renderPres(); ack(isNew);
  }
  function ack(force) {
    if (!pres.linked || (!force && Date.now() - pres.ackAt < 8000)) return;
    pres.ackAt = Date.now();
    send("presents-ack", { to: pres.linked.id, lyrics: pres.allowLyrics, allow: pres.allow, full: full && full.on ? full.name : null, live: !!live.on });
  }
  function setPresLower(l) {
    if (!l || (!l.line1 && !l.line2 && !l.ref && !l.url)) { pres.lower = null; renderPres(); return; }
    const out = { line1: l.line1 || "", line2: l.line2 || "", key: JSON.stringify(l) };
    if (pres.lower && pres.lower.key === out.key) return;
    const url = l.ref || l.url ? mediaUrl(l) : null;
    if (url) {
      const img = new Image(); img.crossOrigin = "anonymous";
      img.onload = () => { out.img = img; pres.lower = out; renderPres(); };
      img.onerror = () => { pres.lower = out.line1 || out.line2 ? out : null; renderPres(); };
      img.src = url;
    } else pres.lower = out;
  }
  function setLibrary(list) {
    const keep = media.filter((m) => m.from !== "presents");
    media.length = 0;
    for (const m of list.slice(0, 200)) {
      const url = mediaUrl(m);
      if (url && (m.kind === "image" || m.kind === "video")) media.push({ id: m.id || m.ref, name: m.name || "Picture", kind: m.kind, url, poster: m.poster ? mediaUrl({ ref: m.poster }) : null, loop: /^sys:loops\//.test(m.ref || ""), from: "presents" });
    }
    media.push(...keep);
    renderMedia();
  }
  function renderPres() {
    const linked = pres.linked && Date.now() - pres.last < 30000;
    $("pres-panel").classList.toggle("linked", !!linked);
    $("pres-status").innerHTML = linked
      ? `Linked to <b></b>`
      : `Not linked. In ShepherdPresents, click <b>Stream</b> and type this studio's phone code (<b>${pretty(code)}</b>).`;
    if (linked) $("pres-status").querySelector("b").textContent = pres.linked.name;
    const now = [];
    if (linked && pres.lyrics && pres.allowLyrics && pres.allow && !pres.lower && !overlay.lower) now.push(pres.lyrics.kind === "scripture" ? "Bible verse" : "Lyrics");
    if (linked && pres.lower && pres.allow) now.push("Lower third: " + (pres.lower.line1 || "graphic"));
    if (full && full.on) now.push((full.kind === "video" ? "Video: " : "Picture: ") + full.name);
    $("pres-now").textContent = now.length ? "On the stream now: " + now.join(" · ") : "";
  }
  setInterval(() => {
    if (pres.linked && Date.now() - pres.last > 30000) { pres.lyrics = null; pres.lower = null; pres.linked = null; if (full && full.by === "presents") hideFull(); renderPres(); setLibrary([]); }
  }, 5000);

  function renderMedia() {
    const g = $("media-grid"); g.innerHTML = "";
    for (const m of media) {
      const b = document.createElement("button");
      b.className = "media-tile" + (m.id === mediaSel ? " sel" : "") + (full && full.on && full.key === m.id ? " on" : "");
      b.title = m.name;
      b.innerHTML = `<div class="thumb"></div><span></span>`;
      const th = b.querySelector(".thumb"), poster = m.kind === "image" ? m.url : m.poster;
      if (poster) th.style.backgroundImage = `url("${poster.replace(/"/g, "%22")}")`;
      if (m.kind === "video") th.innerHTML = "<i>▶</i>";
      b.querySelector("span").textContent = m.name;
      b.onclick = () => { mediaSel = m.id; renderMedia(); };
      b.ondblclick = () => showFull(m, "studio");
      g.appendChild(b);
    }
    $("media-hint").classList.toggle("hidden", media.some((m) => m.from === "presents"));
    $("btn-full").disabled = !mediaSel; $("btn-full-clear").disabled = !(full && full.on);
  }
  $("btn-full").onclick = () => { const m = mediaById(mediaSel); if (m) showFull(m, "studio"); };
  $("btn-full-clear").onclick = () => hideFull();
  $("btn-media-add").onclick = () => $("media-file").click();
  $("media-file").onchange = (e) => {
    for (const f of e.target.files) {
      const kind = f.type.startsWith("video/") ? "video" : f.type.startsWith("image/") ? "image" : null;
      if (!kind) continue;
      const m = { id: "local-" + Math.random().toString(36).slice(2), name: f.name.replace(/\.[^.]+$/, ""), kind, url: URL.createObjectURL(f), from: "computer" };
      media.push(m); mediaSel = m.id;
    }
    e.target.value = ""; renderMedia();
  };

  // Show a picture or video over everything (cameras included); videos bring their sound into the mix.
  function showFull(m, by) {
    if (!m) return;
    const old = full;
    const el = m.kind === "video" ? document.createElement("video") : new Image();
    el.crossOrigin = "anonymous";
    const f = { key: m.id, name: m.name, kind: m.kind, el, on: true, by, fit: m.fit === "contain" ? "contain" : "cover", ready: false, gain: null };
    if (m.kind === "video") {
      el.playsInline = true; el.loop = !!m.loop; el.preload = "auto";
      el.onended = () => { if (full === f) hideFull(); };
      el.oncanplay = () => {
        if (f.ready) return; f.ready = true;
        if (!m.loop) {
          try { const src = actx.createMediaElementSource(el); f.gain = actx.createGain(); src.connect(f.gain); f.gain.connect(master); } catch (e) { el.muted = true; }
        } else el.muted = true;
        actx.resume(); el.play().catch(() => { el.muted = true; el.play().catch(() => {}); });
      };
      el.onerror = () => { toast(`Couldn't play ${m.name}.`, true); if (full === f) hideFull(); };
    } else {
      el.onload = () => { f.ready = true; };
      el.onerror = () => { toast(`Couldn't open ${m.name}.`, true); if (full === f) hideFull(); };
    }
    el.src = m.url;
    if (old && old.on) retire(old);
    full = f; overlay.fullT = 0;
    renderMedia(); renderPres(); ack(true);
  }
  let leaving = null;
  function retire(f) {
    f.on = false; leaving = f;
    setTimeout(() => { if (f.kind === "video") { try { f.el.pause(); f.el.removeAttribute("src"); f.el.load(); } catch (e) {} } if (f.gain) f.gain.disconnect(); if (leaving === f) leaving = null; }, 700);
  }
  function hideFull() { if (full) { full.on = false; } renderMedia(); renderPres(); ack(true); }
  function drawMediaEl(ctx, f, alpha) {
    const el = f.el, w = el.videoWidth || el.naturalWidth, h = el.videoHeight || el.naturalHeight;
    if (!w || !h || !f.ready) return false;
    const sc = f.fit === "contain" ? Math.min(W / w, H / h) : Math.max(W / w, H / h), dw = w * sc, dh = h * sc;
    ctx.globalAlpha = alpha;
    if (f.fit === "contain") { ctx.fillStyle = "#000"; ctx.fillRect(0, 0, W, H); }
    try { ctx.drawImage(el, (W - dw) / 2, (H - dh) / 2, dw, dh); } catch (e) {}
    ctx.globalAlpha = 1; return true;
  }
  function drawFull(ctx, dt) {
    const target = full && full.on && full.ready ? 1 : 0;
    overlay.fullT = Math.max(0, Math.min(1, overlay.fullT + (target ? dt : -dt) / 500));
    if (full && full.gain) full.gain.gain.value = overlay.fullT;
    if (leaving && full && full.on) drawMediaEl(ctx, leaving, 1);
    if (overlay.fullT > 0 && full) drawMediaEl(ctx, full, ease(overlay.fullT));
    if (full && !full.on && overlay.fullT === 0) { retire(full); full = null; renderMedia(); }
  }

  // ---------------------------------------------------------------- keyboard
  document.addEventListener("keydown", (e) => {
    if (e.target.matches("input, select, textarea") || document.querySelector("dialog[open]")) return;
    if (/^[1-9]$/.test(e.key)) { const s = sources[Number(e.key) - 1]; if (s) setPreview(s.id); }
    else if (e.key === " ") { e.preventDefault(); take(0); }
    else if (e.key === "Enter") { e.preventDefault(); take(Number($("fade-ms").value)); }
    else if (e.key.toLowerCase() === "l") toggleLower();
    else if (e.key.toLowerCase() === "p") { if (full && full.on) hideFull(); else if (mediaSel) showFull(mediaById(mediaSel), "studio"); }
  });

  // ---------------------------------------------------------------- start
  loadSettings().then(() => { joinChannel(); renderSources(); updateButtons(); });
  window.__ss = { sources, take, setPreview, live, rec, byId, pres, media, get full() { return full; }, get code() { return code; }, get programId() { return programId; } };
})();
