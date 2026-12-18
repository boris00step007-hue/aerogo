import argparse
import base64
import json
import os
import re
import ssl
import sys
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib import error, parse, request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OAUTH_URL = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
CHAT_URL = "https://api.giga.chat/v1/chat/completions"
FILES_URL = "https://api.giga.chat/v1/files"
DEFAULT_CA = os.path.join(BASE_DIR, "russian_trusted_root_ca_pem.crt")
PROMPT_FILE = os.path.join(BASE_DIR, "system_prompt.txt")
INDEX_FILE = os.path.join(BASE_DIR, "index.html")
AVATAR_FILE = os.path.join(BASE_DIR, "avatar.png")


def load_env(path):
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8-sig") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


load_env(os.path.join(BASE_DIR, ".env"))

SCOPE = os.environ.get("GIGACHAT_SCOPE", "GIGACHAT_API_PERS")
MODEL = os.environ.get("GIGACHAT_MODEL", "GigaChat-2")
VISION_MODEL = os.environ.get("GIGACHAT_VISION_MODEL", "GigaChat-2-Pro")
CA_BUNDLE = os.environ.get("GIGACHAT_CA_BUNDLE", DEFAULT_CA)

GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash")
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models"
GEMINI_IMAGE_MODEL = os.environ.get("GEMINI_IMAGE_MODEL", "gemini-nano-banana-3")
GEMINI_IMAGE_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"

CF_ACCOUNT = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
CF_TOKEN = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
CF_MODEL = os.environ.get("CLOUDFLARE_MODEL", "@cf/qwen/qwen3.8-27b")
GPTOSS_MODEL = os.environ.get("GPTOSS_MODEL", "@cf/openai/gpt-oss-120b")
LLAMA_MODEL = os.environ.get("LLAMA_MODEL", "@cf/meta/llama-4-scout-17b-16e-instruct")
CF_URL = "https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{model}"
CF_IMAGE_MODEL = os.environ.get("CF_IMAGE_MODEL", "@cf/black-forest-labs/flux-1-schnell")

CF_MODELS = [
    {"id": "@cf/qwen/qwen3.8-27b", "label": "Qwen3 27B"},
]
if CF_MODEL not in {item["id"] for item in CF_MODELS}:
    CF_MODELS.insert(0, {"id": CF_MODEL, "label": CF_MODEL.rsplit("/", 1)[-1]})
CF_MODEL_IDS = {item["id"] for item in CF_MODELS}
CF_MODEL_IDS.add(GPTOSS_MODEL)
CF_MODEL_IDS.add(LLAMA_MODEL)

_token_cache = {"value": None, "expires_at": 0.0}


def ssl_context():
    if os.path.exists(CA_BUNDLE):
        return ssl.create_default_context(cafile=CA_BUNDLE)
    return ssl.create_default_context()


def auth_key():
    key = os.environ.get("GIGACHAT_AUTH_KEY", "").strip()
    if key.lower().startswith("basic "):
        key = key[6:].strip()
    return key


