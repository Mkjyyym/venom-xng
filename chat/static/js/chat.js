/* Venom chat app: rooms (public/private), SSE realtime, typing, presence, invites. */
(function () {
  "use strict";

  var me = window.VENOM_USER;
  var isEmbed = !!window.VENOM_EMBED;
  var inviteCode = window.VENOM_INVITE || "";
  var baseUrl = window.VENOM_BASE_URL || (location.origin);

  var $ = function (id) { return document.getElementById(id); };
  var state = {
    rooms: [],
    currentRoom: null,
    currentRoomPayload: null,
    es: null,
    lastId: 0,
    typingTimers: {},
    atBottom: true,
  };

  /* ---------------- tiny helpers ---------------- */

  function toast(text, ms) {
    var t = $("toast");
    t.textContent = text;
    t.hidden = false;
    clearTimeout(toast._t);
    toast._t = setTimeout(function () { t.hidden = true; }, ms || 2600);
  }

  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function linkify(escaped) {
    return escaped.replace(/(https?:\/\/[^\s<]+)/g, function (url) {
      return '<a href="' + url + '" target="_blank" rel="noopener noreferrer">' + url + "</a>";
    });
  }

  function fmtTime(ts) {
    var d = new Date(ts * 1000);
    return d.toLocaleTimeString("ar", { hour: "2-digit", minute: "2-digit" });
  }

  function fmtDay(ts) {
    var d = new Date(ts * 1000);
    return d.toLocaleDateString("ar", { weekday: "long", day: "numeric", month: "long" });
  }

  async function api(path, opts) {
    var res = await fetch(path, Object.assign({
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
    }, opts || {}));
    var data = null;
    try { data = await res.json(); } catch (e) { /* ignore */ }
    if (!res.ok || !data || data.ok === false) {
      var err = new Error(data && data.message ? data.message : "خطأ " + res.status);
      err.code = data && data.error;
      err.status = res.status;
      throw err;
    }
    return data;
  }

  function avatarEl(user, extraCls) {
    var span = document.createElement("span");
    span.className = "avatar " + (extraCls || "");
    span.style.background = user.color || "#d10a10";
    span.textContent = (user.username || "?").trim().charAt(0).toUpperCase();
    span.title = user.username;
    return span;
  }

  /* ---------------- sidebar / rooms ---------------- */

  function roomItem(room) {
    var li = document.createElement("li");
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "room-item" + (state.currentRoom === room.id ? " active" : "");
    btn.dataset.roomId = room.id;
    btn.innerHTML =
      '<span class="hash">#</span>' +
      '<span class="rname">' + esc(room.name) + "</span>" +
      (room.is_private ? '<span class="lock" title="غرفة خاصة">🔒</span>' : "") +
      '<span class="badge">' + (room.members_count || 0) + "</span>";
    btn.addEventListener("click", function () { openRoom(room.id); });
    li.appendChild(btn);
    return li;
  }

  async function loadRooms() {
    var data = await api("/api/rooms");
    state.rooms = data.mine.concat(data.public);
    renderRooms(data);
  }

  function renderRooms(data) {
    var mineUl = $("rooms-mine");
    var pubUl = $("rooms-public");
    mineUl.innerHTML = "";
    pubUl.innerHTML = "";
    data.mine.forEach(function (r) { mineUl.appendChild(roomItem(r)); });
    data.public.forEach(function (r) {
      if (!r.is_member) pubUl.appendChild(roomItem(r));
    });
    if (!mineUl.children.length) {
      mineUl.innerHTML = '<li class="muted" style="padding:4px 10px">لا غرف بعد — أنشئ واحدة!</li>';
    }
    if (!pubUl.children.length) {
      pubUl.innerHTML = '<li class="muted" style="padding:4px 10px">لا غرف عامة متاحة</li>';
    }
  }

  /* ---------------- message rendering ---------------- */

  function roomEls() { return $("messages"); }

  function addDayDividerIfNeeded(ts) {
    var box = roomEls();
    var key = "d" + new Date(ts * 1000).toDateString();
    if (box.dataset.lastDay !== key) {
      box.dataset.lastDay = key;
      var div = document.createElement("div");
      div.className = "day-divider";
      div.textContent = fmtDay(ts);
      box.appendChild(div);
    }
  }

  function renderMessage(msg, opts) {
    opts = opts || {};
    var box = roomEls();
    var empty = $("empty-state");
    if (empty) empty.remove();

    if (msg.type === "system") {
      var sys = document.createElement("div");
      sys.className = "sys-row";
      sys.innerHTML = "<span>" + esc(msg.text) + "</span>";
      box.appendChild(sys);
      return;
    }

    addDayDividerIfNeeded(msg.created_at);

    var row = document.createElement("div");
    var mine = msg.user_id === me.id;
    row.className = "msg-row" + (mine ? " mine" : "");

    var av = avatarEl(msg, "");
    var bubble = document.createElement("div");
    bubble.className = "bubble" + (msg.deleted ? " deleted" : "");
    bubble.dataset.msgId = msg.id;

    if (msg.deleted) {
      bubble.innerHTML = '<span class="author">' + esc(msg.username) + "</span>حُذفت هذه الرسالة";
    } else {
      bubble.innerHTML =
        '<span class="author">' + esc(msg.username) +
        '<span class="time">' + fmtTime(msg.created_at) + "</span></span>" +
        linkify(esc(msg.body));
      if (mine || (state.currentRoomPayload && state.currentRoomPayload.is_owner)) {
        var del = document.createElement("button");
        del.type = "button";
        del.className = "icon-btn";
        del.title = "حذف الرسالة";
        del.textContent = "×";
        del.style.cssText = "width:22px;height:22px;font-size:12px;margin-inline-start:6px;vertical-align:middle;";
        del.addEventListener("click", async function () {
          if (!confirm("حذف الرسالة؟")) return;
          try {
            await api("/api/messages/" + msg.id, { method: "DELETE" });
          } catch (e) { toast(e.message); }
        });
        bubble.appendChild(del);
      }
    }

    if (!mine) row.appendChild(av);
    row.appendChild(bubble);
    box.appendChild(row);
    scrollBottom(opts.scroll === false ? false : true);
  }

  function scrollBottom(force) {
    var box = roomEls();
    if (force || state.atBottom) {
      box.scrollTop = box.scrollHeight;
      $("jump-btn").hidden = true;
    }
  }

  function renderBatch(rows) {
    rows.forEach(function (r) {
      var msg = r.deleted ? Object.assign({}, r, { body: "" }) : r;
      renderMessage(msg, { scroll: false });
    });
    scrollBottom(true);
  }

  /* ---------------- room open/close + SSE ---------------- */

  function setConnState(s, text) {
    var chip = $("conn-chip");
    chip.dataset.state = s;
    chip.textContent = text;
    chip.hidden = s === "idle";
  }

  function closeStream() {
    if (state.es) {
      state.es.close();
      state.es = null;
    }
  }

  function openStream(roomId) {
    closeStream();
    setConnState("connecting", "جاري الاتصال…");
    var es = new EventSource("/api/rooms/" + roomId + "/stream");
    state.es = es;

    es.onopen = function () { setConnState("on", "متصل"); };
    es.onerror = function () {
      if (state.es !== es) return;
      setConnState("off", "انقطع الاتصال — إعادة المحاولة…");
    };

    es.onmessage = function (ev) {
      var event;
      try { event = JSON.parse(ev.data); } catch (e) { return; }
      handleEvent(roomId, event);
    };
  }

  function handleEvent(roomId, event) {
    if (roomId !== state.currentRoom) return;
    switch (event.type) {
      case "hello":
      case "presence":
        updatePresence(event.online);
        break;
      case "new":
        if (event.message.id > state.lastId) {
          state.lastId = event.message.id;
          renderMessage(event.message);
        }
        break;
      case "delete": {
        var el = document.querySelector('.bubble[data-msg-id="' + event.id + '"]');
        if (el) {
          el.classList.add("deleted");
          el.innerHTML = "حُذفت هذه الرسالة";
        }
        break;
      }
      case "typing":
        showTyping(event.user_id, event.username);
        break;
      case "member_joined":
        renderMessage({ type: "system", text: "انضم " + (event.user ? event.user.username : "") + " إلى الغرفة" });
        loadRooms();
        updateRoomMeta(event.online ? event.online.length : null);
        break;
      case "member_left":
        renderMessage({ type: "system", text: "غادر " + event.username + " الغرفة" });
        loadRooms();
        break;
      case "member_kicked":
        if (event.user_id === me.id) {
          toast("تمت إزالتك من الغرفة");
          closeStream();
          resetRoomView();
          loadRooms();
        }
        break;
      case "room_deleted":
        toast("حُذفت الغرفة");
        closeStream();
        resetRoomView();
        loadRooms();
        break;
    }
  }

  function showTyping(userId, username) {
    if (userId === me.id) return;
    var strip = $("typing-strip");
    strip.hidden = false;
    strip.textContent = "✍ " + username + " يكتب…";
    clearTimeout(state.typingTimers[userId]);
    state.typingTimers[userId] = setTimeout(function () {
      strip.hidden = true;
    }, 2500);
  }

  function updatePresence(online) {
    updateRoomMeta(online ? online.length : null);
  }

  function updateRoomMeta(maybeOnline) {
    var meta = $("room-meta");
    if (!state.currentRoomPayload) { meta.textContent = ""; return; }
    var r = state.currentRoomPayload;
    var bits = [];
    bits.push(r.is_private ? "🔒 خاصة" : "عامة");
    if (r.members_count != null) bits.push(r.members_count + " عضو");
    if (maybeOnline != null) bits.push(maybeOnline + " متصل الآن");
    if (r.is_owner) bits.push("أنت المالك");
    meta.textContent = bits.join(" · ");
  }

  async function openRoom(roomId) {
    try {
      var roomData = state.rooms.find(function (r) { return r.id === roomId; });
      if (!roomData) {
        var joined = await api("/api/rooms/" + roomId + "/join", { method: "POST", body: "{}" });
        roomData = joined.room;
      }
      state.currentRoomPayload = roomData;
      state.currentRoom = roomId;
      state.lastId = 0;

      var box = roomEls();
      box.innerHTML = "";
      box.dataset.lastDay = "";

      var data = await api("/api/rooms/" + roomId + "/messages?limit=60");
      var rows = data.messages.slice().reverse();
      if (rows.length) {
        state.lastId = rows[rows.length - 1].id;
        renderBatch(rows);
      } else {
        box.innerHTML = '<div class="sys-row"><span>بداية الغرفة — اكتب أول رسالة 👋</span></div>';
      }

      $("room-title").textContent = roomData.name;
      updateRoomMeta(null);
      $("composer").hidden = false;
      $("leave-btn").hidden = !roomData.is_member || roomData.is_owner;
      $("delete-btn").hidden = !roomData.is_owner;
      $("invite-btn").hidden = !(roomData.is_private && roomData.is_member && roomData.invite_code);
      $("members-btn").hidden = !roomData.is_member;

      document.querySelectorAll(".room-item").forEach(function (el) {
        el.classList.toggle("active", Number(el.dataset.roomId) === roomId);
      });

      closeDrawer();
      openStream(roomId);
      $("composer-input").focus();
      state.atBottom = true;
    } catch (e) {
      toast(e.message);
    }
  }

  function resetRoomView() {
    state.currentRoom = null;
    state.currentRoomPayload = null;
    $("room-title").textContent = "اختر غرفة للبدء";
    $("room-meta").textContent = "";
    $("messages").innerHTML = '<div class="empty-state" id="empty-state">' +
      '<img src="/chat-static/icons/spider.svg" alt="" class="empty-spider">' +
      "<p>لا توجد غرفة مفتوحة<br>اختر غرفة من القائمة أو أنشئ واحدة</p></div>";
    $("composer").hidden = true;
    ["invite-btn", "leave-btn", "delete-btn", "members-btn"].forEach(function (id) {
      $(id).hidden = true;
    });
  }

  /* ---------------- composer ---------------- */

  function initComposer() {
    var form = $("composer");
    var input = $("composer-input");

    input.addEventListener("keydown", function (ev) {
      if (ev.key === "Enter" && !ev.shiftKey) {
        ev.preventDefault();
        form.requestSubmit();
      }
    });

    input.addEventListener("input", function () {
      this.style.height = "auto";
      this.style.height = Math.min(this.scrollHeight, 140) + "px";
      if (state.currentRoom) {
        fetch("/api/rooms/" + state.currentRoom + "/typing", {
          method: "POST", credentials: "same-origin", body: "{}",
          headers: { "Content-Type": "application/json" },
        }).catch(function () { /* noop */ });
      }
    });

    form.addEventListener("submit", async function (ev) {
      ev.preventDefault();
      if (!state.currentRoom) return;
      var body = input.value.trim();
      if (!body) return;
      input.value = "";
      input.style.height = "auto";
      try {
        var res = await api("/api/rooms/" + state.currentRoom + "/messages", {
          method: "POST",
          body: JSON.stringify({ body: body }),
        });
        if (res.message.id > state.lastId) {
          state.lastId = res.message.id;
          renderMessage(res.message);
        }
      } catch (e) {
        input.value = body;
        toast(e.message);
      }
    });
  }

  /* ---------------- modals ---------------- */

  function openModal(id) { $(id).hidden = false; }
  function closeModal(id) { $(id).hidden = true; }

  document.querySelectorAll("[data-close]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      btn.closest(".modal").hidden = true;
    });
  });

  document.querySelectorAll(".modal").forEach(function (m) {
    m.addEventListener("click", function (ev) {
      if (ev.target === m) m.hidden = true;
    });
  });

  function initNewRoomModal() {
    $("new-room-btn").addEventListener("click", function () {
      $("msg-new-room").hidden = true;
      $("new-room-name").value = "";
      $("new-room-private").checked = false;
      openModal("modal-new");
      $("new-room-name").focus();
    });

    $("create-room-btn").addEventListener("click", async function () {
      var name = $("new-room-name").value.trim();
      var isPrivate = $("new-room-private").checked;
      try {
        var res = await api("/api/rooms", {
          method: "POST",
          body: JSON.stringify({ name: name, is_private: isPrivate }),
        });
        closeModal("modal-new");
        await loadRooms();
        await openRoom(res.room.id);
        if (isPrivate && res.room.invite_code) {
          $("invite-link").value = baseUrl + "/chat?invite=" + res.room.invite_code;
          openModal("modal-invite");
        }
      } catch (e) {
        showInline($("msg-new-room"), e.message);
      }
    });
  }

  function showInline(el, text, kind) {
    el.hidden = false;
    el.textContent = text;
    el.className = "msg " + (kind || "");
  }

  function initMembersModal() {
    $("members-btn").addEventListener("click", async function () {
      if (!state.currentRoom) return;
      try {
        var res = await api("/api/rooms/" + state.currentRoom + "/members");
        var ul = $("members-list");
        ul.innerHTML = "";
        $("members-count").textContent = "(" + res.members.length + ")";
        res.members.forEach(function (m) {
          var li = document.createElement("li");
          li.appendChild(avatarEl(m));
          var name = document.createElement("span");
          name.textContent = m.username;
          li.appendChild(name);
          if (m.id === state.currentRoomPayload.owner_id) {
            var tag = document.createElement("span");
            tag.className = "owner-tag";
            tag.textContent = "المالك";
            li.appendChild(tag);
          }
          if (state.currentRoomPayload.is_owner && m.id !== me.id) {
            var kick = document.createElement("button");
            kick.type = "button";
            kick.className = "kick-btn";
            kick.textContent = "طرد";
            kick.addEventListener("click", async function () {
              if (!confirm("طرد " + m.username + "؟")) return;
              try {
                await api("/api/rooms/" + state.currentRoom + "/members/" + m.id + "/kick", { method: "POST", body: "{}" });
                li.remove();
              } catch (e) { toast(e.message); }
            });
            li.appendChild(kick);
          }
          ul.appendChild(li);
        });
        openModal("modal-members");
      } catch (e) { toast(e.message); }
    });
  }

  function initInviteModal() {
    $("invite-btn").addEventListener("click", function () {
      if (state.currentRoomPayload && state.currentRoomPayload.invite_code) {
        $("invite-link").value = baseUrl + "/chat?invite=" + state.currentRoomPayload.invite_code;
      }
      openModal("modal-invite");
    });

    $("invite-copy").addEventListener("click", function () {
      var input = $("invite-link");
      input.select();
      try {
        navigator.clipboard.writeText(input.value).then(
          function () { toast("نُسخ رابط الدعوة ✓"); },
          function () { document.execCommand("copy"); toast("نُسخ رابط الدعوة ✓"); }
        );
      } catch (e) {
        document.execCommand("copy");
        toast("نُسخ رابط الدعوة ✓");
      }
    });

    $("invite-reset").addEventListener("click", async function () {
      if (!state.currentRoom) return;
      try {
        var res = await api("/api/rooms/" + state.currentRoom + "/invite/reset", { method: "POST", body: "{}" });
        state.currentRoomPayload.invite_code = res.invite_code;
        $("invite-link").value = baseUrl + "/chat?invite=" + res.invite_code;
        toast("تم توليد رابط جديد ✓");
      } catch (e) { toast(e.message); }
    });
  }

  /* ---------------- misc UI ---------------- */

  function openDrawer() {
    $("sidebar").classList.add("open");
    $("sidebar-scrim").classList.add("show");
  }

  function closeDrawer() {
    $("sidebar").classList.remove("open");
    $("sidebar-scrim").classList.remove("show");
  }

  function initChrome() {
    $("burger").addEventListener("click", openDrawer);
    $("sidebar-scrim").addEventListener("click", closeDrawer);

    $("logout-btn").addEventListener("click", function () {
      fetch("/api/logout", { method: "POST", credentials: "same-origin" })
        .then(function () { window.location.href = "/login"; });
    });

    $("leave-btn").addEventListener("click", async function () {
      if (!state.currentRoom) return;
      if (!confirm("مغادرة الغرفة؟")) return;
      try {
        await api("/api/rooms/" + state.currentRoom + "/leave", { method: "POST", body: "{}" });
        closeStream();
        resetRoomView();
        loadRooms();
      } catch (e) { toast(e.message); }
    });

    $("delete-btn").addEventListener("click", async function () {
      if (!state.currentRoom) return;
      if (!confirm("حذف الغرفة نهائياً مع كل رسائلها؟")) return;
      try {
        await api("/api/rooms/" + state.currentRoom, { method: "DELETE" });
        closeStream();
        resetRoomView();
        loadRooms();
      } catch (e) { toast(e.message); }
    });

    var box = $("messages");
    box.addEventListener("scroll", function () {
      var nearBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 60;
      state.atBottom = nearBottom;
      if (nearBottom) $("jump-btn").hidden = true;
    });

    $("jump-btn").addEventListener("click", function () {
      scrollBottom(true);
    });

    var meAvatar = $("me-avatar");
    meAvatar.style.background = me.color;
    meAvatar.textContent = me.username.charAt(0).toUpperCase();

    document.addEventListener("visibilitychange", function () {
      if (!document.hidden && state.currentRoom) {
        api("/api/rooms/" + state.currentRoom + "/messages?limit=1")
          .then(function (res) {
            if (res.messages.length) {
              var latest = res.messages[0];
              if (latest.id > state.lastId) {
                return api("/api/rooms/" + state.currentRoom + "/messages?limit=30").then(function (full) {
                  var rows = full.messages.filter(function (m) { return m.id > state.lastId; }).reverse();
                  rows.forEach(function (r) {
                    if (r.id > state.lastId) state.lastId = r.id;
                    renderMessage(r);
                  });
                });
              }
            }
          })
          .catch(function () { /* noop */ });
      }
    });

    if (isEmbed) {
      $("embed-close").addEventListener("click", function () {
        try { window.parent.postMessage({ type: "venom-chat-close" }, "*"); } catch (e) { /* noop */ }
      });
    }
  }

  /* ---------------- invite auto-join ---------------- */

  async function handleInvite() {
    if (!inviteCode) return;
    try {
      var res = await api("/api/join-invite", {
        method: "POST",
        body: JSON.stringify({ code: inviteCode }),
      });
      await loadRooms();
      openRoom(res.room.id);
    } catch (e) {
      toast(e.message);
    }
  }

  /* ---------------- boot ---------------- */

  async function boot() {
    try {
      var meRes = await api("/api/me");
      me = meRes.user;
    } catch (e) {
      window.location.href = "/login";
      return;
    }

    initChrome();
    initComposer();
    initNewRoomModal();
    initMembersModal();
    initInviteModal();
    await loadRooms();

    if (inviteCode) {
      await handleInvite();
    } else if (state.rooms.length) {
      var firstMine = document.querySelector("#rooms-mine .room-item");
      if (firstMine) openRoom(Number(firstMine.dataset.roomId));
    }
  }

  boot();
})();
