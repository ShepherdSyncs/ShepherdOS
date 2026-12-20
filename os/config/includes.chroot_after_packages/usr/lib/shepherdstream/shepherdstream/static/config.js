// ShepherdStream connection service (Supabase Realtime: used only so phones and the studio can find each other)
window.SS_CONFIG = {
  supabaseUrl: "https://cxerdjxnevhsxwjhtdoj.supabase.co",
  supabaseKey: "sb_publishable_MgGGZAH9Kh93eGlukuQV8g_edGysqZU",
  iceServers: [{ urls: ["stun:stun.l.google.com:19302", "stun:stun1.l.google.com:19302"] }],
};
window.SS_CONFIG.camUrl = "https://cam.shepherdsyncs.com";
