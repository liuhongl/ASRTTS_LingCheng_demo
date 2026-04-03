(function () {
  "use strict";

  const $ = function (sel) {
    return document.querySelector(sel);
  };

  const state = {
    messages: [],
    defaultModel: "",
    sending: false,
  };

  function toast(msg, type) {
    const el = $("#toast");
    el.textContent = msg;
    el.className = "show " + (type || "info");
    clearTimeout(el._t);
    el._t = setTimeout(function () {
      el.className = "";
    }, 6000);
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
      var detail =
        data && typeof data.detail === "string"
          ? data.detail
          : data && data.detail
            ? JSON.stringify(data.detail)
            : text || res.statusText;
      throw new Error(detail || "请求失败 " + res.status);
    }
    return data;
  }

  function renderThread() {
    const thread = $("#thread");
    thread.innerHTML = "";
    if (!state.messages.length) {
      thread.innerHTML =
        '<div class="thread-empty">还没有消息。在下方输入内容并发送，即开始多轮对话（每轮会把<strong>完整历史</strong>发给模型）。</div>';
      return;
    }
    state.messages.forEach(function (m) {
      const div = document.createElement("div");
      div.className = "msg " + (m.role === "user" ? "user" : "assistant");
      var who = m.role === "user" ? "你" : "助手";
      div.innerHTML =
        '<div class="who">' +
        who +
        "</div><div class=\"body\"></div>";
      div.querySelector(".body").textContent = m.content;
      thread.appendChild(div);
    });
    thread.scrollTop = thread.scrollHeight;
  }

  function setSending(on) {
    state.sending = on;
    $("#btn-send").disabled = on;
    $("#input-user").disabled = on;
  }

  async function loadConfig() {
    try {
      const cfg = await fetchJson("/api/chat/config");
      state.defaultModel = cfg.default_model || "";
      $("#model").placeholder = state.defaultModel || "qwen-plus";
      var pill = $("#key-pill");
      var provider = cfg.llm_provider || "openai";
      var isQianwen = provider === "qianwen";
      var keyOk = isQianwen ? cfg.dashscope_configured : cfg.openai_configured;
      var keyName = isQianwen ? "DASHSCOPE_API_KEY" : "OPENAI_API_KEY";
      var providerLabel = isQianwen ? "千问 DashScope" : "OpenAI";
      if (keyOk) {
        pill.textContent = "已配置 " + keyName + "（" + providerLabel + "）";
        pill.className = "pill ok";
      } else {
        pill.textContent = "未配置 " + keyName + "，无法对话";
        pill.className = "pill warn";
      }
    } catch (e) {
      toast(e.message || String(e), "error");
    }
  }

  async function loadScenarioOptions() {
    try {
      const list = await fetchJson("/api/scenarios");
      const sel = $("#scenario-preset");
      sel.innerHTML = '<option value="custom">自定义（不覆盖当前编辑）</option>';
      list.forEach(function (item) {
        var opt = document.createElement("option");
        opt.value = item.key;
        opt.textContent = item.title + "（" + item.key + "）";
        sel.appendChild(opt);
      });
    } catch (e) {
      toast("加载场景列表失败：" + (e.message || e), "error");
    }
  }

  $("#scenario-preset").addEventListener("change", async function () {
    var key = this.value;
    if (key === "custom") return;
    try {
      const data = await fetchJson("/api/chat/system-preset/" + encodeURIComponent(key));
      $("#system-prompt").value = data.system_prompt || "";
      toast("已载入场景「" + key + "」对应的系统提示词", "info");
    } catch (e) {
      toast(e.message || String(e), "error");
    }
  });

  $("#btn-clear-thread").addEventListener("click", function () {
    if (state.sending) return;
    state.messages = [];
    renderThread();
    toast("已清空对话，系统提示词保留", "info");
  });

  $("#form-send").addEventListener("submit", async function (ev) {
    ev.preventDefault();
    if (state.sending) return;
    var text = $("#input-user").value.trim();
    if (!text) {
      toast("请输入内容", "error");
      return;
    }
    var sys = $("#system-prompt").value.trim();
    var modelVal = $("#model").value.trim();

    state.messages.push({ role: "user", content: text });
    $("#input-user").value = "";
    renderThread();
    setSending(true);

    var payload = {
      system_prompt: sys.length ? sys : null,
      messages: state.messages.map(function (m) {
        return { role: m.role, content: m.content };
      }),
    };
    if (modelVal) payload.model = modelVal;

    try {
      const reply = await fetchJson("/api/chat/turn", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      state.messages.push({ role: "assistant", content: reply.content || "" });
      renderThread();
    } catch (e) {
      state.messages.pop();
      renderThread();
      toast(e.message || String(e), "error");
    } finally {
      setSending(false);
    }
  });

  $("#input-user").addEventListener("keydown", function (ev) {
    if (ev.key === "Enter" && !ev.shiftKey) {
      ev.preventDefault();
      $("#form-send").requestSubmit();
    }
  });

  renderThread();
  loadConfig();
  loadScenarioOptions();
})();
