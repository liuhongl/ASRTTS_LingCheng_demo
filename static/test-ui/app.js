(function () {
  "use strict";

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  function toast(msg, type) {
    const el = $("#toast");
    el.textContent = msg;
    el.className = "show " + (type || "info");
    clearTimeout(el._t);
    el._t = setTimeout(function () {
      el.classList.remove("show", "error", "success", "info");
    }, 5000);
  }

  async function fetchJson(url, options) {
    const res = await fetch(url, options);
    const text = await res.text();
    let data = null;
    try {
      data = text ? JSON.parse(text) : null;
    } catch (_) {
      data = { raw: text };
    }
    if (!res.ok) {
      const detail =
        data && typeof data.detail === "string"
          ? data.detail
          : data && data.detail
            ? JSON.stringify(data.detail)
            : text || res.statusText;
      throw new Error(detail || "请求失败 " + res.status);
    }
    return data;
  }

  function setHealth(ok, msg) {
    const pill = $("#health-pill");
    pill.classList.remove("ok", "fail", "wait");
    pill.classList.add(ok === true ? "ok" : ok === false ? "fail" : "wait");
    pill.textContent = msg;
  }

  $("#btn-health").addEventListener("click", async function () {
    setHealth(null, "检测中…");
    try {
      const data = await fetchJson("/health");
      if (data && data.status === "ok") {
        setHealth(true, "API 正常");
        toast("健康检查通过", "success");
      } else {
        setHealth(false, "响应异常");
        toast("健康检查：响应格式异常", "error");
      }
    } catch (e) {
      setHealth(false, "不可用");
      toast(e.message || String(e), "error");
    }
  });

  async function loadScenarios() {
    const sel = $("#scenario");
    try {
      const list = await fetchJson("/api/scenarios");
      sel.innerHTML = "";
      list.forEach(function (item) {
        const opt = document.createElement("option");
        opt.value = item.key;
        opt.textContent = item.title + "（" + item.key + "）";
        opt.title = item.description || "";
        sel.appendChild(opt);
      });
      toast("已加载场景列表", "success");
    } catch (e) {
      toast("加载场景失败：" + (e.message || e), "error");
    }
  }

  $("#btn-scenarios").addEventListener("click", loadScenarios);

  let pollTimer = null;

  function stopPoll() {
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  async function refreshStatus() {
    const id = $("#call-id").value.trim();
    if (!id) {
      toast("请先填写或发起外呼获得 call_id", "error");
      return;
    }
    try {
      const data = await fetchJson("/api/call/" + encodeURIComponent(id) + "/status");
      $("#status-json").textContent = JSON.stringify(data, null, 2);
      toast("状态已更新", "success");
    } catch (e) {
      toast(e.message || String(e), "error");
    }
  }

  $("#btn-status").addEventListener("click", refreshStatus);

  $("#poll-toggle").addEventListener("change", function () {
    stopPoll();
    if (this.checked) {
      refreshStatus();
      pollTimer = setInterval(refreshStatus, 3000);
      toast("已开启每 3 秒轮询状态", "info");
    }
  });

  $("#btn-hangup").addEventListener("click", async function () {
    const id = $("#call-id").value.trim();
    if (!id) {
      toast("请填写 call_id", "error");
      return;
    }
    try {
      const data = await fetchJson(
        "/api/call/" + encodeURIComponent(id) + "/hangup",
        { method: "POST" },
      );
      $("#status-json").textContent = JSON.stringify(data, null, 2);
      toast("已请求挂断", "success");
    } catch (e) {
      toast(e.message || String(e), "error");
    }
  });

  $("#btn-list").addEventListener("click", async function () {
    try {
      const list = await fetchJson("/api/calls");
      const tbody = $("#calls-body");
      tbody.innerHTML = "";
      if (!list.length) {
        tbody.innerHTML =
          '<tr><td colspan="5" style="color:var(--muted)">暂无记录（仅当前 API 进程内存）</td></tr>';
        return;
      }
      list.forEach(function (r) {
        const tr = document.createElement("tr");
        tr.innerHTML =
          "<td class=\"mono\">" +
          escapeHtml(r.call_id) +
          "</td><td>" +
          escapeHtml(r.status) +
          "</td><td class=\"mono\">" +
          escapeHtml(r.phone_e164 || "") +
          "</td><td>" +
          escapeHtml(r.scenario || "—") +
          "</td><td><button type=\"button\" class=\"secondary btn-use\" data-id=\"" +
          escapeAttr(r.call_id) +
          "\">填入</button></td>";
        tbody.appendChild(tr);
      });
      $$(".btn-use").forEach(function (btn) {
        btn.addEventListener("click", function () {
          $("#call-id").value = btn.getAttribute("data-id") || "";
          toast("已填入 call_id，可查询状态或挂断", "info");
        });
      });
    } catch (e) {
      toast(e.message || String(e), "error");
    }
  });

  function escapeHtml(s) {
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function escapeAttr(s) {
    return escapeHtml(s).replace(/'/g, "&#39;");
  }

  $("#form-call").addEventListener("submit", async function (ev) {
    ev.preventDefault();
    const phone = $("#phone").value.trim();
    const scenario = $("#scenario").value || null;
    const extra = $("#extra").value.trim() || null;
    const attrsRaw = $("#attributes").value.trim();
    let attributes = null;
    if (attrsRaw) {
      try {
        attributes = JSON.parse(attrsRaw);
        if (attributes !== null && typeof attributes !== "object") {
          throw new Error("必须是 JSON 对象");
        }
      } catch (e) {
        toast("自定义 metadata 不是合法 JSON 对象：" + (e.message || e), "error");
        return;
      }
    }
    const body = {
      phone_e164: phone,
      scenario: scenario,
      extra_prompt: extra,
      attributes: attributes,
    };
    try {
      const data = await fetchJson("/api/call", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      $("#call-id").value = data.call_id;
      $("#last-response").textContent = JSON.stringify(data, null, 2);
      toast("外呼请求已发送，call_id 已填入下方", "success");
      if ($("#poll-toggle").checked) {
        stopPoll();
        refreshStatus();
        pollTimer = setInterval(refreshStatus, 3000);
      }
    } catch (e) {
      toast(e.message || String(e), "error");
    }
  });

  window.addEventListener("beforeunload", stopPoll);

  loadScenarios().catch(function () {});
  setHealth(null, "未检测");
})();
