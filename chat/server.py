"""Venom XNG chat + auth service (public entrypoint).

Serves:  /chat, /login, /register, /verify, /api/*, /health, /chat-static/*
Proxies: everything else to the local SearXNG instance (see proxy.py).

Auth: email + password with real email verification codes (SMTP), plus
passwordless login via emailed OTP. Data lives in SQLite under DATA_DIR.
Chat: public & private rooms, SSE realtime stream, typing + presence.
"""
import json
import os
import queue
import re
import secrets
import threading
import time
from collections import defaultdict, deque

from flask import (Flask, Response, abort, jsonify, make_response, redirect,
                   render_template, request, stream_with_context, url_for)

from . import config, db, mailer, proxy

app = Flask(
    __name__,
    template_folder="templates",
    static_folder="static",
    static_url_path="/chat-static",
)
app.config["MAX_CONTENT_LENGTH"] = 1 * 1024 * 1024  # 1 MB body cap

db.init()
app.secret_key = db.get_secret_key()

# cache-busting for /chat-static assets: bump VENOM_ASSET_VERSION on deploy
ASSET_VERSION = os.environ.get("VENOM_ASSET_VERSION", "1")


@app.context_processor
def inject_asset_version():
    return {"asset_v": ASSET_VERSION}


app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 31536000  # static cached 1y, busted by ?v=

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
USERNAME_RE = re.compile(r"^[\w\u0600-\u06FF][\w\u0600-\u06FF .-]{1,31}$", re.UNICODE)


# ==================================================================
# rate limiting (in-memory sliding window, fine for one process)
# ==================================================================

class RateLimiter:
    def __init__(self) -> None:
        self._events: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int, window: float) -> bool:
        """Returns True when the action is ALLOWED."""
        now = time.time()
        with self._lock:
            bucket = self._events[key]
            while bucket and now - bucket[0] > window:
                bucket.popleft()
            if len(bucket) >= limit:
                return False
            bucket.append(now)
            return True

    def cooldown(self, key: str) -> int:
        """Seconds until the 1-per-window slot frees up (window=60 fixed usage)."""
        with self._lock:
            bucket = self._events.get(key)
            if not bucket:
                return 0
            return max(0, int(60 - (time.time() - bucket[0])))


RATE = RateLimiter()


def client_ip() -> str:
    return (request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
            or request.remote_addr or "?")

# ==================================================================
# SSE hub
# ==================================================================

class Subscriber:
    __slots__ = ("queue", "user_id", "username")

    def __init__(self, user_id: int, username: str) -> None:
        self.queue: "queue.Queue[dict | None]" = queue.Queue(maxsize=500)
        self.user_id = user_id
        self.username = username


class Hub:
    def __init__(self) -> None:
        self._subs: dict[int, list[Subscriber]] = defaultdict(list)
        self._lock = threading.Lock()
        self._typing: dict[tuple, float] = {}

    def subscribe(self, room_id: int, sub: Subscriber) -> None:
        with self._lock:
            self._subs[room_id].append(sub)
        self.publish(room_id, {"type": "presence", "online": self.online(room_id)})

    def unsubscribe(self, room_id: int, sub: Subscriber) -> None:
        with self._lock:
            try:
                self._subs[room_id].remove(sub)
            except ValueError:
                pass
            if not self._subs[room_id]:
                self._subs.pop(room_id, None)
        self.publish(room_id, {"type": "presence", "online": self.online(room_id)})

    def online(self, room_id: int) -> list[dict]:
        with self._lock:
            seen = {}
            for sub in self._subs.get(room_id, []):
                seen[sub.user_id] = {"id": sub.user_id, "username": sub.username}
            return list(seen.values())

    def publish(self, room_id: int, event: dict) -> None:
        with self._lock:
            subs = list(self._subs.get(room_id, []))
        for sub in subs:
            try:
                sub.queue.put_nowait(event)
            except queue.Full:
                pass

    def drop_room(self, room_id: int) -> None:
        with self._lock:
            subs = list(self._subs.get(room_id, []))
            self._subs.pop(room_id, None)
        for sub in subs:
            try:
                sub.queue.put_nowait(None)  # close signal
            except queue.Full:
                pass

    def typing_allowed(self, room_id: int, user_id: int) -> bool:
        key = (room_id, user_id)
        now = time.time()
        with self._lock:
            last = self._typing.get(key, 0.0)
            if now - last < 1.5:
                return False
            self._typing[key] = now
            if len(self._typing) > 5000:
                cutoff = now - 10
                self._typing = {k: v for k, v in self._typing.items() if v > cutoff}
            return True


