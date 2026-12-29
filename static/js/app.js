/* ЭлектроЗаказ 1.0.10 — frontend SPA */
(() => {
  const state = {
    token: localStorage.getItem("ez_token") || "",
    user: null,
    tab: "feed",
    orders: [],
    messages: [],
    users: [],
    selectedOrder: null,
    ws: null,
    wsStop: false,
  };

  const $ = (id) => document.getElementById(id);
  const authView = $("authView");
  const appEl = $("app");
  const main = $("main");

  function toast(msg, isErr) {
    const t = $("toast");
    t.textContent = msg;
    t.classList.add("show");
    t.style.background = isErr ? "#991b1b" : "#0f172a";
    setTimeout(() => t.classList.remove("show"), 2800);
  }

  async function api(path, opts = {}) {
    const headers = opts.headers || {};
    if (state.token) headers["Authorization"] = "Bearer " + state.token;
    if (opts.json) {
      headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(opts.json);
    }
    const r = await fetch(path, { ...opts, headers });
    let data = null;
    try { data = await r.json(); } catch (_) {}
    if (!r.ok) {
      const detail = data?.detail || data?.message || r.statusText;
      const err = new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
      err.status = r.status;
      throw err;
    }
    return data;
  }

  function setAuthUI(on) {
    authView.classList.toggle("hidden", on);
    appEl.classList.toggle("hidden", !on);
  }

  function stopWs() {
    state.wsStop = true;
    if (state.ws) {
      try { state.ws.close(); } catch (_) {}
      state.ws = null;
    }
  }

  async function connectWs() {
    stopWs();
    state.wsStop = false;
    if (!state.token || state.user?.must_change_password) return;
    let ticket;
    try {
      const data = await api("/api/auth/ws-ticket", { method: "POST" });
      ticket = data.ticket;
    } catch (e) {
      if (e.status === 401 || e.status === 403) return;
      setTimeout(() => { if (!state.wsStop) connectWs(); }, 5000);
      return;
    }
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${location.host}/ws?ticket=${encodeURIComponent(ticket)}`);
    state.ws = ws;
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.event === "message") {
          if (state.tab === "chat") loadChat();
          else toast("Новое сообщение");
        } else if (msg.event?.startsWith("order")) {
          if (state.tab === "feed" && state.user?.role === "admin") loadFeed();
          else if (["feed", "orders", "mine"].includes(state.tab)) loadOrders();
          toast("Обновление заказа");
        }
      } catch (_) {}
    };
    ws.onclose = (ev) => {
      state.ws = null;
      // 4401/4403 — auth failure: do not reconnect until re-login
      if (ev.code === 4401 || ev.code === 4403 || state.wsStop) return;
      if (!state.token || state.user?.must_change_password) return;
      setTimeout(() => { if (!state.wsStop) connectWs(); }, 4000);
    };
  }

  function showMustChangePassword() {
    setAuthUI(true);
    $("userLabel").textContent = `${state.user.name} · смена пароля`;
    $("fabNew").classList.add("hidden");
    document.querySelectorAll("#nav button").forEach((b) => (b.disabled = true));
    main.innerHTML = `<div class="card form">
      <h3>Обязательная смена пароля</h3>
      <p class="muted">Первый вход с паролем по умолчанию. Задайте новый пароль (не короче 8 символов), иначе работа с заказами недоступна.</p>
      <label>Текущий пароль</label><input type="password" id="pwCur" autocomplete="current-password" />
      <label>Новый пароль</label><input type="password" id="pwNew" autocomplete="new-password" />
      <div id="pwErr" class="error hidden"></div>
      <button class="btn block" id="btnPw" type="button">Сохранить и продолжить</button>
      <button class="btn ghost block" id="btnLogoutMust" type="button" style="margin-top:8px">Выйти</button>
    </div>`;
    $("btnPw").onclick = async () => {
      $("pwErr").classList.add("hidden");
      try {
        const data = await api("/api/auth/change-password", {
          method: "POST",
          json: { current_password: $("pwCur").value, new_password: $("pwNew").value },
        });
        if (data.token) {
          state.token = data.token;
          localStorage.setItem("ez_token", state.token);
        }
        state.user = data.user || (await api("/api/auth/me"));
        document.querySelectorAll("#nav button").forEach((b) => (b.disabled = false));
        toast("Пароль изменён");
        afterLogin(true);
      } catch (e) {
        $("pwErr").textContent = e.message;
        $("pwErr").classList.remove("hidden");
        toast(e.message, true);
      }
    };
    $("btnLogoutMust").onclick = logout;
  }

  function logout() {
    stopWs();
    state.token = "";
    state.user = null;
    state.selectedOrder = null;
    state.tab = "feed";
    localStorage.removeItem("ez_token");
    $("passInput").value = "";
    $("loginError").classList.add("hidden");
    $("regForm").classList.add("hidden");
    $("loginForm").classList.remove("hidden");
    document.querySelectorAll("#nav button").forEach((b) => { b.disabled = false; b.hidden = false; });
    setAuthUI(false);
  }

  $("btnLogin").onclick = async () => {
    $("loginError").classList.add("hidden");
    try {
      const data = await api("/api/auth/login", {
        method: "POST",
        json: { login: $("loginInput").value.trim(), password: $("passInput").value },
      });
      state.token = data.token;
      state.user = data.user;
      localStorage.setItem("ez_token", state.token);
      afterLogin(false);
    } catch (e) {
      $("loginError").textContent = e.message;
      $("loginError").classList.remove("hidden");
    }
  };

  $("showReg").onclick = (e) => {
    e.preventDefault();
    $("loginForm").classList.add("hidden");
    $("regForm").classList.remove("hidden");
    const inv = new URLSearchParams(location.search).get("invite");
    if (inv) $("inviteInput").value = inv;
  };
  $("showLogin").onclick = (e) => {
    e.preventDefault();
    $("regForm").classList.add("hidden");
    $("loginForm").classList.remove("hidden");
  };

  $("btnReg").onclick = async () => {
    $("regError").classList.add("hidden");
    try {
      const data = await api("/api/auth/register", {
        method: "POST",
        json: {
          invite_code: $("inviteInput").value.trim(),
          name: $("regName").value.trim(),
          phone: $("regPhone").value.trim(),
          login: $("regLogin").value.trim(),
          password: $("regPass").value,
          specialization: $("regSpec").value.trim(),
        },
      });
      state.token = data.token;
      state.user = data.user;
      localStorage.setItem("ez_token", state.token);
      afterLogin(false);
    } catch (e) {
      $("regError").textContent = e.message;
      $("regError").classList.remove("hidden");
    }
  };

  function afterLogin(fromPwChange) {
    if (state.user?.must_change_password) {
      showMustChangePassword();
      return;
    }
    setAuthUI(true);
    document.querySelectorAll("#nav button").forEach((b) => (b.disabled = false));
    const mineTab = document.querySelector('#nav [data-tab="mine"]');
    if (mineTab) mineTab.hidden = state.user.role === "admin";
    $("userLabel").textContent = `${state.user.name} · ${state.user.role === "admin" ? "диспетчер" : "электрик"}`;
    $("fabNew").classList.toggle("hidden", state.user.role !== "admin");
    connectWs();
    state.tab = "feed";
    document.querySelectorAll("#nav button").forEach((b) => b.classList.toggle("active", b.dataset.tab === "feed"));
    render();
  }

  async function boot() {
    if (!state.token) {
      setAuthUI(false);
      return;
    }
    try {
      state.user = await api("/api/auth/me");
      afterLogin(false);
    } catch (_) {
      logout();
    }
  }

  document.querySelectorAll("#nav button").forEach((btn) => {
    btn.onclick = () => {
      if (state.user?.must_change_password) return;
      document.querySelectorAll("#nav button").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.tab = btn.dataset.tab;
      state.selectedOrder = null;
      render();
    };
  });

  $("btnTheme").onclick = () => {
    const cur = document.documentElement.getAttribute("data-theme");
    document.documentElement.setAttribute("data-theme", cur === "dark" ? "" : "dark");
  };

  $("fabNew").onclick = () => {
    state.tab = "newOrder";
    render();
  };

  function badgeClass(st) {
    if (st === "done") return "done";
    if (st === "cancelled") return "cancel";
    if (["in_progress", "assigned", "awaiting_confirm"].includes(st)) return "work";
    return "";
  }

  function orderCard(o) {
    const isEl = state.user.role === "electrician";
    const canRespond = isEl && ["new", "has_responses"].includes(o.status);
    const myResp = (o.responses || []).find((r) => r.user_id === state.user.id && r.status === "pending");
    return `<div class="card" data-oid="${o.id}">
      <div style="display:flex;justify-content:space-between;gap:8px;align-items:flex-start">
        <h3>${escapeHtml(o.title)}</h3>
        <span class="badge ${badgeClass(o.status)}">${escapeHtml(o.status_label)}</span>
      </div>
      <div class="meta">${escapeHtml(o.number)} · ${escapeHtml(o.district || "—")}</div>
      <div class="meta">${escapeHtml((o.description || "").slice(0, 120))}</div>
      <div class="price">${formatMoney(o.price)}</div>
      <div class="meta">Откликов: ${o.response_count || 0}${o.assignee ? " · " + escapeHtml(o.assignee.name) : ""}</div>
      <div class="row-btns">
        <button class="btn ghost" data-act="open" data-id="${o.id}">Открыть</button>
        ${canRespond && !myResp ? `<button class="btn ok" data-act="take" data-id="${o.id}">БЕРУ ЗАКАЗ</button>` : ""}
        ${myResp ? `<button class="btn ghost" data-act="withdraw" data-id="${o.id}">Отозвать</button>` : ""}
      </div>
    </div>`;
  }

  async function loadOrders() {
    try {
      const mine = state.tab === "mine";
      state.orders = await api("/api/orders" + (mine ? "?mine=1" : ""));
      // Для электрика «Лента» — только новые заказы, «Заказы» — весь доступный список,
      // «Мои» — только назначенные ему заказы.
      if (state.tab === "feed" && state.user.role === "electrician") {
        state.orders = state.orders.filter((o) => ["new", "has_responses"].includes(o.status));
      }
      renderList();
    } catch (e) {
      toast(e.message, true);
    }
  }

  function feedActionLabel(item) {
    const labels = {
      created: "Создан заказ",
      published: "Заказ опубликован",
      responded: "Новый отклик электрика",
      withdrawn: "Отклик отозван",
      assigned: "Назначен мастер",
      status: "Изменён статус заказа",
    };
    if (item.action === "status" && item.detail) {
      const status = String(item.detail).split(":")[0];
      const statusLabels = {
        assigned: "Назначен мастер",
        in_progress: "В работе",
        awaiting_confirm: "Ожидает подтверждения",
        done: "Выполнен",
        cancelled: "Отменён",
      };
      return `Статус: ${statusLabels[status] || status}`;
    }
    return labels[item.action] || "Обновление заказа";
  }

  async function loadFeed() {
    try {
      const orders = await api("/api/orders");
      const recent = orders.slice(0, 30);
      const histories = await Promise.all(recent.map(async (order) => {
        try {
          const history = await api(`/api/orders/${order.id}/history`);
          return history.map((item) => ({
            ...item,
            order_id: order.id,
            order_number: order.number,
            order_title: order.title,
          }));
        } catch (_) {
          return [];
        }
      }));
      const events = histories.flat().sort((a, b) =>
        String(b.created_at || "").localeCompare(String(a.created_at || ""))
      ).slice(0, 60);
      main.innerHTML = `
        <div class="section-heading">
          <div><h2>Лента событий</h2><p class="muted">Последние изменения по заказам</p></div>
          <span class="section-count">${events.length}</span>
        </div>
        ${events.length ? events.map((item) => `
          <article class="card feed-card">
            <div class="feed-card-head">
              <strong>${escapeHtml(feedActionLabel(item))}</strong>
              <time class="meta">${escapeHtml(item.created_at || "")}</time>
            </div>
            <div class="feed-order-title">${escapeHtml(item.order_number)} · ${escapeHtml(item.order_title)}</div>
            <div class="meta">${escapeHtml(item.user_name || "Система")}</div>
            <button class="btn ghost" type="button" data-feed-open="${item.order_id}">Открыть заказ</button>
          </article>`).join("") : `<div class="card muted">Событий пока нет</div>`}
      `;
      main.querySelectorAll("[data-feed-open]").forEach((btn) => {
        btn.onclick = async () => {
          try {
            state.selectedOrder = await api(`/api/orders/${btn.dataset.feedOpen}`);
            state.tab = "orders";
            document.querySelectorAll("#nav button").forEach((b) => b.classList.toggle("active", b.dataset.tab === "orders"));
            render();
          } catch (e) { toast(e.message, true); }
        };
      });
    } catch (e) {
      toast(e.message, true);
      main.innerHTML = `<div class="card error">${escapeHtml(e.message)}</div>`;
    }
  }

  function renderList() {
    if (state.selectedOrder) return renderOrderDetail(state.selectedOrder);
    main.innerHTML = state.orders.length
      ? state.orders.map(orderCard).join("")
      : `<div class="card muted">Нет заказов</div>`;
    main.querySelectorAll("[data-act]").forEach((btn) => {
      btn.onclick = () => handleOrderAct(btn.dataset.act, +btn.dataset.id);
    });
  }

  async function handleOrderAct(act, id) {
    try {
      if (act === "open") {
        state.selectedOrder = await api(`/api/orders/${id}`);
        render();
        return;
      }
      if (act === "take") {
        await api(`/api/orders/${id}/respond`, { method: "POST", json: { note: "" } });
        toast("Отклик отправлен");
        await loadOrders();
      }
      if (act === "withdraw") {
        await api(`/api/orders/${id}/withdraw`, { method: "POST" });
        toast("Отклик отозван");
        await loadOrders();
      }
    } catch (e) {
      toast(e.message, true);
    }
  }

  async function renderOrderDetail(o) {
    const isAdmin = state.user.role === "admin";
    const isAssignee = o.assigned_to === state.user.id;
    let respHtml = (o.responses || [])
      .map(
        (r) =>
          `<div class="meta">• ${escapeHtml(r.user_name)} — ${r.status}
          ${r.note && isAdmin ? ` <span class="muted">(${escapeHtml(r.note)})</span>` : ""}
          ${isAdmin && r.status === "pending" ? ` <button class="btn ok" data-assign="${r.user_id}" style="padding:4px 8px;font-size:0.75rem">Назначить</button>` : ""}
          </div>`
      )
      .join("") || `<div class="muted">Откликов нет</div>`;

    const photos = (o.photos || [])
      .map((p) => `<img src="/api/files/${p.path}" alt="" />`)
      .join("");

    const specialBlock = isAdmin && o.special_conditions
      ? `<div class="meta">Особые условия (внутр.): ${escapeHtml(o.special_conditions)}</div>` : "";
    const dispBlock = isAdmin && o.dispatcher_comment
      ? `<div class="meta">Комментарий: ${escapeHtml(o.dispatcher_comment)}</div>` : "";

    main.innerHTML = `<div class="card">
      <button class="btn ghost" id="backList">← Назад</button>
      <h3 style="margin-top:10px">${escapeHtml(o.title)}</h3>
      <span class="badge ${badgeClass(o.status)}">${escapeHtml(o.status_label)}</span>
      <div class="meta">${escapeHtml(o.number)}</div>
      <p>${escapeHtml(o.description)}</p>
      <div class="meta">Район: ${escapeHtml(o.district)}</div>
      ${o.address ? `<div class="meta">Адрес: ${escapeHtml(o.address)}</div>` : ""}
      ${o.client_name ? `<div class="meta">Клиент: ${escapeHtml(o.client_name)} ${escapeHtml(o.client_phone)}</div>` : ""}
      ${specialBlock}${dispBlock}
      <div class="price">${formatMoney(o.price)}</div>
      <div class="meta">Комиссия ${o.commission_pct}% (${formatMoney(o.commission_amount)}) · Мастеру ${formatMoney(o.master_pay)}</div>
      <div class="photo-row">${photos}</div>
      <h4>Отклики</h4>
      ${respHtml}
      <div class="row-btns" style="margin-top:12px">
        ${isAssignee && o.status === "assigned" ? `<button class="btn" id="stWork">В работу</button>` : ""}
        ${isAssignee && o.status === "in_progress" ? `<button class="btn" id="stWait">На проверку</button>` : ""}
        ${isAdmin && o.status === "awaiting_confirm" ? `<button class="btn ok" id="stDone">Закрыть (выполнен)</button>` : ""}
        ${isAdmin && !["done","cancelled"].includes(o.status) ? `<button class="btn danger" id="stCancel">Отменить</button>` : ""}
      </div>
      <h4>Переписка по заказу</h4>
      <div class="chat-log" id="orderChat"></div>
      <div class="composer" style="position:static;border:0;padding:8px 0">
        <input id="orderMsg" placeholder="Сообщение…" />
        <button class="btn" id="sendOrderMsg">➤</button>
      </div>
      ${isAdmin || isAssignee ? `<label class="muted" style="font-size:0.8rem">Фото
        <input type="file" id="photoInput" accept="image/jpeg,image/png,image/webp" />
      </label>` : ""}
    </div>`;

    $("backList").onclick = () => { state.selectedOrder = null; render(); };
    main.querySelectorAll("[data-assign]").forEach((btn) => {
      btn.onclick = async () => {
        try {
          state.selectedOrder = await api(`/api/orders/${o.id}/assign`, {
            method: "POST", json: { user_id: +btn.dataset.assign },
          });
          toast("Мастер назначен");
          render();
        } catch (e) { toast(e.message, true); }
      };
    });
    const setSt = async (st) => {
      try {
        state.selectedOrder = await api(`/api/orders/${o.id}/status`, { method: "POST", json: { status: st } });
        render();
      } catch (e) { toast(e.message, true); }
    };
    if ($("stWork")) $("stWork").onclick = () => setSt("in_progress");
    if ($("stWait")) $("stWait").onclick = () => setSt("awaiting_confirm");
    if ($("stDone")) $("stDone").onclick = () => setSt("done");
    if ($("stCancel")) $("stCancel").onclick = () => setSt("cancelled");

    try {
      const msgs = await api(`/api/messages?order_id=${o.id}`);
      const box = $("orderChat");
      box.innerHTML = msgs.map((m) =>
        `<div class="msg ${m.user_id === state.user.id ? "me" : ""}"><div class="who">${escapeHtml(m.user_name)} · ${m.created_at}</div>${escapeHtml(m.body)}</div>`
      ).join("");
    } catch (e) {
      $("orderChat").innerHTML = `<div class="error">${escapeHtml(e.message)}</div>`;
    }
    $("sendOrderMsg").onclick = async () => {
      const body = $("orderMsg").value.trim();
      if (!body) return;
      try {
        await api("/api/messages", { method: "POST", json: { body, order_id: o.id } });
        $("orderMsg").value = "";
        state.selectedOrder = await api(`/api/orders/${o.id}`);
        render();
      } catch (e) { toast(e.message, true); }
    };
    $("orderMsg").addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        $("sendOrderMsg").click();
      }
    });
    const pin = $("photoInput");
    if (pin) {
      pin.onchange = async () => {
        if (!pin.files?.[0]) return;
        const fd = new FormData();
        fd.append("file", pin.files[0]);
        const kind = isAssignee && !isAdmin ? "result" : "object";
        try {
          const r = await fetch(`/api/orders/${o.id}/photos?kind=${kind}`, {
            method: "POST",
            headers: { Authorization: "Bearer " + state.token },
            body: fd,
          });
          const data = await r.json().catch(() => ({}));
          if (!r.ok) throw new Error(data.detail || "Ошибка загрузки");
          toast("Фото загружено");
          state.selectedOrder = await api(`/api/orders/${o.id}`);
          render();
        } catch (e) { toast(e.message, true); }
      };
    }
  }

  function renderNewOrder() {
    main.innerHTML = `<div class="card form">
      <h3>Новый заказ</h3>
      <label>Название работы *</label><input id="oTitle" />
      <label>Описание *</label><textarea id="oDesc"></textarea>
      <label>Район *</label><input id="oDistrict" placeholder="Ленинский, Иркутск" />
      <label>Адрес (видят назначенный и диспетчер)</label><input id="oAddress" />
      <label>Стоимость, ₽ *</label><input id="oPrice" type="number" min="0" step="100" />
      <label>Комиссия, % (0–100)</label><input id="oComm" type="number" min="0" max="100" value="20" />
      <label>Желаемый срок</label><input id="oDue" />
      <label>Имя клиента</label><input id="oClient" />
      <label>Телефон клиента</label><input id="oPhone" />
      <label>Комментарий диспетчера (только вам)</label><textarea id="oComment"></textarea>
      <label>Особые условия (только диспетчеру)</label><textarea id="oSpecial"></textarea>
      <div class="row-btns">
        <button class="btn ghost" id="oDraft">Черновик</button>
        <button class="btn ok" id="oPub">Опубликовать</button>
      </div>
    </div>`;
    const save = async (publish) => {
      try {
        await api("/api/orders", {
          method: "POST",
          json: {
            title: $("oTitle").value.trim(),
            description: $("oDesc").value.trim(),
            district: $("oDistrict").value.trim(),
            address: $("oAddress").value.trim(),
            price: parseFloat($("oPrice").value) || 0,
            commission_pct: parseFloat($("oComm").value),
            due_at: $("oDue").value.trim() || null,
            client_name: $("oClient").value.trim(),
            client_phone: $("oPhone").value.trim(),
            dispatcher_comment: $("oComment").value.trim(),
            special_conditions: $("oSpecial").value.trim(),
            publish,
          },
        });
        toast(publish ? "Опубликовано" : "Черновик сохранён");
        state.tab = "feed";
        document.querySelectorAll("#nav button").forEach((b) => b.classList.toggle("active", b.dataset.tab === "feed"));
        render();
      } catch (e) { toast(e.message, true); }
    };
    $("oDraft").onclick = () => save(false);
    $("oPub").onclick = () => save(true);
  }

  async function loadChat() {
    try {
      state.messages = await api("/api/messages");
      main.innerHTML = `<div class="chat-page">
        <div class="chat-log" id="gChat"></div>
        <div class="composer">
          <input id="gMsg" placeholder="Сообщение в группу…" autocomplete="off" />
          <button class="btn" id="gSend" type="button" aria-label="Отправить сообщение">➤</button>
        </div>
      </div>`;
      const box = $("gChat");
      box.innerHTML = state.messages.map((m) =>
        `<div class="msg ${m.user_id === state.user.id ? "me" : ""}"><div class="who">${escapeHtml(m.user_name)} · ${m.created_at || ""}</div>${escapeHtml(m.body)}</div>`
      ).join("");
      box.scrollTop = box.scrollHeight;
      const send = async () => {
        const body = $("gMsg").value.trim();
        if (!body) return;
        const button = $("gSend");
        button.disabled = true;
        try {
          await api("/api/messages", { method: "POST", json: { body, order_id: null } });
          await loadChat();
        } catch (e) {
          toast(e.message, true);
          button.disabled = false;
        }
      };
      $("gSend").onclick = send;
      $("gMsg").addEventListener("keydown", (e) => {
        if (e.key === "Enter" && !e.shiftKey) {
          e.preventDefault();
          send();
        }
      });
    } catch (e) { toast(e.message, true); }
  }

  async function loadPeople() {
    try {
      state.users = await api("/api/users");
      const isAdmin = state.user.role === "admin";
      main.innerHTML =
        (isAdmin ? `<div class="card"><button class="btn block" id="btnInvite">Создать приглашение</button><div id="inviteBox" class="meta"></div></div>` : "") +
        state.users.map((u) => `<div class="card">
          <strong>${escapeHtml(u.name)}</strong>
          <div class="meta">${u.role === "admin" ? "Диспетчер" : "Электрик"} · ${escapeHtml(u.specialization || "")}</div>
          ${u.phone ? `<div class="meta">${escapeHtml(u.phone)}</div>` : ""}
          ${isAdmin && u.role !== "admin" ? `<button class="btn ghost" data-toggle="${u.id}" data-active="${u.active ? 1 : 0}">${u.active ? "Отключить" : "Включить"}</button>` : ""}
        </div>`).join("");
      if (isAdmin) {
        $("btnInvite").onclick = async () => {
          try {
            const inv = await api("/api/invites", { method: "POST" });
            $("inviteBox").textContent = `Код: ${inv.code} (до ${inv.expires_at}). Ссылка: ${location.origin}/?invite=${inv.code}`;
          } catch (e) { toast(e.message, true); }
        };
        main.querySelectorAll("[data-toggle]").forEach((btn) => {
          btn.onclick = async () => {
            try {
              const active = btn.dataset.active !== "1";
              await api(`/api/users/${btn.dataset.toggle}/active`, { method: "POST", json: { active } });
              loadPeople();
            } catch (e) { toast(e.message, true); }
          };
        });
      }
    } catch (e) { toast(e.message, true); }
  }

  async function loadProfile() {
    let statsHtml = "";
    if (state.user.role === "admin" && !state.user.must_change_password) {
      try {
        const s = await api("/api/stats");
        statsHtml = `<div class="card"><h3>Сводка</h3>
          <div class="meta">Всего: ${s.total} · Новых: ${s.new} · В работе: ${s.in_progress}</div>
          <div class="meta">Выполнено: ${s.done} · Отменено: ${s.cancelled} · Электриков: ${s.electricians_active}</div>
        </div>`;
      } catch (e) {
        statsHtml = `<div class="card error">${escapeHtml(e.message)}</div>`;
      }
    }
    main.innerHTML = `${statsHtml}
      <div class="card">
        <h3>${escapeHtml(state.user.name)}</h3>
        <div class="meta">@${escapeHtml(state.user.login)}</div>
        <h4>Смена пароля</h4>
        <div class="form">
          <label>Текущий пароль</label><input type="password" id="pwCur" />
          <label>Новый пароль (мин. 8)</label><input type="password" id="pwNew" />
          <button class="btn block" id="btnPw" type="button">Сохранить пароль</button>
        </div>
        <button class="btn danger block" id="btnLogout" style="margin-top:12px">Выйти</button>
      </div>
      <div class="card muted" style="font-size:0.8rem">ЭлектроЗаказ 1.0.10</div>`;
    $("btnPw").onclick = async () => {
      try {
        const data = await api("/api/auth/change-password", {
          method: "POST",
          json: { current_password: $("pwCur").value, new_password: $("pwNew").value },
        });
        if (data.token) {
          state.token = data.token;
          localStorage.setItem("ez_token", state.token);
          state.user = data.user;
        }
        toast("Пароль изменён — используйте новую сессию");
        connectWs();
        loadProfile();
      } catch (e) { toast(e.message, true); }
    };
    $("btnLogout").onclick = logout;
  }

  async function render() {
    if (state.user?.must_change_password) {
      showMustChangePassword();
      return;
    }
    $("fabNew").classList.toggle("hidden", state.user?.role !== "admin" || state.tab === "newOrder");
    if (state.tab === "newOrder") return renderNewOrder();
    if (state.tab === "feed" && state.user?.role === "admin") return loadFeed();
    if (state.tab === "chat") return loadChat();
    if (state.tab === "people") return loadPeople();
    if (state.tab === "profile") return loadProfile();
    if (state.selectedOrder) {
      try {
        state.selectedOrder = await api(`/api/orders/${state.selectedOrder.id}`);
        return renderOrderDetail(state.selectedOrder);
      } catch (e) { toast(e.message, true); }
    }
    await loadOrders();
  }

  function escapeHtml(s) {
    return String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }
  function formatMoney(n) {
    return new Intl.NumberFormat("ru-RU", { style: "currency", currency: "RUB", maximumFractionDigits: 0 }).format(n || 0);
  }

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }
  boot();
})();
