"""Real SMTP email delivery for verification / OTP codes.

Configure with env vars: SMTP_HOST, SMTP_PORT (587), SMTP_USER, SMTP_PASS,
SMTP_FROM, SMTP_TLS (starttls|ssl|none).

When SMTP is not configured (or VENOM_DEV_MODE=1) the code is printed to the
server log AND returned to the client as `dev_code`, so the app stays usable
during development. On Railway set the SMTP_* vars to get real emails.
"""
import smtplib
import ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from . import config

PURPOSE_LABELS = {
    "register": "تفعيل حساب Venom XNG / Venom XNG account activation",
    "otp": "تسجيل الدخول إلى Venom XNG / Venom XNG login code",
}


def _build_message(to: str, code: str, purpose: str) -> MIMEMultipart:
    label = PURPOSE_LABELS.get(purpose, "Venom XNG")
    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"كودك: {code} — {label}"
    msg["From"] = config.SMTP_FROM or config.SMTP_USER or "venom@localhost"
    msg["To"] = to
    minutes = config.CODE_TTL_MINUTES

    text = (
        f"مرحباً بك في {config.SITE_NAME}\n\n"
        f"كود التحقق الخاص بك هو:\n\n{code}\n\n"
        f"صالح لمدة {minutes} دقيقة. لا تشاركه مع أحد.\n\n"
        f"— {config.SITE_NAME}\n"
        f"---\n"
        f"Your {config.SITE_NAME} verification code: {code} "
        f"(valid for {minutes} minutes). Do not share it."
    )
    html = f"""
    <div style="background:#08080c;color:#c9c5c0;font-family:Arial,Helvetica,sans-serif;
                padding:28px;border-radius:14px;max-width:520px;margin:auto;
                border:1px solid #2a1218">
      <div style="text-align:center;margin-bottom:18px">
        <span style="font-size:26px;font-weight:800;color:#f5f2ef;letter-spacing:.14em">
          VENOM<span style="color:#d10a10">XNG</span>
        </span>
      </div>
      <p dir="rtl" style="text-align:center;color:#c9c5c0">كود التحقق الخاص بك:</p>
      <div style="text-align:center;margin:18px 0">
        <span style="display:inline-block;font-size:34px;font-weight:800;letter-spacing:.35em;
                     color:#ffffff;background:#141416;padding:14px 26px;border-radius:12px;
                     border:1px solid #d10a10;box-shadow:0 0 24px rgba(209,10,16,.35)">{code}</span>
      </div>
      <p dir="rtl" style="text-align:center;color:#8a8a94;font-size:13px">
        صالح لمدة {minutes} دقيقة — لا تشاركه مع أي أحد.
      </p>
      <hr style="border:0;border-top:1px solid #241014">
      <p style="text-align:center;color:#8a8a94;font-size:12px">
        Your verification code is above (valid for {minutes} minutes). Do not share it.
      </p>
    </div>
    """
    msg.attach(MIMEText(text, "plain", "utf-8"))
    msg.attach(MIMEText(html, "html", "utf-8"))
    return msg


def send_code(to: str, code: str, purpose: str) -> bool:
    """Send the code by SMTP. Returns True when actually sent."""
    if not config.SMTP_ENABLED:
        print(f"[venom-chat] DEV MODE — code for {to} ({purpose}): {code}", flush=True)
        return False

    msg = _build_message(to, code, purpose)
    if config.SMTP_TLS == "ssl":
        server = smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORT,
                                  context=ssl.create_default_context(), timeout=20)
    else:
        server = smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=20)
    try:
        if config.SMTP_TLS == "starttls":
            server.starttls(context=ssl.create_default_context())
        if config.SMTP_USER and config.SMTP_PASS:
            server.login(config.SMTP_USER, config.SMTP_PASS)
        server.sendmail(msg["From"], [to], msg.as_string())
        return True
    finally:
        try:
            server.quit()
        except Exception:
            pass
