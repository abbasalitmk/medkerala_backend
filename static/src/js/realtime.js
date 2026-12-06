(function () {
  function connectDashboardWs(portal) {
    const statusEl = document.getElementById("ws-status-dot");
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const url = `${proto}//${window.location.host}/ws/v1/dashboard/${portal}/`;
    let attempt = 0;

    function open() {
      const ws = new WebSocket(url);
      let pingTimer = null;

      ws.onopen = function () {
        attempt = 0;
        if (statusEl) {
          statusEl.classList.remove("bg-amber-400", "bg-red-500");
          statusEl.classList.add("bg-emerald-500");
          statusEl.title = "Realtime connected";
        }
        pingTimer = setInterval(function () {
          if (ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ type: "ping" }));
          }
        }, 25000);
      };

      ws.onmessage = function (evt) {
        try {
          const msg = JSON.parse(evt.data);
          if (msg.type === "pong") return;
          window.dispatchEvent(new CustomEvent("mk:ws", { detail: msg }));
          if (msg.type === "emergency.alert.new") {
            if (localStorage.getItem("mk_sound_alerts") === "1") {
              try {
                const ctx = new (window.AudioContext || window.webkitAudioContext)();
                const osc = ctx.createOscillator();
                osc.type = "sine";
                osc.frequency.value = 880;
                osc.connect(ctx.destination);
                osc.start();
                osc.stop(ctx.currentTime + 0.35);
              } catch (_) {}
            }
          }
        } catch (_) {}
      };

      ws.onclose = function (evt) {
        if (pingTimer) clearInterval(pingTimer);
        if (statusEl) {
          statusEl.classList.remove("bg-emerald-500");
          statusEl.classList.add("bg-amber-400");
          statusEl.title = "Reconnecting...";
        }
        if ([4401, 4403, 4404].includes(evt.code)) return;
        const delay = Math.min(1000 * Math.pow(2, attempt), 30000);
        attempt += 1;
        setTimeout(open, delay);
      };
    }

    open();
  }

  window.MedKeralaWS = { connect: connectDashboardWs };
})();