HUB = Hub()

# ==================================================================
# helpers
# ==================================================================

def current_user():
    sess = db.get_session(request.cookies.get(config.SESSION_COOKIE, ""))
    if not sess:
        return None
    return db.get_user(sess["user_id"])


def public_user(user) -> dict:
    return {"id": user["id"], "username": user["username"], "color": user["color"]}


def error(code: str, status: int = 400, message: str | None = None, **extra):
    return jsonify({"ok": False, "error": code, "message": message or code, **extra}), status


def set_session_cookie(response: Response, token: str) -> Response:
    secure = (request.headers.get("X-Forwarded-Proto", "").lower() == "https"
              or request.is_secure)
    response.set_cookie(
        config.SESSION_COOKIE, token,
        max_age=config.SESSION_TTL_DAYS * 86400,
        httponly=True, samesite="Lax", secure=secure, path="/",
    )
    return response


def room_payload(room, user) -> dict:
    """Room dict for JSON responses; invite code only for members."""
    data = {
        "id": room["id"],
        "name": room["name"],
        "is_private": bool(room["is_private"]),
        "owner_id": room["owner_id"],
        "members_count": (room["members_count"]
                          if "members_count" in room.keys()
                          else db.room_members_count(room["id"])),
        "is_member": bool(user) and db.is_member(room["id"], user["id"]),
        "is_owner": bool(user) and room["owner_id"] == user["id"],
    }
    if data["is_member"] and room["invite_code"]:
        data["invite_code"] = room["invite_code"]
    return data

# ==================================================================
# pages
# ==================================================================

@app.route("/login")
def login_page():
    if current_user():
        return redirect("/chat")
    return render_template("login.html", site=config.SITE_NAME,
                           dev_mode=config.DEV_MODE, invite=request.args.get("invite", ""))


@app.route("/register")
def register_page():
    if current_user():
        return redirect("/chat")
    return render_template("register.html", site=config.SITE_NAME,
                           dev_mode=config.DEV_MODE, invite=request.args.get("invite", ""))


@app.route("/verify")
def verify_page():
    email = request.args.get("email", "")
    if not email or not current_user():
        return render_template("verify.html", site=config.SITE_NAME,
                               dev_mode=config.DEV_MODE, email=email)
    return redirect("/chat")


@app.route("/chat")
def chat_page():
    user = current_user()
    if not user:
        return redirect("/login?invite=" + request.args.get("invite", ""))
    db.touch_user(user["id"])
    return render_template(
        "chat.html", site=config.SITE_NAME, user=public_user(user),
        embed=request.args.get("embed") == "1",
        invite=request.args.get("invite", ""),
        base_url=request.host_url.rstrip("/"),
    )

# ==================================================================
# auth API
# ==================================================================

