"""
쌍곰 대시보드 로컬 서버 v2
http://127.0.0.1:8765/

엔드포인트:
  GET  /                    → dashboard_v9.html
  GET  /api/status          → 서버 상태 + 데이터 생성 시각
  GET  /api/dashboard-data  → dashboard_data.json 전체
  POST /api/refresh         → generate_dashboard_v9.py 실행 (재수집)
  GET  /api/refresh-status  → 마지막 refresh 결과

실행: python -X utf8 dashboard_server.py
"""
from __future__ import annotations
import json, os, subprocess, sys, threading, traceback
from datetime import datetime
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

BASE_DIR      = Path(__file__).resolve().parent
HOST          = "127.0.0.1"
PORT          = 8765
DATA_FILE     = BASE_DIR / "dashboard_data.json"
HTML_FILE     = BASE_DIR / "dashboard_v9.html"
GEN_SCRIPT    = BASE_DIR / "generate_dashboard_v9.py"
ARCH_SCRIPT   = BASE_DIR / "collect_archpms.py"
CRM_FILE      = BASE_DIR / "crm_data.json"
BUILDERS_FILE = BASE_DIR / "builders_manual.json"

_lock  = threading.Lock()
_state = {"running": False, "last_success": None, "last_error": None, "last_output": ""}


def _json(handler, payload: dict, status: int = 200) -> None:
    body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Access-Control-Allow-Origin", "*")
    handler.end_headers()
    handler.wfile.write(body)


def _run_pipeline() -> dict:
    cmd = [sys.executable, "-X", "utf8", str(GEN_SCRIPT)]
    proc = subprocess.run(cmd, cwd=str(BASE_DIR),
                          capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    output = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
    if proc.returncode != 0:
        raise RuntimeError(output.strip() or f"Exit code {proc.returncode}")
    return {"ok": True, "output": output.strip()}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(BASE_DIR), **kw)

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self) -> None:
        path = urlparse(self.path).path

        # API 라우트
        if path == "/api/status":
            info: dict = {"server": "쌍곰 대시보드 v7", "ok": True}
            if DATA_FILE.exists():
                try:
                    d = json.loads(DATA_FILE.read_text(encoding="utf-8"))
                    info["generated_at"] = d.get("meta", {}).get("generated_at")
                    info["total_count"]  = d.get("meta", {}).get("total_count")
                except: pass
            info["html_exists"] = HTML_FILE.exists()
            info["refresh"] = _state
            return _json(self, info)

        if path == "/api/dashboard-data":
            if not DATA_FILE.exists():
                return _json(self, {"ok": False, "error": "dashboard_data.json 없음"}, 404)
            try:
                payload = json.loads(DATA_FILE.read_text(encoding="utf-8"))
                return _json(self, {"ok": True, "data": payload, "refresh": _state})
            except Exception as e:
                return _json(self, {"ok": False, "error": str(e)}, 500)

        if path == "/api/refresh-status":
            return _json(self, {"ok": True, "refresh": _state})

        # 대시보드 HTML 서빙
        if path in ("/", "/dashboard", "/dashboard_v9.html", "/dashboard_v8.html", "/dashboard_v7.html"):
            if not HTML_FILE.exists():
                body = b"dashboard_v9.html not found. Run: python -X utf8 generate_dashboard_v9.py"
                self.send_response(404)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.path = "/dashboard_v9.html"

        return super().do_GET()

    def _read_body(self) -> bytes:
        length = int(self.headers.get("Content-Length", 0))
        return self.rfile.read(length) if length > 0 else b""

    def do_POST(self) -> None:
        path = urlparse(self.path).path

        # ── 데이터 갱신 (전체 파이프라인) ──
        if path == "/api/refresh":
            with _lock:
                if _state["running"]:
                    return _json(self, {"ok": False, "error": "이미 실행 중", "refresh": _state}, 409)
                _state["running"] = True
                _state["last_error"] = None
                _state["last_output"] = ""
            try:
                result = _run_pipeline()
                _state["last_success"] = datetime.now().isoformat(timespec="seconds")
                _state["last_output"]  = result["output"]
                return _json(self, {"ok": True, "message": "완료", "output": result["output"]})
            except Exception as e:
                _state["last_error"]  = str(e)
                _state["last_output"] = traceback.format_exc()
                return _json(self, {"ok": False, "error": str(e)}, 500)
            finally:
                _state["running"] = False

        # ── 건축인허가 단독 수집 ──
        if path == "/api/refresh-arch":
            if not ARCH_SCRIPT.exists():
                return _json(self, {"ok": False, "error": "collect_archpms.py 없음"}, 404)
            with _lock:
                if _state["running"]:
                    return _json(self, {"ok": False, "error": "이미 실행 중"}, 409)
                _state["running"] = True
            try:
                cmd = [sys.executable, "-X", "utf8", str(ARCH_SCRIPT)]
                proc = subprocess.run(cmd, cwd=str(BASE_DIR), capture_output=True,
                                      text=True, encoding="utf-8", errors="replace")
                out = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
                if proc.returncode != 0:
                    return _json(self, {"ok": False, "error": out.strip()}, 500)
                return _json(self, {"ok": True, "output": out.strip()})
            except Exception as e:
                return _json(self, {"ok": False, "error": str(e)}, 500)
            finally:
                _state["running"] = False

        # ── CRM 저장 ──
        if path == "/api/save-crm":
            try:
                body = self._read_body()
                data = json.loads(body.decode("utf-8"))
                # _comment, _stages, _example 키 제거하지 않고 그대로 병합
                existing = {}
                if CRM_FILE.exists():
                    existing = json.loads(CRM_FILE.read_text(encoding="utf-8"))
                existing.update(data)
                CRM_FILE.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
                return _json(self, {"ok": True, "saved": list(data.keys())})
            except Exception as e:
                return _json(self, {"ok": False, "error": str(e)}, 400)

        # ── 시공업체 저장 ──
        if path == "/api/save-builders":
            try:
                body = self._read_body()
                data = json.loads(body.decode("utf-8"))
                BUILDERS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
                return _json(self, {"ok": True})
            except Exception as e:
                return _json(self, {"ok": False, "error": str(e)}, 400)

        return _json(self, {"ok": False, "error": "not found"}, 404)

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()

    def log_message(self, fmt: str, *args) -> None:
        sys.stdout.write(f"[server] {fmt % args}\n")


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"쌍곰 대시보드 서버 실행 중: http://{HOST}:{PORT}/")
    print(f"  대시보드: http://{HOST}:{PORT}/dashboard")
    print(f"  데이터 갱신: POST http://{HOST}:{PORT}/api/refresh")
    print("  중지: Ctrl+C\n")
    if not HTML_FILE.exists():
        print("  ⚠  dashboard_v9.html 없음. 먼저 generate_dashboard_v9.py를 실행하세요.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n서버 중지됨")


if __name__ == "__main__":
    main()