def get_token():
    key = auth_key()
    if not key:
        raise RuntimeError("Не задан GIGACHAT_AUTH_KEY. Скопируйте .env.example в .env и вставьте ключ.")
    if _token_cache["value"] and time.time() < _token_cache["expires_at"] - 60:
        return _token_cache["value"]

    payload = parse.urlencode({"scope": SCOPE}).encode("utf-8")
    req = request.Request(
        OAUTH_URL,
        data=payload,
        method="POST",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "RqUID": str(uuid.uuid4()),
            "Authorization": "Basic " + key,
        },
    )
    with request.urlopen(req, context=ssl_context(), timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    token = data.get("access_token")
    if not token:
        raise RuntimeError("GigaChat не вернул токен: " + json.dumps(data, ensure_ascii=False))
    _token_cache["value"] = token
    _token_cache["expires_at"] = float(data.get("expires_at") or (time.time() + 1800))
    return token


def read_prompt():
    try:
        with open(PROMPT_FILE, "r", encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return "Ты — AeroGo, инженер-наставник по беспилотникам. Отвечай по-русски, кратко и понятно."


def build_messages(message, history):
    messages = [{"role": "system", "content": read_prompt()}]
    for item in history[-20:]:
        role = item.get("role")
        content = (item.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": message})
    return messages


def ask_gigachat(message, history):
    messages = build_messages(message, history)

    body = json.dumps(
        {
            "model": MODEL,
            "messages": messages,
            "temperature": 0.7,
            "max_tokens": 1600,
        },
        ensure_ascii=False,
    ).encode("utf-8")

    req = request.Request(
        CHAT_URL,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": "Bearer " + get_token(),
        },
    )
    with request.urlopen(req, context=ssl_context(), timeout=120) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError("Пустой ответ GigaChat: " + json.dumps(data, ensure_ascii=False))
    return choices[0].get("message", {}).get("content", "").strip()


def ask_gigachat_vision(message, image_data):
    header, separator, payload = (image_data or "").partition(",")
    if not separator or not payload:
        raise RuntimeError("Некорректное изображение")

    mime = "image/jpeg"
    if header.startswith("data:") and ";" in header:
        mime = header[5:].split(";", 1)[0] or mime
    try:
        raw = base64.b64decode(payload)
    except Exception as exc:
        raise RuntimeError("Не удалось прочитать изображение") from exc
    if not raw:
        raise RuntimeError("Пустое изображение")

    ext = {"image/png": "png", "image/webp": "webp", "image/gif": "gif"}.get(mime, "jpg")
    boundary = "----AeroGo" + uuid.uuid4().hex
    body = b"".join(
        [
            f'--{boundary}\r\nContent-Disposition: form-data; name="purpose"\r\n\r\ngeneral\r\n'.encode("utf-8"),
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="photo.{ext}"\r\n'
                f"Content-Type: {mime}\r\n\r\n"
            ).encode("utf-8"),
            raw,
            b"\r\n",
            f"--{boundary}--\r\n".encode("utf-8"),
        ]
    )

    upload = request.Request(
        FILES_URL,
        data=body,
        method="POST",
        headers={
            "Accept": "application/json",
            "Content-Type": "multipart/form-data; boundary=" + boundary,
            "Authorization": "Bearer " + get_token(),
        },
    )
    with request.urlopen(upload, context=ssl_context(), timeout=120) as resp:
        uploaded = json.loads(resp.read().decode("utf-8"))
    file_id = uploaded.get("id")
    if not file_id:
        raise RuntimeError("GigaChat не принял файл: " + json.dumps(uploaded, ensure_ascii=False)[:300])

    body = json.dumps(
        {
            "model": VISION_MODEL,
            "messages": [
                {
                    "role": "user",
                    "content": message,
                    "attachments": [file_id],
                }
            ],
            "temperature": 0.5,
            "max_tokens": 1600,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    req = request.Request(
        CHAT_URL,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": "Bearer " + get_token(),
        },
    )
    with request.urlopen(req, context=ssl_context(), timeout=180) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError("Пустой ответ GigaChat Vision: " + json.dumps(data, ensure_ascii=False)[:300])
    reply = choices[0].get("message", {}).get("content", "").strip()
    if not reply:
        raise RuntimeError("GigaChat Vision вернул пустой ответ")
    return reply


def ask_gemini(message, history):
    if not GEMINI_KEY:
        raise RuntimeError("Не задан GEMINI_API_KEY. Добавьте ключ Gemini в .env.")

    model = GEMINI_MODEL[7:] if GEMINI_MODEL.startswith("models/") else GEMINI_MODEL
    url = GEMINI_URL + "/" + model + ":generateContent?" + parse.urlencode({"key": GEMINI_KEY})

    contents = []
    for item in history[-20:]:
        role = "user" if item.get("role") == "user" else "model"
        text = (item.get("content") or "").strip()
        if text:
            contents.append({"role": role, "parts": [{"text": text}]})
    contents.append({"role": "user", "parts": [{"text": message}]})

    body = json.dumps(
        {
            "systemInstruction": {"parts": [{"text": read_prompt()}]},
            "contents": contents,
            "generationConfig": {"temperature": 0.7, "maxOutputTokens": 1600},
        },
        ensure_ascii=False,
    ).encode("utf-8")

    req = request.Request(
        url,
        data=body,
        method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    with request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    candidates = data.get("candidates") or []
    if not candidates:
        feedback = (data.get("promptFeedback") or {}).get("blockReason")
        raise RuntimeError("Gemini не вернула ответ" + (f": {feedback}" if feedback else ""))
    parts = (candidates[0].get("content") or {}).get("parts") or []
    reply = "".join(part.get("text", "") for part in parts).strip()
    if not reply:
        reason = candidates[0].get("finishReason")
        raise RuntimeError("Пустой ответ Gemini" + (f": {reason}" if reason else ""))
    return reply


def ask_gemini_image(message):
    if not GEMINI_KEY:
        raise RuntimeError("Не задан GEMINI_API_KEY. Добавьте ключ Gemini в .env.")

    body = json.dumps(
        {
            "model": GEMINI_IMAGE_MODEL,
            "input": [{"type": "text", "text": message}],
            "response_format": {
                "type": "image",
                "mime_type": "image/png",
                "aspect_ratio": "1:1",
                "image_size": "1K",
            },
        },
        ensure_ascii=False,
    ).encode("utf-8")

    req = request.Request(
        GEMINI_IMAGE_URL,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "x-goog-api-key": GEMINI_KEY,
            "Api-Revision": "2026-05-20",
        },
    )
    try:
        with request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        if "location is not supported" in detail:
            raise RuntimeError("Google блокирует генерацию изображений из России.") from exc
        if exc.code == 429 and "limit: 0" in detail:
            raise RuntimeError(
                "У Gemini нет бесплатной квоты на генерацию изображений: 0 запросов в день. "
                "Нужен платный тариф Google."
            ) from exc
        raise RuntimeError(f"Gemini вернула ошибку {exc.code}: {detail[:300]}") from exc
    image_b64 = None
    mime = "image/png"
    for step in data.get("steps") or []:
        if step.get("type") != "model_output":
            continue
        for block in step.get("content") or []:
            if block.get("type") == "image" and block.get("data"):
                image_b64 = block["data"]
                mime = block.get("mime_type") or mime
                break
        if image_b64:
            break

    if not image_b64:
        raise RuntimeError("Gemini не вернула изображение: " + json.dumps(data, ensure_ascii=False)[:400])
    return {"reply": "Готово.", "image": "data:" + mime + ";base64," + image_b64}


def ask_cloudflare(message, history, model=None):
    if not CF_TOKEN:
        raise RuntimeError("Не задан CLOUDFLARE_API_TOKEN. Добавьте токен Cloudflare в .env.")
    if not CF_ACCOUNT:
        raise RuntimeError("Не задан CLOUDFLARE_ACCOUNT_ID. Добавьте Account ID Cloudflare в .env.")

    model = model if model in CF_MODEL_IDS else CF_MODEL
    url = CF_URL.format(account=parse.quote(CF_ACCOUNT, safe=""), model=parse.quote(model, safe="@/"))
    body = json.dumps(
        {
            "messages": build_messages(message, history),
            "temperature": 0.7,
            "max_tokens": 1600,
            "chat_template_kwargs": {"enable_thinking": False},
        },
        ensure_ascii=False,
    ).encode("utf-8")

    req = request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": "Bearer " + CF_TOKEN,
        },
    )
    with request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    result = data.get("result") or {}
    reply = result.get("response") if isinstance(result, dict) else None
    if not isinstance(reply, str) or not reply.strip():
        choices = (result.get("choices") or []) if isinstance(result, dict) else []
        if choices:
            reply = (choices[0].get("message") or {}).get("content")
    if not isinstance(reply, str) or not reply.strip():
        errors = data.get("errors") or []
        detail = "; ".join(str(item.get("message", item)) for item in errors) or json.dumps(data, ensure_ascii=False)
        raise RuntimeError("Cloudflare не вернул ответ: " + detail[:400])
    return reply.strip()


