/* Venom auth pages: register (email + real code), verify, login (password / OTP). */
(function () {
  "use strict";

  var $ = function (id) { return document.getElementById(id); };
  var page = window.VENOM_PAGE || "login";
  var invite = window.VENOM_INVITE || "";

  function showMsg(el, text, kind) {
    if (!el) return;
    el.hidden = false;
    el.textContent = text;
    el.className = "msg " + (kind || "");
  }

  function hideMsg(el) {
    if (el) el.hidden = true;
  }

  function busy(btn, on, labelBusy, labelIdle) {
    if (!btn) return;
    btn.disabled = on;
    btn.textContent = on ? (labelBusy || "…") : (labelIdle || btn.textContent);
  }

  function afterLogin() {
    var target = "/chat";
    if (invite) target += "?invite=" + encodeURIComponent(invite);
    window.location.href = target;
  }

  function devCodeBanner(devCode, noteEl) {
    if (!devCode || !window.VENOM_DEV_MODE) return;
    var banner = $("dev-note");
    if (banner) {
      banner.hidden = false;
      var slot = $("dev-code");
      if (slot) slot.textContent = devCode;
    } else if (noteEl) {
      showMsg(noteEl, "وضع تجريبي — كودك: " + devCode + " (لن يصل بريداً حتى تضبط SMTP_*)", "ok");
    }
  }

  function digitsOnly(input, maxLen) {
    input.addEventListener("input", function () {
      this.value = this.value.replace(/\D/g, "").slice(0, maxLen || 6);
    });
  }

  async function api(path, body) {
    var res = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
      credentials: "same-origin",
    });
    var data = null;
    try { data = await res.json(); } catch (e) { /* fallthrough */ }
    if (!res.ok || !data || data.ok === false) {
      var msg = data && data.message ? data.message : "حدث خطأ، حاول مجدداً";
      var err = new Error(msg);
      err.code = data && data.error;
      throw err;
    }
    return data;
  }

  /* ---------------- login page ---------------- */
  if (page === "login") {
    var tabs = document.querySelectorAll(".tab");
    var formPw = $("form-password");
    var formOtp = $("form-otp");

    tabs.forEach(function (tab) {
      tab.addEventListener("click", function () {
        tabs.forEach(function (t) { t.classList.remove("active"); });
        tab.classList.add("active");
        var isPw = tab.dataset.tab === "password";
        formPw.classList.toggle("active", isPw);
        formOtp.classList.toggle("active", !isPw);
        formPw.hidden = !isPw;
        formOtp.hidden = isPw;
      });
    });

    formPw.hidden = false; // default tab visible

    $("form-password").addEventListener("submit", async function (ev) {
      ev.preventDefault();
      hideMsg($("msg-password"));
      var btn = $("login-btn");
      busy(btn, true, "جاري الدخول…", "دخول");
      try {
        await api("/api/login", {
          email: $("login-email").value.trim(),
          password: $("login-password").value,
        });
        afterLogin();
      } catch (e) {
        showMsg($("msg-password"), e.message, "err");
        busy(btn, false, "", "دخول");
      }
    });

    $("otp-send").addEventListener("click", async function () {
      hideMsg($("msg-otp"));
      var btn = $("otp-send");
      var email = $("otp-email").value.trim();
      busy(btn, true, "جاري الإرسال…", "أرسل كود الدخول");
      try {
        var res = await api("/api/otp-request", { email: email });
        $("otp-row").hidden = false;
        $("otp-code").focus();
        if (res.dev_code) devCodeBanner(res.dev_code, $("msg-otp"));
        else if (res.cooldown) showMsg($("msg-otp"), "انتظر " + res.cooldown + " ثانية قبل إعادة الإرسال");
        else showMsg($("msg-otp"), "إن كان البريد مسجلاً فستصل رسالة بكود الدخول", "ok");
      } catch (e) {
        showMsg($("msg-otp"), e.message, "err");
      } finally {
        busy(btn, false, "", "أرسل كود الدخول");
      }
    });

    $("otp-verify").addEventListener("click", async function () {
      hideMsg($("msg-otp"));
      var btn = $("otp-verify");
      busy(btn, true, "تحقق…", "تحقق");
      try {
        await api("/api/otp-login", {
          email: $("otp-email").value.trim(),
          code: $("otp-code").value.trim(),
        });
        afterLogin();
      } catch (e) {
        showMsg($("msg-otp"), e.message, "err");
        busy(btn, false, "", "تحقق");
      }
    });

    digitsOnly($("otp-code"));
  }

  /* ---------------- register page ---------------- */
  if (page === "register") {
    var pendingEmail = "";
    digitsOnly($("reg-code"));

    $("form-register").addEventListener("submit", async function (ev) {
      ev.preventDefault();
      hideMsg($("msg-register"));
      var btn = $("reg-btn");
      busy(btn, true, "جاري الإرسال…", "إرسال كود التفعيل");
      try {
        var res = await api("/api/register", {
          username: $("reg-username").value.trim(),
          email: $("reg-email").value.trim(),
          password: $("reg-password").value,
        });
        pendingEmail = $("reg-email").value.trim();
        $("form-register").hidden = true;
        $("form-code").hidden = false;
        $("code-sent-note").textContent = res.sent_by_email
          ? "أرسلنا كود التفعيل إلى " + pendingEmail + " — تحقق من صندوق الوارد (أو Spam)"
          : "أرسلنا كود التفعيل إلى " + pendingEmail;
        if (res.dev_code) devCodeBanner(res.dev_code, $("msg-code"));
        $("reg-code").focus();
      } catch (e) {
        showMsg($("msg-register"), e.message, "err");
      } finally {
        busy(btn, false, "", "إرسال كود التفعيل");
      }
    });

    $("resend-btn").addEventListener("click", async function () {
      hideMsg($("msg-code"));
      var btn = $("resend-btn");
      busy(btn, true, "…", "إعادة إرسال الكود");
      try {
        var res = await api("/api/resend", {
          email: pendingEmail,
          username: $("reg-username") ? $("reg-username").value.trim() : undefined,
          password: $("reg-password") ? $("reg-password").value : undefined,
        });
        if (res.dev_code) devCodeBanner(res.dev_code, $("msg-code"));
        else showMsg($("msg-code"), res.sent_by_email ? "أُرسل الكود مجدداً لبريدك" : "أُرسل الكود مجدداً", "ok");
      } catch (e) {
        showMsg($("msg-code"), e.message, "err");
      } finally {
        busy(btn, false, "", "إعادة إرسال الكود");
      }
    });

    $("form-code").addEventListener("submit", async function (ev) {
      ev.preventDefault();
      hideMsg($("msg-code"));
      var btn = $("verify-btn");
      busy(btn, true, "تفعيل…", "تفعيل ودخول");
      try {
        await api("/api/verify", {
          email: pendingEmail,
          code: $("reg-code").value.trim(),
        });
        afterLogin();
      } catch (e) {
        showMsg($("msg-code"), e.message, "err");
        busy(btn, false, "", "تفعيل ودخول");
      }
    });
  }

  /* ---------------- standalone verify page ---------------- */
  if (page === "verify") {
    digitsOnly($("vrf-code"));
    var emailInput = $("vrf-email");
    if (!emailInput.value) emailInput.value = new URLSearchParams(window.location.search).get("email") || "";

    $("form-code").addEventListener("submit", async function (ev) {
      ev.preventDefault();
      hideMsg($("msg-vrf"));
      try {
        await api("/api/verify", {
          email: emailInput.value.trim(),
          code: $("vrf-code").value.trim(),
        });
        window.location.href = "/chat";
      } catch (e) {
        showMsg($("msg-vrf"), e.message, "err");
      }
    });

    $("vrf-resend").addEventListener("click", async function () {
      hideMsg($("msg-vrf"));
      try {
        var res = await api("/api/resend", { email: emailInput.value.trim() });
        if (res.dev_code) showMsg($("msg-vrf"), "وضع تجريبي — كودك: " + res.dev_code, "ok");
        else showMsg($("msg-vrf"), "أُرسل الكود مجدداً إن كان البريد بانتظار التفعيل", "ok");
      } catch (e) {
        showMsg($("msg-vrf"), e.message, "err");
      }
    });
  }
})();