@app.post("/api/register")
def api_register():
    if not RATE.hit(f"reg:{client_ip()}", 8, 3600):
        return error("rate_limited", 429, message="محاولات كثيرة، حاول لاحقاً")

    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip()
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""

    if not EMAIL_RE.match(email):
        return error("bad_email", message="بريد إلكتروني غير صالح")
    if not USERNAME_RE.match(username):
        return error("bad_username", message="اسم المستخدم: 2-32 حرفاً/أرقام (عربي أو إنجليزي)")
    if len(password) < 6:
        return error("weak_password", message="كلمة المرور 6 أحرف على الأقل")

    existing = db.get_user_by_email(email)
    if existing:
        return error("email_taken", 409, message="هذا البريد مسجل بالفعل — سجّل الدخول")

    cooldown = db.code_cooldown_remaining(email, "register")
    if cooldown:
        return error("cooldown", 429, message=f"انتظر {cooldown} ثانية قبل إعادة الإرسال")

    payload = json.dumps({"username": username, "pass_hash": db._hash_password(password)})
    code = db.store_code(email, "register", payload)
    sent = mailer.send_code(email, code, "register")
    return jsonify({
        "ok": True,
        "sent_by_email": sent,
        "dev_code": code if (config.DEV_MODE and not sent) else None,
        "ttl_minutes": config.CODE_TTL_MINUTES,
    })


@app.post("/api/verify")
def api_verify():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip()
    code = (data.get("code") or "").strip()
    if not EMAIL_RE.match(email) or len(code) != 6 or not code.isdigit():
        return error("bad_input", message="تأكد من البريد والكود (6 أرقام)")

    if not RATE.hit(f"verify:{client_ip()}:{email}", 12, 600):
        return error("rate_limited", 429, message="محاولات كثيرة، انتظر قليلاً")

    ok, payload, err = db.verify_code(email, "register", code)
    if not ok:
        return error(err, message={
            "expired": "انتهت صلاحية الكود — أعد الإرسال",
            "invalid": "الكود غير صحيح",
            "locked": "تجاوزت عدد المحاولات — أعد طلب كود جديد",
        }.get(err, "خطأ"))

    info = json.loads(payload or "{}")
    if db.get_user_by_email(email):
        user_row = db.get_user_by_email(email)
    else:
        uid = db.create_user(email, info.get("username") or "venom",
                             info.get("pass_hash") or db._hash_password(secrets.token_urlsafe(12)))
        user_row = db.get_user(uid)
    token = db.create_session(user_row["id"])
    resp = jsonify({"ok": True, "user": public_user(user_row)})
    return set_session_cookie(resp, token)


@app.post("/api/resend")
def api_resend():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip()
    if not EMAIL_RE.match(email):
        return error("bad_email", message="بريد إلكتروني غير صالح")
    if not RATE.hit(f"reg:{client_ip()}", 8, 3600):
        return error("rate_limited", 429, message="محاولات كثيرة، حاول لاحقاً")
    cooldown = db.code_cooldown_remaining(email, "register")
    if cooldown:
        return error("cooldown", 429, message=f"انتظر {cooldown} ثانية قبل إعادة الإرسال")
    # keep the original registration payload (username + password hash);
    # if the client re-sent them, refresh with the new values instead
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    if username and len(password) >= 6:
        payload = json.dumps({"username": username, "pass_hash": db._hash_password(password)})
    else:
        payload = db.pending_payload(email, "register")
    code = db.store_code(email, "register", payload)
    sent = mailer.send_code(email, code, "register")
    return jsonify({"ok": True, "sent_by_email": sent,
                    "dev_code": code if (config.DEV_MODE and not sent) else None})


@app.post("/api/login")
def api_login():
    if not RATE.hit(f"login:{client_ip()}", 20, 600):
        return error("rate_limited", 429, message="محاولات كثيرة، انتظر قليلاً")
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip()
    password = data.get("password") or ""
    user_row = db.get_user_by_email(email)
    if not user_row or not db.check_password(password, user_row["pass_hash"]):
        return error("bad_credentials", 401, message="البريد أو كلمة المرور غير صحيحة")
    token = db.create_session(user_row["id"])
    db.touch_user(user_row["id"])
    resp = jsonify({"ok": True, "user": public_user(user_row)})
    return set_session_cookie(resp, token)