def _cf_text(model, messages, max_tokens=400, temperature=0.2):
    if not CF_TOKEN:
        raise RuntimeError("Не задан CLOUDFLARE_API_TOKEN. Добавьте токен Cloudflare в .env.")
    if not CF_ACCOUNT:
        raise RuntimeError("Не задан CLOUDFLARE_ACCOUNT_ID. Добавьте Account ID Cloudflare в .env.")

    url = CF_URL.format(account=parse.quote(CF_ACCOUNT, safe=""), model=parse.quote(model, safe="@/"))
    body = json.dumps(
        {
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "chat_template_kwargs": {"enable_thinking": False},
        },
        ensure_ascii=False,
    ).encode("utf-8")
    req = request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": "Bearer " + CF_TOKEN,
        },
    )
    with request.urlopen(req, timeout=90) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    result = data.get("result") or {}
    reply = result.get("response") if isinstance(result, dict) else None
    if not isinstance(reply, str) or not reply.strip():
        choices = (result.get("choices") or []) if isinstance(result, dict) else []
        if choices:
            reply = (choices[0].get("message") or {}).get("content")
    return reply.strip() if isinstance(reply, str) else ""


def translate_for_image(message):
    try:
        reply = _cf_text(
            GPTOSS_MODEL,
            [
                {
                    "role": "system",
                    "content": (
                        "Translate the user's text into English for an image generation model. "
                        "Keep technical details of the aircraft. Reply with the translation only, no quotes."
                    ),
                },
                {"role": "user", "content": message},
            ],
            max_tokens=300,
            temperature=0.1,
        )
        return reply or message
    except Exception:
        return message


