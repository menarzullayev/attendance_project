"""Live stream viewer — serves GStreamer hlssink2 HLS files via FastAPI.

Browser hits /stream → HTML page with HLS.js.
HLS.js fetches /hls/live.m3u8 and /hls/seg*.ts — served from STREAM_HLS_DIR.
No extra ports needed; everything goes through the app port (8000/8001).
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse, Response

from config.settings import get_settings

router = APIRouter()

_NOT_ENABLED = """
<!DOCTYPE html><html><head><meta charset="utf-8">
<style>body{font-family:sans-serif;display:flex;align-items:center;justify-content:center;
height:100vh;margin:0;background:#111;color:#aaa}</style></head>
<body><p>Stream yoqilmagan.<br>
<code>--stream</code> argumenti bilan ishga tushiring.</p></body></html>
"""

_PAGE = """<!DOCTYPE html>
<html lang="uz">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Sammu Live — __INSTANCE__</title>
  <script src="https://cdn.jsdelivr.net/npm/hls.js@1.5.17/dist/hls.min.js"></script>
  <style>
    *{margin:0;padding:0;box-sizing:border-box}
    body{background:#111;display:flex;flex-direction:column;height:100vh;font-family:sans-serif}
    header{background:#1a1a2e;color:#ccc;padding:8px 16px;font-size:13px;
           display:flex;align-items:center;gap:12px}
    header span{font-weight:600;color:#fff}
    #dot{width:8px;height:8px;border-radius:50%;background:#555}
    #dot.live{background:#0f0;box-shadow:0 0 6px #0f0}
    video{flex:1;width:100%;object-fit:contain;background:#000}
    #msg{position:absolute;top:44px;left:16px;color:#f90;font-size:12px}
  </style>
</head>
<body>
  <header>
    <div id="dot"></div>
    <span>Sammu Attendance</span>
    instance: __INSTANCE__
  </header>
  <div id="msg">Ulanmoqda...</div>
  <video id="v" autoplay muted playsinline controls></video>
  <script>
    var v = document.getElementById('v');
    var msg = document.getElementById('msg');
    var dot = document.getElementById('dot');
    var src = '/api/v1/hls/live.m3u8';

    function connect() {
      if (!Hls.isSupported() && v.canPlayType('application/vnd.apple.mpegurl')) {
        v.src = src; v.play(); msg.textContent = ''; return;
      }
      if (!Hls.isSupported()) { msg.textContent = 'HLS qollab-quvvatlanmaydi'; return; }

      var hls = new Hls({ lowLatencyMode: true, liveSyncDurationCount: 2 });
      hls.loadSource(src);
      hls.attachMedia(v);
      hls.on(Hls.Events.MANIFEST_PARSED, function() {
        v.play();
        msg.textContent = '';
        dot.classList.add('live');
      });
      hls.on(Hls.Events.ERROR, function(e, d) {
        if (d.fatal) {
          dot.classList.remove('live');
          msg.textContent = 'Stream yoq — 3s dan keyin qayta urinadi...';
          hls.destroy();
          setTimeout(connect, 3000);
        }
      });
    }
    connect();
  </script>
</body>
</html>"""


@router.get("/stream", response_class=HTMLResponse, include_in_schema=False)
async def stream_page() -> HTMLResponse:
    settings = get_settings()
    if not settings.STREAM_ENABLED:
        return HTMLResponse(_NOT_ENABLED, status_code=503)
    html = _PAGE.replace("__INSTANCE__", settings.INSTANCE_NAME)
    return HTMLResponse(html)


@router.get("/hls/{filename}", include_in_schema=False)
async def hls_file(filename: str) -> Response:
    settings = get_settings()
    if not settings.STREAM_ENABLED:
        raise HTTPException(status_code=503, detail="Stream not enabled")

    hls_root = Path(settings.STREAM_HLS_DIR).resolve()  # noqa: ASYNC240  (fast local fs)
    target = (hls_root / filename).resolve()

    # Path traversal guard
    if not target.is_relative_to(hls_root):
        raise HTTPException(status_code=403, detail="Forbidden")
    if not target.exists():
        raise HTTPException(status_code=404, detail="Segment not ready")

    media_type = (
        "application/vnd.apple.mpegurl" if filename.endswith(".m3u8") else "video/mp2t"
    )
    return Response(
        content=target.read_bytes(),
        media_type=media_type,
        headers={"Cache-Control": "no-cache"},
    )
