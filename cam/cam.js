/* ShepherdStream Camera: sends this phone's camera to a ShepherdStream studio over WebRTC.
   The studio and phone find each other through a Supabase Realtime channel named after the studio code;
   the video itself goes directly from phone to studio over the local network. */
(() => {
  const C = window.SS_CONFIG;
  const $ = (id) => document.getElementById(id);
  const sb = supabase.createClient(C.supabaseUrl, C.supabaseKey, { auth: { persistSession: false } });
  const id = sessionStorage.getItem("ss-cam-id") || (crypto.randomUUID ? crypto.randomUUID() : String(Math.random()).slice(2));
  sessionStorage.setItem("ss-cam-id", id);

  let channel = null, pc = null, stream = null, code = "", name = "", wakeLock = null, retry = null, opts = {};

  // ---------- join screen
  const params = new URLSearchParams(location.search);
  $("code").value = (params.get("s") || localStorage.getItem("ss-code") || "").toUpperCase();
  $("name").value = localStorage.getItem("ss-name") || "";
  $("facing").value = localStorage.getItem("ss-facing") || "environment";
  $("quality").value = localStorage.getItem("ss-quality") || "1080";
  $("mic").checked = localStorage.getItem("ss-mic") === "1";
  const standalone = matchMedia("(display-mode: standalone)").matches || navigator.standalone;
  if (!standalone) {
    const ios = /iphone|ipad|ipod/i.test(navigator.userAgent);
    $("install-tip").textContent = ios
      ? "Tip: tap the Share button, then Add to Home Screen, to keep ShepherdStream Camera on your phone."
      : "Tip: use your browser's menu and choose Install app or Add to Home screen to keep ShepherdStream Camera on your phone.";
  }
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});

  $("join-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    code = $("code").value.trim().toUpperCase().replace(/[^A-Z0-9]/g, "");
    name = $("name").value.trim() || "Phone camera";
    if (code.length < 6) { $("join-err").textContent = "Type the code shown in ShepherdStream on the computer."; return; }
    opts = { facing: $("facing").value, quality: $("quality").value, mic: $("mic").checked };
    localStorage.setItem("ss-code", code); localStorage.setItem("ss-name", name);
    localStorage.setItem("ss-facing", opts.facing); localStorage.setItem("ss-quality", opts.quality); localStorage.setItem("ss-mic", opts.mic ? "1" : "0");
    $("go").disabled = true; $("join-err").textContent = "";
    try {
      await startCamera();
    } catch (err) {
      $("go").disabled = false;
      $("join-err").textContent = err && err.name === "NotAllowedError"
        ? "Camera permission was blocked. Allow the camera for this site in your browser settings, then try again."
        : "Couldn't open the camera: " + (err.message || err);
      return;
    }
    $("join").classList.add("hidden"); $("cam").classList.remove("hidden");
    $("label").textContent = name;
    keepAwake();
    connect();
  });

  // ---------- camera
  function constraints() {
    const h = Number(opts.quality), w = h === 1080 ? 1920 : 1280;
    return {
      video: { facingMode: { ideal: opts.facing }, width: { ideal: w }, height: { ideal: h }, frameRate: { ideal: 30, max: 30 } },
      audio: opts.mic ? { echoCancellation: false, noiseSuppression: false, autoGainControl: false } : false,
    };
  }
  async function startCamera() {
    if (stream) stream.getTracks().forEach((t) => t.stop());
    stream = await navigator.mediaDevices.getUserMedia(constraints());
    $("preview").srcObject = stream;
    $("preview").style.transform = opts.facing === "user" ? "scaleX(-1)" : "";
    setupLensControls();
  }
  function setupLensControls() {
    const track = stream.getVideoTracks()[0];
    const caps = track.getCapabilities ? track.getCapabilities() : {};
    $("torch").classList.toggle("hidden", !caps.torch);
    if (caps.zoom && caps.zoom.max > caps.zoom.min) {
      const z = $("zoom"); z.classList.remove("hidden");
      z.min = caps.zoom.min; z.max = Math.min(caps.zoom.max, 10); z.step = caps.zoom.step || 0.1;
      z.value = (track.getSettings().zoom || caps.zoom.min);
    } else $("zoom").classList.add("hidden");
  }
  $("zoom").addEventListener("input", (e) => {
    const t = stream && stream.getVideoTracks()[0];
    if (t) t.applyConstraints({ advanced: [{ zoom: Number(e.target.value) }] }).catch(() => {});
  });
  let torchOn = false;
  $("torch").addEventListener("click", () => {
    const t = stream && stream.getVideoTracks()[0]; torchOn = !torchOn;
    if (t) t.applyConstraints({ advanced: [{ torch: torchOn }] }).catch(() => {});
  });
  $("flip").addEventListener("click", async () => {
    opts.facing = opts.facing === "user" ? "environment" : "user";
    localStorage.setItem("ss-facing", opts.facing);
    try {
      const old = stream;
      const ns = await navigator.mediaDevices.getUserMedia({ video: constraints().video, audio: false });
      const vt = ns.getVideoTracks()[0];
      if (pc) { const s = pc.getSenders().find((x) => x.track && x.track.kind === "video"); if (s) await s.replaceTrack(vt); }
      old.getVideoTracks().forEach((t) => { old.removeTrack(t); t.stop(); });
      old.addTrack(vt); stream = old;
      $("preview").srcObject = stream;
      $("preview").style.transform = opts.facing === "user" ? "scaleX(-1)" : "";
      setupLensControls();
    } catch (e) { status("Couldn't switch lens", "bad"); }
  });
  $("leave").addEventListener("click", () => {
    send("bye", { from: id });
    teardown(); if (channel) sb.removeChannel(channel); channel = null;
    if (stream) stream.getTracks().forEach((t) => t.stop());
    location.href = location.pathname;
  });

  async function keepAwake() {
    try { if ("wakeLock" in navigator) wakeLock = await navigator.wakeLock.request("screen"); } catch (e) {}
  }
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible" && stream) keepAwake(); });

  // ---------- connection
  function status(text, cls) { const s = $("status"); s.textContent = text; s.className = "pill " + (cls || ""); }
  function send(event, payload) { if (channel) channel.send({ type: "broadcast", event, payload }); }

  function connect() {
    status("Finding the studio…");
    channel = sb.channel("studio:" + code, { config: { broadcast: { self: false, ack: false } } });
    channel
      .on("broadcast", { event: "welcome" }, ({ payload }) => { if (payload.to === id) negotiate(); })
      .on("broadcast", { event: "studio-hello" }, () => join())
      .on("broadcast", { event: "answer" }, async ({ payload }) => {
        if (payload.to !== id || !pc) return;
        try { await pc.setRemoteDescription({ type: "answer", sdp: payload.sdp }); } catch (e) { console.warn(e); }
      })
      .on("broadcast", { event: "tally" }, ({ payload }) => {
        const onProgram = (payload.program || []).includes(id), onPreview = (payload.preview || []).includes(id);
        $("tally").className = "tally " + (onProgram ? "program" : onPreview ? "preview" : "");
        $("onair").classList.toggle("hidden", !onProgram);
      })
      .on("broadcast", { event: "kick" }, ({ payload }) => { if (payload.to === id) { teardown(); status("Removed by the studio", "bad"); } })
      .subscribe((s) => {
        if (s === "SUBSCRIBED") join();
        else if (s === "CHANNEL_ERROR" || s === "TIMED_OUT") status("No internet connection", "bad");
      });
  }

  function join() {
    send("join", { id, name, mic: !!opts.mic });
    clearTimeout(retry);
    retry = setTimeout(() => { if (!pc || pc.connectionState !== "connected") { status("Waiting for the studio… Is ShepherdStream open?"); join(); } }, 5000);
  }

  function teardown() { if (pc) { try { pc.close(); } catch (e) {} } pc = null; }

  async function negotiate() {
    teardown();
    status("Connecting to the studio…");
    pc = new RTCPeerConnection({ iceServers: C.iceServers });
    stream.getTracks().forEach((t) => pc.addTrack(t, stream));
    // Phones encode H.264 in hardware; prefer it.
    try {
      const tr = pc.getTransceivers().find((t) => t.sender.track && t.sender.track.kind === "video");
      const codecs = RTCRtpSender.getCapabilities("video").codecs;
      const h264 = codecs.filter((c) => /h264/i.test(c.mimeType)), rest = codecs.filter((c) => !/h264/i.test(c.mimeType));
      if (tr && tr.setCodecPreferences && h264.length) tr.setCodecPreferences([...h264, ...rest]);
    } catch (e) {}
    pc.onconnectionstatechange = async () => {
      const s = pc && pc.connectionState;
      if (s === "connected") {
        status("Connected to studio", "ok"); clearTimeout(retry);
        const sender = pc.getSenders().find((x) => x.track && x.track.kind === "video");
        if (sender) {
          const p = sender.getParameters(); p.encodings = p.encodings && p.encodings.length ? p.encodings : [{}];
          p.encodings[0].maxBitrate = opts.quality === "1080" ? 8000000 : 4000000; p.encodings[0].maxFramerate = 30;
          p.degradationPreference = "maintain-framerate";
          sender.setParameters(p).catch(() => {});
        }
      } else if (s === "failed" || s === "disconnected") {
        status("Lost the studio. Reconnecting…", "bad");
        setTimeout(() => { if (pc && pc.connectionState !== "connected") join(); }, 2000);
      }
    };
    const offer = await pc.createOffer();
    await pc.setLocalDescription(offer);
    await new Promise((res) => {
      if (pc.iceGatheringState === "complete") return res();
      const t = setTimeout(res, 2500);
      pc.addEventListener("icegatheringstatechange", () => { if (pc && pc.iceGatheringState === "complete") { clearTimeout(t); res(); } });
    });
    send("offer", { from: id, name, sdp: pc.localDescription.sdp });
  }
})();