def ask_cloudflare_image(message):
    if not CF_TOKEN:
        raise RuntimeError("Не задан CLOUDFLARE_API_TOKEN. Добавьте токен Cloudflare в .env.")
    if not CF_ACCOUNT:
        raise RuntimeError("Не задан CLOUDFLARE_ACCOUNT_ID. Добавьте Account ID Cloudflare в .env.")

    english = translate_for_image(message)
    prompt = english.rstrip(". ") + ", clean technical illustration, side view, white background, blueprint style, no text"
    url = CF_URL.format(account=parse.quote(CF_ACCOUNT, safe=""), model=parse.quote(CF_IMAGE_MODEL, safe="@/"))
    body = json.dumps({"prompt": prompt, "steps": 4}, ensure_ascii=False).encode("utf-8")
    req = request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": "Bearer " + CF_TOKEN,
        },
    )
    with request.urlopen(req, timeout=180) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    image_b64 = (data.get("result") or {}).get("image")
    if not image_b64:
        errors = data.get("errors") or []
        detail = "; ".join(str(item.get("message", item)) for item in errors) or json.dumps(data, ensure_ascii=False)
        raise RuntimeError("Cloudflare не вернул изображение: " + detail[:400])
    return {"reply": "Готово.", "image": "data:image/jpeg;base64," + image_b64}


def ask_llm(provider, message, history, model=None):
    provider = (provider or "gigachat").strip().lower()
    if provider == "gigachat":
        return ask_gigachat(message, history)
    if provider == "gemini":
        return ask_gemini(message, history)
    if provider == "cloudflare":
        return ask_cloudflare(message, history, model)
    if provider == "gptoss":
        return ask_cloudflare(message, history, GPTOSS_MODEL)
    if provider == "llama":
        return ask_cloudflare(message, history, LLAMA_MODEL)
    raise RuntimeError("Неизвестная нейросеть: " + provider)


