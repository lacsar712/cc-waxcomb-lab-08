window.WX = {
  tokenKey: "waxcomb_token",
  me: null,
  getToken() {
    try { return sessionStorage.getItem(this.tokenKey) || ""; } catch (_) { return ""; }
  },
  setToken(token) {
    try {
      if (token) sessionStorage.setItem(this.tokenKey, token);
      else sessionStorage.removeItem(this.tokenKey);
    } catch (_) {}
  },
  isWriter() {
    return !!(this.me && this.me.role === "dispatcher");
  },
  headers(extra) {
    const h = Object.assign({}, extra || {});
    const token = this.getToken();
    if (token) h["X-Waxcomb-Token"] = token;
    return h;
  },
  // 不抛业务错：封签席需要从 400/409 响应里读 block_code/reason 钉标签条
  async callJSON(method, url, body) {
    const opts = { method, credentials: "same-origin", headers: this.headers() };
    if (body !== undefined) {
      opts.headers = this.headers({ "Content-Type": "application/json" });
      opts.body = JSON.stringify(body || {});
    }
    const r = await fetch(url, opts);
    if (r.status === 401) { this.setToken(""); location.href = "/login"; throw new Error("未登录"); }
    const data = await r.json().catch(() => ({}));
    return { status: r.status, ok: r.ok, data };
  },
  wireChrome() {
    const btn = document.getElementById("btn-logout");
    if (btn && !btn.dataset.bound) {
      btn.dataset.bound = "1";
      btn.onclick = async () => {
        try { await this.post("/api/logout", {}); } catch (_) {}
        this.setToken("");
        location.href = "/login";
      };
    }
  },
  async boot(title) {
    this.wireChrome();
    let me = null;
  try { me = await this.get("/api/me"); } catch (_) { me = null; }
    if (!me || !me.user) { location.href = "/login"; return; }
    this.me = me.user;
    const banner = document.getElementById("session-banner");
    if (banner) banner.textContent = me.user.username + " · " + me.user.role + (title ? " · " + title : "");
    if (me.user.role !== "dispatcher") {
      document.querySelectorAll("[data-write-only]").forEach((el) => {
        el.style.opacity = .5;
        el.querySelectorAll("input,button,select").forEach(i => i.disabled = true);
      });
      // 动态渲染的写按钮：按 data-seal-write / data-write-btn 标记统一禁用
      document.querySelectorAll("[data-seal-write],[data-write-btn]").forEach((b) => {
        b.disabled = true; b.title = "观察员只读，无封存写权限";
      });
    }
    this.renderChainHint();
  },
  renderChainHint() {
    const box = document.getElementById("triage-hint");
    if (!box) return;
    this.get("/api/gate/triage").then((data) => {
      if (!data.items || !data.items.length) {
        box.innerHTML = '<span class="chip ok">当前无阻断提示</span>';
        return;
      }
      box.innerHTML = `<p class="muted">共 ${data.count} 条</p><ul class="hint-list">` +
        data.items.slice(0, 20).map(i => {
          const red = i.code && /CONFLICT|RACE|IMMUTABLE|RETURNED|NOT_READY|NOT_DRAFT|ALREADY/.test(String(i.code));
          const cls = red ? "danger" : "warn";
          const codeChip = i.code ? ` <span class="chip ${cls} code-chip">${i.code}</span>` : "";
          return `<li><span class="chip ${cls}">${i.kind}</span> ${i.ref}${codeChip} · ${i.text}</li>`;
        }).join("") + "</ul>";
    }).catch((e) => { box.textContent = e.message || String(e); });
  },
  renderReadiness(el, readiness) {
    if (!el || !readiness) return;
    const cards = (readiness.checks || []).map(c => {
      const tone = c.color || (c.ok ? "ok" : "warn");
      const chipCls = c.ok ? "ok" : (tone === "red" ? "danger" : "warn");
      const code = c.block_code ? `<div class="code-line"><span class="chip ${chipCls} code-chip">${c.block_code}</span></div>` : "";
      return `<div class="readiness-card ${c.ok ? "" : "blocked"} tone-${tone}">` +
        `<div class="status-pill">${c.title}</div>` +
        `<div class="chip ${chipCls}">${c.ok ? "可继续" : (tone === "red" ? "红档拦阻" : "阻断")}</div>` +
        code + `<p class="muted">${c.detail || ""}</p></div>`;
    }).join("");
    const lamp = readiness.seal_lamp ? (() => {
      const l = readiness.seal_lamp;
      const cls = l.ok ? "ok" : (l.color === "red" ? "danger" : "warn");
      return `<div class="seal-lamp-banner chip ${cls}">封签齐套灯：${l.ok ? "绿·可升档" : "红/黄·" + (l.block_code || l.code)} — ${l.reason || ""}</div>`;
    })() : "";
    el.innerHTML = `<p>${readiness.summary_zh || ""}</p>${lamp}<div class="readiness-grid">${cards}</div>`;
  },
  async get(url) {
    const r = await fetch(url, { credentials: "same-origin", headers: this.headers() });
    if (r.status === 401) { this.setToken(""); location.href = "/login"; throw new Error("未登录"); }
    return r.json();
  },
  async post(url, body) {
    const r = await fetch(url, {
      method: "POST", credentials: "same-origin",
      headers: this.headers({ "Content-Type": "application/json" }),
      body: JSON.stringify(body || {})
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || ("HTTP " + r.status));
    return data;
  },
  renderTable(el, rows, prefer) {
    if (!el) return;
    if (!rows || !rows.length) { el.innerHTML = "<p class=\"muted\">暂无数据</p>"; return; }
    const keys = prefer && prefer.length ? [...new Set([...prefer, ...Object.keys(rows[0])])] : Object.keys(rows[0]);
    el.innerHTML = "<table><thead><tr>" + keys.map(k => `<th>${k}</th>`).join("") + "</tr></thead><tbody>" +
      rows.map(r => "<tr>" + keys.map(k => `<td>${r[k] ?? ""}</td>`).join("") + "</tr>").join("") + "</tbody></table>";
  },
  flash(msg, err) {
    const bar = document.getElementById("flash-bar");
    if (!bar) { alert(msg); return; }
    bar.classList.remove("hidden");
    bar.classList.toggle("err", !!err);
    bar.textContent = String(msg && msg.message ? msg.message : msg);
  }
};
WX.wireChrome();