@app.post("/api/otp-request")
def api_otp_request():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip()
    if not EMAIL_RE.match(email):
        return error("bad_email", message="بريد إلكتروني غير صالح")
    user_row = db.get_user_by_email(email)
    # do not reveal whether the account exists: respond ok either way
    if user_row:
        cooldown = db.code_cooldown_remaining(email, "otp")
        if cooldown:
            return jsonify({"ok": True, "cooldown": cooldown})
        code = db.store_code(email, "otp")
        sent = mailer.send_code(email, code, "otp")
        return jsonify({"ok": True, "sent_by_email": sent,
                        "dev_code": code if (config.DEV_MODE and not sent) else None})
    return jsonify({"ok": True, "sent_by_email": False, "dev_code": None})


@app.post("/api/otp-login")
def api_otp_login():
    if not RATE.hit(f"otplogin:{client_ip()}", 20, 600):
        return error("rate_limited", 429, message="محاولات كثيرة، انتظر قليلاً")
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip()
    code = (data.get("code") or "").strip()
    ok, _, err = db.verify_code(email, "otp", code)
    if not ok:
        return error(err, 401, message={
            "expired": "انتهت صلاحية الكود",
            "invalid": "الكود غير صحيح",
            "locked": "تجاوزت عدد المحاولات",
        }.get(err, "خطأ"))
    user_row = db.get_user_by_email(email)
    if not user_row:
        return error("no_account", 401, message="لا يوجد حساب بهذا البريد")
    token = db.create_session(user_row["id"])
    db.touch_user(user_row["id"])
    resp = jsonify({"ok": True, "user": public_user(user_row)})
    return set_session_cookie(resp, token)


@app.post("/api/logout")
def api_logout():
    db.delete_session(request.cookies.get(config.SESSION_COOKIE, ""))
    resp = jsonify({"ok": True})
    resp.delete_cookie(config.SESSION_COOKIE, path="/")
    return resp


@app.get("/api/me")
def api_me():
    user = current_user()
    if not user:
        return error("unauthorized", 401)
    db.touch_user(user["id"])
    return jsonify({"ok": True, "user": public_user(user),
                    "dev_mode": config.DEV_MODE})

# ==================================================================
# rooms API
# ==================================================================

@app.get("/api/rooms")
def api_rooms():
    user = current_user()
    if not user:
        return error("unauthorized", 401)
    mine, public = db.list_rooms(user["id"])
    return jsonify({
        "ok": True,
        "mine": [room_payload(r, user) for r in mine],
        "public": [room_payload(r, user) for r in public],
    })


@app.post("/api/rooms")
def api_create_room():
    user = current_user()
    if not user:
        return error("unauthorized", 401)
    if not RATE.hit(f"room:{user['id']}", 10, 3600):
        return error("rate_limited", 429, message="أنشأت غرفاً كثيرة هذا الساعة")
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    is_private = bool(data.get("is_private"))
    if not (3 <= len(name) <= config.NAME_MAX_LEN):
        return error("bad_name", message="اسم الغرفة 3-40 حرفاً")
    room = db.create_room(name, user["id"], is_private)
    HUB.publish(room["id"], {"type": "presence", "online": HUB.online(room["id"])})
    return jsonify({"ok": True, "room": room_payload(room, user)})


@app.post("/api/rooms/<int:room_id>/join")
def api_join_room(room_id):
    user = current_user()
    if not user:
        return error("unauthorized", 401)
    room = db.get_room(room_id)
    if not room:
        return error("not_found", 404, message="الغرفة غير موجودة")
    data = request.get_json(silent=True) or {}
    code = (data.get("code") or request.args.get("code") or "").strip()
    if room["is_private"]:
        if not code or not room["invite_code"] or code != room["invite_code"]:
            if not db.is_member(room_id, user["id"]):
                return error("bad_code", 403, message="كود الدعوة غير صحيح")
    if not db.is_member(room_id, user["id"]):
        db.join_room(room_id, user["id"])
        HUB.publish(room_id, {"type": "member_joined", "user": public_user(user),
                              "online": HUB.online(room_id)})
    return jsonify({"ok": True, "room": room_payload(room, user)})