def ask_image(message):
    body = json.dumps(
        {
            "model": MODEL,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Ты — авиационный инженер-иллюстратор. Рисуй схемы, формы и компоновки "
                        "беспилотников. Если пользователь просит изображение, обязательно вызывай "
                        "встроенную функцию text2image. Не добавляй на картинку текст и подписи."
                    ),
                },
                {"role": "user", "content": message},
            ],
            "function_call": "auto",
            "temperature": 0.7,
            "max_tokens": 800,
        },
        ensure_ascii=False,
    ).encode("utf-8")

    req = request.Request(
        CHAT_URL,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": "Bearer " + get_token(),
        },
    )
    with request.urlopen(req, context=ssl_context(), timeout=180) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError("Пустой ответ GigaChat: " + json.dumps(data, ensure_ascii=False))
    content = choices[0].get("message", {}).get("content", "").strip()
    match = re.search(r'<img[^>]+src="([^"]+)"', content)
    if not match:
        return {"reply": content, "image": None}

    file_id = match.group(1)
    file_req = request.Request(
        "https://api.giga.chat/v1/files/" + parse.quote(file_id, safe="") + "/content",
        method="GET",
        headers={
            "Accept": "application/jpg",
            "Authorization": "Bearer " + get_token(),
        },
    )
    with request.urlopen(file_req, context=ssl_context(), timeout=180) as resp:
        raw = resp.read()

    caption = re.sub(r"<img[^>]*>", "", content).strip()
    return {
        "reply": caption or "Готово.",
        "image": "data:image/jpeg;base64," + base64.b64encode(raw).decode("ascii"),
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "AeroGo/1.0"

    def log_message(self, fmt, *args):
        if sys.stderr:
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path, content_type):
        with open(path, "rb") as fh:
            body = fh.read()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self.send_file(INDEX_FILE, "text/html; charset=utf-8")
        elif self.path in ("/avatar.png", "/favicon.ico"):
            if os.path.exists(AVATAR_FILE):
                self.send_file(AVATAR_FILE, "image/png")
            else:
                self.send_json(404, {"error": "Не найдено"})
        elif self.path == "/health":
            providers = {
                "gigachat": {"available": bool(auth_key()), "model": MODEL},
                "gemini": {"available": bool(GEMINI_KEY), "model": GEMINI_MODEL},
                "cloudflare": {"available": bool(CF_TOKEN and CF_ACCOUNT), "model": CF_MODEL, "models": CF_MODELS},
                "gptoss": {"available": bool(CF_TOKEN and CF_ACCOUNT), "model": GPTOSS_MODEL},
                "llama": {"available": bool(CF_TOKEN and CF_ACCOUNT), "model": LLAMA_MODEL},
            }
            self.send_json(
                200,
                {
                    "ok": True,
                    "has_key": bool(auth_key()),
                    "model": MODEL,
                    "providers": providers,
                },
            )
        else:
            self.send_json(404, {"error": "Не найдено"})

    def do_POST(self):
        if self.path not in ("/api/chat", "/api/image"):
            self.send_json(404, {"error": "Не найдено"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            data = json.loads(raw.decode("utf-8"))
            message = (data.get("message") or "").strip()
            image = (data.get("image") or "").strip()
            history = data.get("history") or []
            if not isinstance(history, list):
                history = []
            if not message and not image:
                self.send_json(400, {"error": "Пустое сообщение"})
                return
            if self.path == "/api/image":
                provider = (data.get("provider") or "gigachat").strip().lower()
                if provider == "gemini":
                    self.send_json(200, ask_gemini_image(message))
                elif provider == "gptoss":
                    self.send_json(200, ask_cloudflare_image(message))
                else:
                    self.send_json(200, ask_image(message))
            else:
                provider = (data.get("provider") or "gigachat").strip().lower()
                model = (data.get("model") or "").strip()
                if image:
                    self.send_json(200, {"reply": ask_gigachat_vision(message or "Что на этом фото?", image)})
                else:
                    self.send_json(200, {"reply": ask_llm(provider, message, history, model)})
        except error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")
            self.send_json(502, {"error": f"Ошибка API {exc.code}: {detail[:500]}"})
        except error.URLError as exc:
            self.send_json(502, {"error": f"Нет связи с API: {exc.reason}"})
        except Exception as exc:
            self.send_json(500, {"error": str(exc)})


def say(text):
    if sys.stdout:
        print(text)


class Server(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        if sys.stderr:
            super().handle_error(request, client_address)


def main():
    parser = argparse.ArgumentParser(description="AeroGo + GigaChat")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    server = Server((args.host, args.port), Handler)
    say(f"AeroGo запущен: http://{args.host}:{args.port}")
    if args.host == "0.0.0.0":
        say("Для телефона откройте http://<IP-ноутбука>:%d" % args.port)
    if not auth_key():
        say("Внимание: GIGACHAT_AUTH_KEY не задан. Чат вернёт ошибку, пока ключ не появится в .env.")
    if not os.path.exists(CA_BUNDLE):
        say("Внимание: сертификат Минцифры не найден: " + CA_BUNDLE)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        say("\nОстановлено.")


if __name__ == "__main__":
    main()
