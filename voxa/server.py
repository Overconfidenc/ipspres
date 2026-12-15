"""Локальный сервер одного экрана. Одновременно выполняется один разбор."""

from __future__ import annotations

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import numpy as np

from voxa import sessions
from voxa.midi import read_notes
from voxa.pitch import exercise_cents
from voxa.pipeline import analyze_samples
from voxa.profiles import PROFILES
from voxa.synth import scenario_phrase
from voxa.compare import compare
from voxa.util import SR

WEB = Path(__file__).resolve().parents[1] / "web"
BUSY = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:
        print(f"[voxa] {self.address_string()} {fmt % args}")

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path in {"/", "/index.html"}:
            return self._file(WEB / "index.html", "text/html; charset=utf-8")
        if path == "/app.css":
            return self._file(WEB / "app.css", "text/css; charset=utf-8")
        if path == "/app.js":
            return self._file(WEB / "app.js", "text/javascript; charset=utf-8")
        if path == "/api/profiles":
            return self._json({"profiles": [item.to_public() for item in PROFILES.values()]})
        if path == "/api/sessions":
            return self._json({"sessions": sessions.listing()})
        match = re.fullmatch(r"/api/sessions/(an_[0-9a-f]+)", path)
        if match:
            return self._session(match.group(1))
        audio = re.fullmatch(r"/api/sessions/(an_[0-9a-f]+)/audio", path)
        if audio:
            return self._audio(audio.group(1))
        self._json({"error": "Не найдено."}, 404)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/analyze":
            return self._analyze()
        if path == "/api/demo":
            return self._demo()
        if path == "/api/exercise":
            return self._exercise()
        if path == "/api/compare":
            return self._compare()
        self._json({"error": "Не найдено."}, 404)

    def do_DELETE(self) -> None:
        path = urlparse(self.path).path
        match = re.fullmatch(r"/api/sessions/(an_[0-9a-f]+)", path)
        if not match:
            return self._json({"error": "Не найдено."}, 404)
        try:
            sessions.delete(match.group(1))
        except KeyError as exc:
            return self._json({"error": str(exc)}, 404)
        return self._json({"ok": True})

    def _analyze(self) -> None:
        if not BUSY.acquire(blocking=False):
            return self._json({"error": "Уже идёт другой разбор. Дождитесь его окончания."}, 409)
        try:
            try:
                fields, files = _multipart(self)
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
            upload = files.get("file")
            if not upload:
                return self._json({"error": "Нужен звуковой файл."}, 400)
            return self._run_bytes(
                upload["data"],
                upload["filename"] or "audio.wav",
                fields.get("profile") or "pop",
                fields.get("alias") or "локально",
                fields.get("tonic") or "",
                fields.get("mode") or "",
                fields.get("separation") or "auto",
                files.get("reference"),
            )
        finally:
            BUSY.release()

    def _demo(self) -> None:
        if not BUSY.acquire(blocking=False):
            return self._json({"error": "Уже идёт другой разбор. Дождитесь его окончания."}, 409)
        try:
            import soundfile as sf
            from io import BytesIO

            samples = scenario_phrase()
            buffer = BytesIO()
            sf.write(buffer, samples, SR, format="WAV", subtype="PCM_16")
            return self._run_bytes(buffer.getvalue(), "scenario.wav", "pop", "пример", "", "", "off", None)
        finally:
            BUSY.release()

    def _run_bytes(self, data: bytes, filename: str, profile: str, alias: str, tonic: str, mode: str, separation: str, reference_file) -> None:
        try:
            samples, sr = _decode_audio(data, filename)
        except Exception:
            return self._json(
                {"error": "Файл не декодируется. WAV и FLAC читаются напрямую; для MP3 и M4A нужен ffmpeg."},
                400,
            )
        user_key = None
        if tonic and mode:
            user_key = {"tonic": tonic, "mode": mode}
        reference = None
        if reference_file and reference_file["data"]:
            ref_path = sessions.ROOT / "_incoming.mid"
            sessions.ROOT.mkdir(parents=True, exist_ok=True)
            ref_path.write_bytes(reference_file["data"])
            try:
                reference = read_notes(ref_path)
            except Exception as exc:
                return self._json({"error": f"MIDI не прочитан: {exc}"}, 400)
            finally:
                ref_path.unlink(missing_ok=True)
        try:
            doc = analyze_samples(
                samples,
                int(sr),
                name=filename,
                profile=profile,
                user_key=user_key,
                reference=reference,
                separation=separation,
            )
        except KeyError as exc:
            return self._json({"error": str(exc)}, 400)
        except ValueError as exc:
            return self._json({"error": str(exc)}, 400)
        vocal = doc.pop("_vocal", None)
        meta = None
        if vocal is not None:
            meta = sessions.save(doc, vocal, filename, data, alias)
        self._json({"session": meta, "analysis": doc})

    def _exercise(self) -> None:
        from io import BytesIO

        import soundfile as sf

        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > 2_000_000:
            return self._json({"error": "Пустое или слишком длинное упражнение."}, 400)
        data = self.rfile.read(length)
        try:
            samples, sr = sf.read(BytesIO(data), always_2d=False)
        except Exception:
            return self._json({"error": "Фрагмент упражнения не декодируется."}, 400)
        rows = exercise_cents(np.asarray(samples, dtype=np.float32), int(sr))
        self._json({"cents": rows, "window_s": 2})

    def _compare(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        payload = json.loads(self.rfile.read(length) or b"{}")
        if not payload.get("confirmed"):
            return self._json({"error": "Нужно подтвердить, что это один и тот же материал."}, 400)
        try:
            left = sessions.load(payload["left"])
            right = sessions.load(payload["right"])
        except KeyError as exc:
            return self._json({"error": str(exc)}, 404)
        self._json(compare(left, right))

    def _session(self, session_id: str) -> None:
        try:
            self._json(sessions.load(session_id))
        except KeyError as exc:
            self._json({"error": str(exc)}, 404)

    def _audio(self, session_id: str) -> None:
        try:
            path = sessions.audio_path(session_id)
        except KeyError as exc:
            return self._json({"error": str(exc)}, 404)
        data = path.read_bytes()
        self._ranged(data, "audio/wav")

    def _file(self, path: Path, content_type: str) -> None:
        if not path.exists():
            return self._json({"error": "Файл интерфейса не найден."}, 404)
        self._bytes(path.read_bytes(), content_type)

    def _json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._bytes(body, "application/json; charset=utf-8", status)

    def _bytes(self, body: bytes, content_type: str, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _ranged(self, body: bytes, content_type: str) -> None:
        """Браузер перематывает запись только если сервер отвечает на Range."""
        total = len(body)
        start, end = 0, max(0, total - 1)
        status = 200
        header = self.headers.get("Range")
        if header and header.startswith("bytes=") and total:
            spec = header.split("=", 1)[1].split(",", 1)[0].strip()
            left, _, right = spec.partition("-")
            try:
                if left == "":
                    length = int(right or "0")
                    start = max(0, total - length)
                else:
                    start = int(left)
                    end = int(right) if right else total - 1
            except ValueError:
                start, end = 0, total - 1
            else:
                if start < 0 or start >= total or end < start:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{total}")
                    self.end_headers()
                    return
                end = min(end, total - 1)
                status = 206
                body = body[start : end + 1]
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(len(body)))
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def _decode_audio(data: bytes, filename: str):
    from io import BytesIO

    import soundfile as sf

    try:
        samples, sr = sf.read(BytesIO(data), always_2d=False)
        return np.asarray(samples, dtype=np.float32), int(sr)
    except Exception:
        pass
    sessions.ROOT.mkdir(parents=True, exist_ok=True)
    suffix = Path(filename).suffix.lower() or ".bin"
    tmp = sessions.ROOT / f"_upload{suffix}"
    tmp.write_bytes(data)
    try:
        from voxa.ingest import load_audio

        samples, _name = load_audio(tmp)
        return samples, SR
    finally:
        tmp.unlink(missing_ok=True)


def _multipart(handler: BaseHTTPRequestHandler):
    length = int(handler.headers.get("Content-Length") or 0)
    if length > 40_000_000:
        raise ValueError("Файл больше 40 МБ.")
    body = handler.rfile.read(length)
    content_type = handler.headers.get("Content-Type") or ""
    match = re.search(r'boundary=(?:"([^"]+)"|([^;]+))', content_type)
    if not match:
        return {}, {}
    boundary = (match.group(1) or match.group(2)).strip().encode("utf-8")
    fields: dict[str, str] = {}
    files: dict[str, dict] = {}
    for part in body.split(b"--" + boundary):
        if b"Content-Disposition" not in part:
            continue
        header, _, data = part.partition(b"\r\n\r\n")
        if data.endswith(b"\r\n"):
            data = data[:-2]
        text = header.decode("utf-8", "replace")
        name_match = re.search(r'name="([^"]+)"', text)
        if not name_match:
            continue
        name = name_match.group(1)
        file_match = re.search(r'filename="([^"]*)"', text)
        if file_match and file_match.group(1):
            files[name] = {"filename": file_match.group(1), "data": data}
        else:
            fields[name] = data.decode("utf-8", "replace").strip()
    return fields, files


def serve(host: str = "127.0.0.1", port: int = 8765) -> None:
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"Voxa слушает http://{host}:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Остановка.")
    finally:
        server.server_close()
