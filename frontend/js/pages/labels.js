/* 蜂巢脾蜜检 · 标签封签席（LB-景洪-03 激光封签台前）
 *
 * 契约：
 * - 草稿队列每行是「标签条」：读 block_code/block_reason，拒因钉行；
 * - 升封存只走 POST /api/labels/{id}/seal（唯一正式写口，带 session 席位）；
 * - 被拦后计数不增、标签仍草稿，影子/争用入旁证账；
 * - 联读先择标签读轨（label_id），齐套灯按轨裁决，红码上屏；
 * - 正式轨册 / 切流账册只读；旁证影子账与蜡规旁注分轨分色展示。
 */
(function () {
  const $ = (id) => document.getElementById(id);
  const seatKey = "waxcomb_seat";
  let lastCross = { shift: "", labelId: null };
  let openDetailId = null;

  function esc(v) {
    if (v === null || v === undefined) return "";
    return String(v).replace(/[&<>"']/g, (ch) => (
      { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]
    ));
  }

  function lampChip(lamp, code) {
    if (lamp === "green") return '<span class="chip ok">齐套·可升档</span>';
    if (lamp === "red") return `<span class="chip danger">红档拦阻</span>${code ? ` <span class="chip danger code-chip">${esc(code)}</span>` : ""}`;
    return `<span class="chip warn">待闸裁决</span>${code ? ` <span class="chip warn code-chip">${esc(code)}</span>` : ""}`;
  }

  function renderTable(el, rows, cols, emptyText) {
    if (!el) return;
    if (!rows || !rows.length) { el.innerHTML = `<p class="muted">${esc(emptyText || "暂无记录")}</p>`; return; }
    const head = "<thead><tr>" + cols.map((c) => `<th>${esc(c.title)}</th>`).join("") + "</tr></thead>";
    const body = "<tbody>" + rows.map((r) => "<tr>" + cols.map((c) => {
      const v = c.render ? c.render(r) : r[c.key];
      return `<td>${v === null || v === undefined || v === "" ? '<span class="muted">—</span>' : v}</td>`;
    }).join("") + "</tr>").join("") + "</tbody>";
    el.innerHTML = `<div class="table-scroll"><table>${head}${body}</table></div>`;
  }

  function applyWriterState() {
    if (WX.isWriter()) return;
    document.querySelectorAll("[data-seal-write]").forEach((b) => { b.disabled = true; });
  }

  // ---------------------------------------------------------------- 封签台主数据
  async function refreshStation() {
    const res = await WX.callJSON("GET", "/api/labels/seal-station");
    if (!res.ok) throw new Error(res.data.error || ("封签台加载失败 HTTP " + res.status));
    const st = res.data;
    renderSummary(st);
    renderDraftQueue(st.drafts || []);
    renderSealed(st.sealed || []);
    $("summary-box").textContent = JSON.stringify(st.summary || {}, null, 2);
    applyWriterState();
  }

  function renderSummary(st) {
    const s = st.summary || {};
    const by = s.by_status || {};
    const drafts = st.drafts || [];
    const blocked = drafts.filter((d) => d.block_code).length;
    const conflictGroups = (st.tracks || []).filter((g) => g.track_conflict);
    const conflictFills = conflictGroups.map((g) => g.fill_no).join("、");
    $("seal-summary").innerHTML = `
      <span class="stat-tile"><b>${by["草稿"] || 0}</b><span>草稿标签</span></span>
      <span class="stat-tile ok"><b>${by["已封存"] || 0}</b><span>已封存计数</span></span>
      <span class="stat-tile ${blocked ? "bad" : ""}"><b>${blocked}</b><span>已钉拦阻码</span></span>
      <span class="stat-tile ${conflictGroups.length ? "bad" : "ok"}"><b>${conflictGroups.length}</b><span>叠轨冲突窗${conflictFills ? "：" + esc(conflictFills) : ""}</span></span>
      <span class="stat-note muted">已封存计数只在 SEAL_OK 时上涨；拦阻/争用一律不增。</span>`;
  }

  function renderDraftQueue(drafts) {
    const box = $("draft-queue");
    if (!drafts.length) { box.innerHTML = '<p class="muted">草稿队列为空：所有标签均已封存或作废。</p>'; return; }
    box.innerHTML = drafts.map((d) => {
      const code = d.block_code || d.live_code || "";
      const reason = d.block_reason || d.live_reason || "";
      const badge = d.draft_badge || d.draft_imprint || "";
      return `
      <div class="seal-row lamp-${esc(d.lamp || "warn")}" data-label-id="${d.id}">
        <div class="seal-row-main">
          <div class="seal-row-title">
            <span class="label-no">${esc(d.label_no)}</span>
            <span class="chip draft-chip" title="草稿指纹（详情草稿徽）">草稿徽 ${esc(badge)}</span>
            ${lampChip(d.lamp, code)}
          </div>
          <div class="seal-row-meta muted">灌装批 ${esc(d.fill_no)} · 批次码 ${esc(d.batch_code)} · 建档演员 ${esc(d.actor || "—")} · 更新 ${esc(d.updated_at || "—")}</div>
          ${reason ? `<div class="block-reason"><span class="block-tag">拒因钉标签条</span> ${esc(reason)}</div>`
                   : `<div class="block-reason preview muted">裁决预览：${esc((d.sealable ? "齐套且同窗无正式轨，可升封存" : "待闸口裁决"))}</div>`}
        </div>
        <div class="seal-row-actions">
          <button type="button" class="btn-seal" data-seal-write data-seal-id="${d.id}">升封存</button>
          <button type="button" class="btn-detail" data-detail-id="${d.id}">详情·草稿徽</button>
        </div>
      </div>`;
    }).join("");
  }

  function renderSealed(sealed) {
    renderTable($("sealed-register"), sealed, [
      { key: "id", title: "#" },
      { key: "label_no", title: "标签号" },
      { key: "fill_no", title: "灌装批" },
      { key: "batch_code", title: "批次码" },
      { key: "status", title: "状态", render: (r) => '<span class="chip ok">' + esc(r.status) + "</span>" },
      { key: "sealed_at", title: "封存时间" },
      { key: "actor", title: "封存演员" },
      { key: "draft_imprint", title: "封时绑草稿印" },
    ], "正式轨暂无已封存标签");
  }

  // ---------------------------------------------------------------- 详情草稿徽
  async function loadDetail(id) {
    openDetailId = id;
    const box = $("label-detail");
    box.innerHTML = '<p class="muted">加载详情…</p>';
    const res = await WX.callJSON("GET", "/api/labels/" + encodeURIComponent(id));
    if (!res.ok || !res.data.item) { box.innerHTML = `<p class="flash err">${esc(res.data.error || "详情读取失败")}</p>`; return; }
    const it = res.data.item;
    const dec = it.seal_decision || {};
    const lampCls = it.lamp === "green" ? "ok" : (it.lamp === "red" ? "danger" : "warn");
    const fields = [
      ["标签 ID", it.id], ["标签号", it.label_no], ["灌装批", it.fill_no], ["批次码", it.batch_code],
      ["状态", it.status], ["演员", it.actor], ["建档时间", it.created_at], ["更新时间", it.updated_at],
      ["封存时间", it.sealed_at], ["拦阻码", it.block_code], ["拦阻时间", it.blocked_at],
      ["拒因", it.block_reason], ["备注", it.note],
    ];
    box.innerHTML = `
      <div class="detail-head">
        <span class="label-no">${esc(it.label_no)}</span>
        <span class="chip ${it.status === "已封存" ? "ok" : "warn"}">${esc(it.status)}</span>
        <span class="chip draft-chip">草稿徽 / 草稿印：${esc(it.draft_badge || it.draft_imprint || "—")}</span>
        <span class="chip ${lampCls}">裁决灯：${esc(it.lamp || "?")} · ${esc(dec.code || "—")}</span>
      </div>
      <div class="detail-decision ${dec.ok ? "is-ok" : "is-block"}">
        <b>${dec.ok ? "SEAL_OK · 可升封存" : esc(dec.code || "未裁决")}</b>
        <span>${esc(dec.reason || "")}</span>
      </div>
      <div class="table-scroll"><table><tbody>
        ${fields.map(([k, v]) => `<tr><th>${esc(k)}</th><td>${v === null || v === undefined || v === "" ? '<span class="muted">—</span>' : esc(v)}</td></tr>`).join("")}
      </tbody></table></div>
      <div class="row" style="margin-top:10px">
        ${it.status === "草稿" ? `<button type="button" class="btn-seal" data-seal-write data-seal-id="${it.id}">对此标签升封存</button>` : ""}
        <button type="button" class="btn-detail" id="detail-close">收起详情</button>
      </div>`;
    const close = $("detail-close");
    if (close) close.onclick = () => { openDetailId = null; $("label-detail").innerHTML = '<p class="muted">尚未选择标签。</p>'; };
    applyWriterState();
  }

  // ---------------------------------------------------------------- 联读择轨
  function renderTrackPicker(snap, selectedId) {
    const box = $("track-picker");
    const labels = snap.labels || (snap.label ? [snap.label] : []);
    if (!labels.length) { box.innerHTML = '<p class="muted">该班次联读快照未带出标签。</p>'; return; }
    const focusId = selectedId || (snap.label && snap.label.id) || null;
    box.innerHTML = `<span class="track-pick-title">本灌装批标签读轨（升档前须择轨）：</span><div class="track-radios">` +
      labels.map((l) => {
        const stCls = l.status === "已封存" ? "ok" : (l.status === "草稿" ? "warn" : "");
        const checked = String(l.id) === String(focusId) ? "checked" : "";
        const code = l.block_code ? ` <span class="chip danger code-chip">${esc(l.block_code)}</span>` : "";
        return `<label class="track-radio"><input type="radio" name="track-label" value="${l.id}" ${checked} />` +
          `<span class="chip ${stCls}">${esc(l.status)}</span> <b>${esc(l.label_no)}</b> <span class="muted">#${l.id} · ${esc(l.fill_no || "")}</span>${code}</label>`;
      }).join("") + "</div>";
    box.querySelectorAll('input[name="track-label"]').forEach((radio) => {
      radio.onchange = () => runCross(radio.value);
    });
  }

  function renderTrackPanel(snap) {
    const t = snap.label_tracks || {};
    const box = $("track-panel");
    const conflict = t.conflict || t.track_conflict;
    const cls = conflict ? "track-conflict" : (t.sealed_count > 1 ? "track-conflict" : "track-ok");
    const focus = snap.label || {};
    let action = "";
    if (focus && focus.status === "草稿") {
      action = `<button type="button" class="btn-seal" data-seal-write data-seal-focus-id="${focus.id}">对焦点草稿 ${esc(focus.label_no)} 升封存</button>`;
    } else if (focus && focus.status === "已封存") {
      action = `<span class="chip ok">焦点 ${esc(focus.label_no)} 已是正式封存轨，重复升封将返回 LABEL_ALREADY_SEALED/409</span>`;
    }
    box.innerHTML = `
      <div class="track-panel-card ${cls}">
        <div class="track-panel-head">
          <b>读轨裁决 · ${esc(t.fill_no || snap.shift_no || "")}</b>
          <span class="chip ${conflict ? "danger" : "ok"}">${conflict ? "叠轨红档 LABEL_TRACK_CONFLICT" : "同窗封存单轨"}</span>
        </div>
        <div class="track-counts">
          <span>正式轨 <b>${t.sealed_count ?? (t.formal || []).length}</b></span>
          <span>草稿轨 <b>${t.draft_count ?? (t.drafts || []).length}</b></span>
          <span>焦点轨道 <b>${esc(t.selected_track || focus.status || "—")}</b></span>
        </div>
        <div class="track-lists">
          <div><span class="chip ok">formal</span> ${(t.formal || []).map((f) => esc(f.label_no)).join("、") || "<span class='muted'>无</span>"}</div>
          <div><span class="chip warn">draft</span> ${(t.drafts || []).map((d) => esc(d.label_no) + (d.block_code ? "(" + esc(d.block_code) + ")" : "")).join("、") || "<span class='muted'>无</span>"}</div>
        </div>
        <div class="track-action">${action}</div>
      </div>`;
    applyWriterState();
  }

  async function runCross(labelId) {
    const shift = ($("cross-shift").value || "").trim();
    if (!shift) { WX.flash("请输入采蜜班次号", true); return; }
    lastCross = { shift, labelId: labelId || null };
    const url = "/api/gate/snapshot?shift_no=" + encodeURIComponent(shift) +
      (labelId ? "&label_id=" + encodeURIComponent(labelId) : "");
    const res = await WX.callJSON("GET", url);
    if (!res.ok) { WX.flash((res.data && res.data.error) || ("联读失败 HTTP " + res.status), true); return; }
    const snap = res.data;
    renderTrackPicker(snap, labelId);
    renderTrackPanel(snap);
    WX.renderReadiness($("readiness-box"), snap.readiness);
    $("cross-out").textContent = JSON.stringify(snap, null, 2);
  }

  // ---------------------------------------------------------------- 旁证账册
  async function refreshSideLedgers() {
    const [notesR, shadowR, contR, ledgerR] = await Promise.all([
      WX.callJSON("GET", "/api/labels/side-notes"),
      WX.callJSON("GET", "/api/labels/shadow?limit=100"),
      WX.callJSON("GET", "/api/labels/contention?limit=100"),
      WX.callJSON("GET", "/api/labels/ledger?limit=100"),
    ]);
    if (notesR.ok) renderSideNotes(notesR.data.notes || []);
    else $("side-notes").innerHTML = `<p class="flash err">${esc(notesR.data.error || "旁注加载失败")}</p>`;
    if (shadowR.ok) renderTable($("shadow-table"), shadowR.data.items || [], [
      { key: "shadow_no", title: "影子号" }, { key: "letter_no", title: "封存函号(绑草稿印)" },
      { key: "label_no", title: "标签" }, { key: "fill_no", title: "灌装批" },
      { key: "draft_imprint", title: "旁层草稿印" },
      { key: "block_code", title: "拦阻码", render: (r) => `<span class="chip danger code-chip">${esc(r.block_code || "")}</span>` },
      { key: "reason", title: "拒因" }, { key: "session", title: "会话" }, { key: "created_at", title: "时间" },
    ], "暂无旁证影子");
    if (contR.ok) renderTable($("contention-table"), contR.data.items || [], [
      { key: "contend_no", title: "争用痕号" }, { key: "label_no", title: "标签" }, { key: "fill_no", title: "灌装批" },
      { key: "winner", title: "胜者会话/演员", render: (r) => `${esc(r.winner_session || "—")} / ${esc(r.winner_actor || "—")}` },
      { key: "loser", title: "败者会话/演员", render: (r) => `${esc(r.loser_session || "—")} / ${esc(r.loser_actor || "—")}` },
      { key: "loser_code", title: "败者码", render: (r) => `<span class="chip danger code-chip">${esc(r.loser_code || "")}</span>` },
      { key: "created_at", title: "时间" },
    ], "暂无争用痕");
    if (ledgerR.ok) renderTable($("ledger-table"), ledgerR.data.items || [], [
      { key: "ledger_no", title: "切流账册号（封存函）" }, { key: "label_no", title: "标签" }, { key: "fill_no", title: "灌装批" },
      { key: "track", title: "轨", render: (r) => `<span class="chip ok">${esc(r.track || "formal")}</span>` },
      { key: "action", title: "动作" },
      { key: "flow", title: "状态流", render: (r) => `${esc(r.from_status || "—")} → ${esc(r.to_status || "—")}` },
      { key: "session", title: "会话" }, { key: "actor", title: "演员" }, { key: "created_at", title: "时间" },
    ], "账册暂无流水（种子直插的 LB-01 以标签行正式轨为准）");
  }

  function renderSideNotes(notes) {
    const box = $("side-notes");
    if (!notes.length) { box.innerHTML = '<p class="muted">暂无蜡规旁注。</p>'; return; }
    box.innerHTML = '<div class="side-note-list">' + notes.map((n) => {
      const cls = n.track === "formal" ? "note-formal" : (n.color === "red" ? "note-red" : "note-warn");
      const chipCls = n.color === "ok" ? "ok" : (n.color === "red" ? "danger" : "warn");
      return `<div class="side-note ${cls}">
        <div class="side-note-head">
          <span class="chip ${n.track === "formal" ? "ok" : "warn"}">${esc(n.track || "?")}</span>
          <span class="chip ${chipCls}">${esc(n.result || n.color || "")}</span>
          ${n.code ? `<span class="chip ${chipCls} code-chip">${esc(n.code)}</span>` : ""}
          <b>${esc(n.label_no || "—")}</b><span class="muted">${esc(n.fill_no || "")}</span>
        </div>
        <div class="side-note-body">${esc(n.note || "")}${n.draft_imprint ? ` · 草稿印 <code>${esc(n.draft_imprint)}</code>` : ""}${n.letter_no ? ` · 函号 <code>${esc(n.letter_no)}</code>` : ""}</div>
      </div>`;
    }).join("") + "</div>";
  }

  // ---------------------------------------------------------------- 写操作
  function seatName() {
    const input = $("seat-name");
    const v = (input.value || "").trim();
    if (v) { try { sessionStorage.setItem(seatKey, v); } catch (_) {} return v; }
    const saved = (() => { try { return sessionStorage.getItem(seatKey) || ""; } catch (_) { return ""; } })();
    return saved || ("封签席-" + (WX.me ? WX.me.username : "值班"));
  }

  async function doSeal(id, btn) {
    const seat = seatName();
    if (btn) { btn.disabled = true; }
    const res = await WX.callJSON("POST", "/api/labels/" + encodeURIComponent(id) + "/seal", { session: seat, seat });
    if (res.ok && res.data && res.data.ok !== false) {
      const item = res.data.item || {};
      WX.flash(`升封存成功：${item.label_no || "#" + id} 已写正式轨并锁入蜂群切流账册（SEAL_OK · 席位 ${seat}）`, false);
    } else {
      const d = res.data || {};
      const code = d.block_code || d.code || ("HTTP_" + res.status);
      WX.flash(`升封存被拦【${code}】${d.reason || d.error || "封签闸口未放行"}（拒因已钉标签条，计数不增）`, true);
    }
    await refreshAll();
    if (openDetailId === Number(id) || openDetailId === id) await loadDetail(id);
    if (lastCross.shift) await runCross(lastCross.labelId);
  }

  async function refreshAll() {
    await Promise.allSettled([refreshStation(), refreshSideLedgers()]);
  }

  function bind() {
    WX.wireChrome();
    const seatInput = $("seat-name");
    try { seatInput.value = sessionStorage.getItem(seatKey) || ""; } catch (_) {}
    seatInput.addEventListener("change", () => seatName());

    $("btn-refresh").onclick = () => refreshAll().then(() => WX.flash("封签台已刷新", false)).catch((e) => WX.flash(e, true));
    $("btn-cross").onclick = () => runCross(null).catch((e) => WX.flash(e, true));

    // 事件委托：动态渲染的升封存 / 详情按钮
    document.addEventListener("click", (e) => {
      const sealBtn = e.target.closest("[data-seal-id]");
      if (sealBtn) { doSeal(sealBtn.dataset.sealId, sealBtn).catch((err) => WX.flash(err, true)); return; }
      const focusBtn = e.target.closest("[data-seal-focus-id]");
      if (focusBtn) { doSeal(focusBtn.dataset.sealFocusId, focusBtn).catch((err) => WX.flash(err, true)); return; }
      const detailBtn = e.target.closest("[data-detail-id]");
      if (detailBtn) { loadDetail(detailBtn.dataset.detailId).catch((err) => WX.flash(err, true)); }
    });

    $("action-form").onsubmit = async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const body = {};
      fd.forEach((v, k) => { body[k] = v; });
      const res = await WX.callJSON("POST", "/api/labels", body);
      if (res.ok && res.data.item) {
        WX.flash(`草稿标签 ${res.data.item.label_no} 已建档（状态：草稿）；请到草稿条点「升封存」过闸`, false);
        e.target.reset();
        await refreshAll();
      } else {
        const d = res.data || {};
        WX.flash(`建档被拒【${d.block_code || d.code || "HTTP_" + res.status}】${d.reason || d.error || ""}`, true);
      }
    };
  }

  function start() {
    bind();
    setTimeout(async () => {
      try {
        await WX.boot("标签封签席");
        if (!$("seat-name").value && WX.me) $("seat-name").placeholder = "例如 封签席-" + WX.me.username;
        await refreshAll();
        await runCross(null); // 默认联读种子班次 SH-梅林01，立刻点亮叠轨红档
      } catch (e) {
        WX.flash(e, true);
      }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