@app.post("/api/join-invite")
def api_join_invite():
    """Join a private room directly by invite code (used by invite links)."""
    user = current_user()
    if not user:
        return error("unauthorized", 401)
    data = request.get_json(silent=True) or {}
    code = (data.get("code") or "").strip()
    if not code:
        return error("bad_code", message="كود الدعوة مفقود")
    room = db.get_room_by_invite(code)
    if not room:
        return error("bad_code", 404, message="كود الدعوة غير صالح أو الغرفة حُذفت")
    if not db.is_member(room["id"], user["id"]):
        db.join_room(room["id"], user["id"])
        HUB.publish(room["id"], {"type": "member_joined", "user": public_user(user),
                                 "online": HUB.online(room["id"])})
    return jsonify({"ok": True, "room": room_payload(room, user)})


@app.post("/api/rooms/<int:room_id>/leave")
def api_leave_room(room_id):
    user = current_user()
    if not user:
        return error("unauthorized", 401)
    room = db.get_room(room_id)
    if not room:
        return error("not_found", 404)
    if room["owner_id"] == user["id"]:
        return error("owner_cannot_leave", message="المالك لا يمكنه المغادرة — احذف الغرفة بدلاً من ذلك")
    db.leave_room(room_id, user["id"])
    HUB.publish(room_id, {"type": "member_left", "user_id": user["id"],
                          "username": user["username"], "online": HUB.online(room_id)})
    return jsonify({"ok": True})


@app.post("/api/rooms/<int:room_id>/invite/reset")
def api_reset_invite(room_id):
    user = current_user()
    if not user:
        return error("unauthorized", 401)
    room = db.get_room(room_id)
    if not room or not db.is_member(room_id, user["id"]):
        return error("not_found", 404)
    if room["owner_id"] != user["id"]:
        return error("forbidden", 403)
    code = db.regenerate_invite(room_id)
    return jsonify({"ok": True, "invite_code": code})


@app.post("/api/rooms/<int:room_id>/members/<int:member_id>/kick")
def api_kick(room_id, member_id):
    user = current_user()
    if not user:
        return error("unauthorized", 401)
    room = db.get_room(room_id)
    if not room or room["owner_id"] != user["id"]:
        return error("forbidden", 403)
    if member_id == user["id"]:
        return error("cannot_kick_self", message="لا يمكنك طرد نفسك")
    db.leave_room(room_id, member_id)
    HUB.publish(room_id, {"type": "member_kicked", "user_id": member_id,
                          "online": HUB.online(room_id)})
    return jsonify({"ok": True})


@app.delete("/api/rooms/<int:room_id>")
def api_delete_room(room_id):
    user = current_user()
    if not user:
        return error("unauthorized", 401)
    room = db.get_room(room_id)
    if not room or room["owner_id"] != user["id"]:
        return error("forbidden", 403)
    HUB.publish(room_id, {"type": "room_deleted"})
    HUB.drop_room(room_id)
    db.delete_room(room_id)
    return jsonify({"ok": True})


@app.get("/api/rooms/<int:room_id>/members")
def api_room_members(room_id):
    user = current_user()
    if not user or not db.is_member(room_id, user["id"]):
        return error("unauthorized", 401)
    return jsonify({"ok": True, "members": [dict(m) for m in db.room_members(room_id)]})

# ==================================================================
# messages API
# ==================================================================

@app.get("/api/rooms/<int:room_id>/messages")
def api_messages(room_id):
    user = current_user()
    if not user or not db.is_member(room_id, user["id"]):
        return error("unauthorized", 401)
    before_id = request.args.get("before_id", 0, type=int)
    limit = request.args.get("limit", 60, type=int)
    rows = db.list_messages(room_id, before_id, limit)
    msgs = [dict(r) for r in rows]
    return jsonify({"ok": True, "messages": msgs,
                    "has_more": bool(msgs) and len(msgs) == min(max(limit, 1), 100)})


@app.post("/api/rooms/<int:room_id>/messages")
def api_send_message(room_id):
    user = current_user()
    if not user or not db.is_member(room_id, user["id"]):
        return error("unauthorized", 401)
    if not db.get_room(room_id):
        return error("not_found", 404)
    if not RATE.hit(f"msg:{user['id']}", config.MSG_RATE_PER_MINUTE, 60):
        return error("rate_limited", 429, message="أنت ترسل بسرعة كبيرة — تمهّل قليلاً")
    data = request.get_json(silent=True) or {}
    body = (data.get("body") or "").replace("\x00", "").strip()
    if not body:
        return error("empty", message="الرسالة فارغة")
    if len(body) > config.MSG_MAX_LEN:
        return error("too_long", message=f"الرسالة أطول من {config.MSG_MAX_LEN} حرف")
    msg = db.add_message(room_id, user, body)
    HUB.publish(room_id, {"type": "new", "message": msg})
    return jsonify({"ok": True, "message": msg})


@app.delete("/api/messages/<int:msg_id>")
def api_delete_message(msg_id):
    user = current_user()
    if not user:
        return error("unauthorized", 401)
    msg = db.get_message(msg_id)
    if not msg:
        return error("not_found", 404)
    room = db.get_room(msg["room_id"])
    if msg["user_id"] != user["id"] and (not room or room["owner_id"] != user["id"]):
        return error("forbidden", 403)
    db.delete_message(msg_id)
    HUB.publish(msg["room_id"], {"type": "delete", "id": msg_id})
    return jsonify({"ok": True})


@app.post("/api/rooms/<int:room_id>/typing")
def api_typing(room_id):
    user = current_user()
    if not user or not db.is_member(room_id, user["id"]):
        return error("unauthorized", 401)
    if HUB.typing_allowed(room_id, user["id"]):
        HUB.publish(room_id, {"type": "typing", "user_id": user["id"],
                              "username": user["username"]})
    return jsonify({"ok": True})

# ==================================================================
# SSE stream
# ==================================================================

@app.get("/api/rooms/<int:room_id>/stream")
def api_room_stream(room_id):
    user = current_user()
    if not user or not db.is_member(room_id, user["id"]):
        return error("unauthorized", 401)
    if not db.get_room(room_id):
        return error("not_found", 404)

    sub = Subscriber(user["id"], user["username"])
    HUB.subscribe(room_id, sub)

    def generate():
        yield "retry: 3000\n\n"
        yield f'data: {json.dumps({"type": "hello", "online": HUB.online(room_id)}, ensure_ascii=False)}\n\n'
        try:
            while True:
                try:
                    event = sub.queue.get(timeout=15)
                except queue.Empty:
                    yield ": ping\n\n"
                    continue
                if event is None:
                    break
                yield f'data: {json.dumps(event, ensure_ascii=False)}\n\n'
        finally:
            HUB.unsubscribe(room_id, sub)

    resp = Response(stream_with_context(generate()), mimetype="text/event-stream")
    resp.headers["Cache-Control"] = "no-cache"
    resp.headers["X-Accel-Buffering"] = "no"
    resp.headers["Connection"] = "keep-alive"
    return resp

# ==================================================================
# misc
# ==================================================================

@app.route("/logout")
def logout_page():
    db.delete_session(request.cookies.get(config.SESSION_COOKIE, ""))
    resp = make_response(redirect("/login"))
    resp.delete_cookie(config.SESSION_COOKIE, path="/")
    return resp


@app.get("/health")
def health():
    upstream_ok = False
    try:
        r = proxy.client().get(config.SEARXNG_UPSTREAM + "/healthz", timeout=3.0)
        upstream_ok = r.status_code == 200
    except Exception:
        upstream_ok = False
    try:
        db.get_user_by_email("healthcheck@invalid.invalid")
        db_ok = True
    except Exception:
        db_ok = False
    status = "ok" if (db_ok and upstream_ok) else "degraded"
    return jsonify({"status": status, "db": db_ok, "upstream": upstream_ok})


# fallthrough: everything else (including "/" — the public search page)
# goes to SearXNG
@app.route("/<path:any_path>", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"])
def fallback(any_path):
    return proxy.proxy_to_searxng()


@app.route("/", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"])
def fallback_root():
    return proxy.proxy_to_searxng()
