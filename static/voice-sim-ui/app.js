(function () {
  "use strict";

  const $ = function (s) {
    return document.querySelector(s);
  };
  const $$ = function (s) {
    return Array.from(document.querySelectorAll(s));
  };

  /** 自动分句：约 50ms 一拍 */
  const VAD_MS = 50;
  /** 音量超过阈值连续帧数视为「开始说话」 */
  const VOICE_START_FRAMES = 4;
  /** 静音连续帧数视为「说完一句」 */
  const SILENCE_END_FRAMES = 18;
  /** 能量阈值，可按环境在控制台调 `window.__VOICE_THRESH = 0.035` */
  var SPEECH_RMS_THRESH = 0.028;
  /** TTS 结束后多久再开始听，减轻扬声器回声误触发 */
  const COOLDOWN_AFTER_TTS_MS = 900;

  const state = {
    messages: [],
    recording: false,
    mediaRecorder: null,
    chunks: [],
    stream: null,
    lastTtsUrl: null,
    lastTtsBuf: null,   // ArrayBuffer，供 AudioContext 重播使用
    lastAssistantText: "",
    busy: false,
    autoCallActive: false,
    vadTimer: null,
    audioCtx: null,     // 同时用于 VAD 和 TTS 播放
    vadAnalyser: null,
    autoStream: null,
    autoRecorder: null,
    utteranceRecording: false,
    silenceTicks: 0,
    voiceTicks: 0,
    cooldownUntil: 0,
    skipNextAutoBlob: false,
  };

  /**
   * 确保 AudioContext 已创建并处于运行态。
   * 浏览器自动播放策略要求在用户手势内调用，应在每个按钮 click 处理器最开始调用一次。
   */
  function ensureAudioCtx() {
    if (!state.audioCtx) {
      state.audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    }
    if (state.audioCtx.state === "suspended") {
      state.audioCtx.resume().catch(function () {});
    }
    return state.audioCtx;
  }

  /**
   * 用 AudioContext 解码并播放 ArrayBuffer 音频，绕过浏览器自动播放限制。
   * 返回一个 Promise，解析为拥有 addEventListener("ended") 接口的播放句柄。
   */
  async function playBufferViaCtx(ctx, arrayBuffer) {
    // decodeAudioData 会转移（detach）传入的 Buffer，需先复制一份
    var audioBuf = await ctx.decodeAudioData(arrayBuffer.slice(0));
    var source = ctx.createBufferSource();
    source.buffer = audioBuf;
    source.connect(ctx.destination);
    source.start(0);
    // 返回兼容 waitAudioEnded 的句柄
    return {
      addEventListener: function (event, fn) {
        if (event === "ended") source.onended = fn;
        if (event === "error") { /* AudioContext 播放一般不触发 error */ }
      },
    };
  }

  function toast(msg, ok) {
    const t = $("#toast");
    t.textContent = msg;
    t.className = "show " + (ok ? "ok" : "err");
    clearTimeout(t._x);
    t._x = setTimeout(function () {
      t.className = "";
    }, 7000);
  }

  function setPhase(name) {
    $$(".phase").forEach(function (el) {
      el.classList.remove("on", "done");
      if (el.dataset.p === name) el.classList.add("on");
    });
  }

  function clearPhases() {
    $$(".phase").forEach(function (el) {
      el.classList.remove("on", "done");
    });
  }

  async function fetchJson(url, opt) {
    const r = await fetch(url, opt);
    const txt = await r.text();
    var data = null;
    try {
      data = txt ? JSON.parse(txt) : null;
    } catch (_) {
      data = {};
    }
    if (!r.ok) {
      var d =
        data && typeof data.detail === "string"
          ? data.detail
          : data && data.detail
            ? JSON.stringify(data.detail)
            : txt;
      throw new Error(d || r.statusText);
    }
    return data;
  }

  function esc(s) {
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
  }

  function renderThread() {
    const wrap = $("#thread-wrap");
    const thread = $("#thread");
    const empty = $("#thread-empty");
    if (!state.messages.length) {
      empty.style.display = "block";
      thread.style.display = "none";
      thread.innerHTML = "";
      return;
    }
    empty.style.display = "none";
    thread.style.display = "block";
    thread.innerHTML = state.messages
      .map(function (m) {
        var who = m.role === "user" ? "用户" : "助手";
        var src =
          m.role === "user" && m.source
            ? '<div class="src">来源：' +
              esc(
                m.source === "voice"
                  ? "语音"
                  : m.source === "auto"
                    ? "自动听话"
                    : "键盘",
              ) +
              "</div>"
            : "";
        return (
          '<div class="msg ' +
          (m.role === "user" ? "user" : "assistant") +
          '"><div class="who">' +
          who +
          "</div><div>" +
          esc(m.content) +
          "</div>" +
          src +
          "</div>"
        );
      })
      .join("");
    wrap.scrollTop = wrap.scrollHeight;
  }

  function setPreview(open) {
    const p = $("#preview-panel");
    if (open) p.classList.add("show");
    else p.classList.remove("show");
    setBusy(state.busy);
  }

  function setBusy(on) {
    state.busy = on;
    var prev = $("#preview-panel").classList.contains("show");
    var auto = state.autoCallActive;
    $("#btn-record").disabled = on || prev || state.recording || auto;
    $("#btn-auto-call").disabled = on || prev || state.recording;
    $("#btn-send-text").disabled = on || prev;
    $("#btn-clear").disabled = on;
    $("#text-input").disabled = on || prev;
    $("#btn-preview-send").disabled = on;
    $("#btn-preview-cancel").disabled = on;
  }

  function revokeLastAudio() {
    if (state.lastTtsUrl) {
      URL.revokeObjectURL(state.lastTtsUrl);
      state.lastTtsUrl = null;
    }
    state.lastTtsBuf = null;
  }

  async function playTts(assistantText) {
    revokeLastAudio();
    var sp = await fetch("/api/voice-sim/speech", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: assistantText }),
    });
    if (!sp.ok) {
      var errTxt = await sp.text();
      throw new Error(errTxt || "TTS 失败");
    }
    var buf = await sp.arrayBuffer();
    state.lastTtsBuf = buf;
    state.lastTtsUrl = URL.createObjectURL(new Blob([buf], { type: "audio/mpeg" }));

    var handle;
    var ctx = state.audioCtx;
    if (ctx) {
      // 优先用 AudioContext 解码播放，绕过浏览器自动播放策略
      handle = await playBufferViaCtx(ctx, buf);
    } else {
      // 降级：直接用 Audio 元素（需要在用户手势很近处调用才不被拦截）
      var audio = new Audio(state.lastTtsUrl);
      await audio.play();
      handle = audio;
    }
    $("#btn-replay").disabled = false;
    return handle;
  }

  function waitAudioEnded(audio) {
    return new Promise(function (resolve, reject) {
      audio.addEventListener("ended", function () {
        resolve();
      });
      audio.addEventListener("error", function () {
        reject(new Error("音频播放错误"));
      });
    });
  }

  /**
   * @param {string} userText
   * @param {"voice"|"text"|"auto"} source
   */
  async function runLlmAndTts(userText, source) {
    if (!userText) throw new Error("内容为空");
    setBusy(true);
    clearPhases();
    setPhase("llm");
    $("#status-log").textContent = "模型推理中…";

    var userMsg = { role: "user", content: userText, source: source };
    state.messages.push(userMsg);
    renderThread();

    var sys = $("#system-prompt").value.trim();
    var payload = {
      system_prompt: sys.length ? sys : null,
      messages: state.messages.map(function (m) {
        return { role: m.role, content: m.content };
      }),
    };

    var reply;
    try {
      reply = await fetchJson("/api/chat/turn", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    } catch (e) {
      state.messages.pop();
      renderThread();
      clearPhases();
      setPhase("idle");
      setBusy(false);
      throw e;
    }

    var assistantText = (reply.content || "").trim();
    state.messages.push({ role: "assistant", content: assistantText });
    state.lastAssistantText = assistantText;
    renderThread();

    var waitTtsEnd = state.autoCallActive;

    if ($("#play-tts").checked && assistantText) {
      setPhase("tts");
      $("#status-log").textContent = "合成并播放语音…";
      try {
        var audio = await playTts(assistantText);
        if (waitTtsEnd) {
          await waitAudioEnded(audio);
          state.cooldownUntil = Date.now() + COOLDOWN_AFTER_TTS_MS;
          $("#status-log").textContent =
            "播音结束，冷却 " + Math.round(COOLDOWN_AFTER_TTS_MS / 1000) + " 秒后继续听…";
          await new Promise(function (r) {
            setTimeout(r, COOLDOWN_AFTER_TTS_MS);
          });
        }
      } catch (e) {
        toast("TTS 失败：" + (e.message || e), false);
        $("#status-log").textContent = "模型已回复（文字），TTS 失败。";
        clearPhases();
        setBusy(false);
        return;
      }
    } else {
      $("#btn-replay").disabled = !state.lastTtsUrl;
      $("#status-log").textContent = state.lastTtsUrl
        ? "已生成文字回复（本轮未播 TTS；可点「重播」听上一段助手语音）。"
        : "已生成文字回复（本轮未播 TTS）。";
    }

    clearPhases();
    setPhase("idle");
    if (state.autoCallActive) {
      $("#status-log").textContent = "正在听…（说完一句会自动处理；点「结束通话」停止）";
    } else {
      $("#status-log").textContent =
        "本轮结束。可继续语音、键盘输入，或「重播」上一句助手语音。";
    }
    setBusy(false);
  }

  function computeRms(analyser) {
    var buf = new Uint8Array(analyser.fftSize);
    analyser.getByteTimeDomainData(buf);
    var sum = 0;
    for (var i = 0; i < buf.length; i++) {
      var v = (buf[i] - 128) / 128;
      sum += v * v;
    }
    return Math.sqrt(sum / buf.length);
  }

  function cleanupAutoMic() {
    if (state.autoStream) {
      state.autoStream.getTracks().forEach(function (t) {
        t.stop();
      });
      state.autoStream = null;
    }
    if (state.audioCtx) {
      state.audioCtx.close().catch(function () {});
      state.audioCtx = null;
    }
    state.vadAnalyser = null;
    state.autoRecorder = null;
  }

  function stopAutoCallInternal() {
    state.autoCallActive = false;
    state.utteranceRecording = false;
    state.silenceTicks = 0;
    state.voiceTicks = 0;
    if (state.vadTimer) {
      clearInterval(state.vadTimer);
      state.vadTimer = null;
    }
    if (state.autoRecorder && state.autoRecorder.state !== "inactive") {
      state.skipNextAutoBlob = true;
      try {
        state.autoRecorder.stop();
      } catch (_) {
        state.skipNextAutoBlob = false;
        cleanupAutoMic();
      }
    } else {
      cleanupAutoMic();
    }
    $("#btn-auto-call").textContent = "开始通话（自动听）";
    $("#btn-auto-call").classList.remove("active");
  }

  function vadTick() {
    if (!state.autoCallActive || !state.vadAnalyser) return;
    if (state.busy || $("#preview-panel").classList.contains("show")) return;
    if (Date.now() < state.cooldownUntil) return;

    var th =
      typeof window.__VOICE_THRESH === "number"
        ? window.__VOICE_THRESH
        : SPEECH_RMS_THRESH;
    var rms = computeRms(state.vadAnalyser);
    var speech = rms >= th;

    if (state.utteranceRecording) {
      if (speech) {
        state.silenceTicks = 0;
      } else {
        state.silenceTicks += 1;
        if (state.silenceTicks >= SILENCE_END_FRAMES) {
          finishAutoUtterance();
        }
      }
    } else {
      if (speech) {
        state.voiceTicks += 1;
        state.silenceTicks = 0;
        if (state.voiceTicks >= VOICE_START_FRAMES) {
          startAutoUtteranceRecorder();
        }
      } else {
        state.voiceTicks = 0;
      }
    }
  }

  function startAutoUtteranceRecorder() {
    if (!state.autoStream || state.utteranceRecording || state.busy) return;
    state.voiceTicks = 0;
    state.silenceTicks = 0;
    state.utteranceRecording = true;
    state.chunks = [];
    var mime = "audio/webm;codecs=opus";
    if (!MediaRecorder.isTypeSupported(mime)) mime = "audio/webm";
    try {
      state.autoRecorder = new MediaRecorder(state.autoStream, { mimeType: mime });
    } catch (e) {
      state.utteranceRecording = false;
      toast("无法创建录音：" + (e.message || e), false);
      return;
    }
    state.autoRecorder.ondataavailable = function (e) {
      if (e.data && e.data.size) state.chunks.push(e.data);
    };
    state.autoRecorder.start(100);
    clearPhases();
    setPhase("rec");
    $("#status-log").textContent = "听到你说话，录音中…（停顿时会自动提交）";
  }

  function finishAutoUtterance() {
    if (!state.autoRecorder || !state.utteranceRecording) return;
    state.utteranceRecording = false;
    state.silenceTicks = 0;
    state.voiceTicks = 0;
    var rec = state.autoRecorder;
    state.autoRecorder = null;
    setBusy(true);
    $("#status-log").textContent = "处理本句…";

    rec.onstop = function () {
      if (state.skipNextAutoBlob) {
        state.skipNextAutoBlob = false;
        state.chunks = [];
        cleanupAutoMic();
        setBusy(false);
        return;
      }
      var blob = new Blob(state.chunks, { type: rec.mimeType || "audio/webm" });
      state.chunks = [];
      handleRecordedBlob(blob, "auto");
    };
    try {
      rec.stop();
    } catch (e) {
      setBusy(false);
      state.utteranceRecording = false;
      $("#status-log").textContent = "停止录音失败，请重试。";
    }
  }

  async function handleRecordedBlob(blob, sourceTag) {
    if (!blob.size) {
      clearPhases();
      setPhase("idle");
      setBusy(false);
      if (state.autoCallActive) {
        $("#status-log").textContent = "本句太短，继续听…";
      } else {
        $("#status-log").textContent = "录音过短。";
        toast("没有录到有效音频", false);
      }
      return;
    }

    try {
      setPhase("asr");
      $("#status-log").textContent = "转写中…";
      var fd = new FormData();
      fd.append("file", blob, "utterance.webm");
      fd.append("language", $("#lang").value.trim() || "zh");
      var tr = await fetchJson("/api/voice-sim/transcribe", { method: "POST", body: fd });
      var userText = (tr.text || "").trim();
      if (!userText) {
        clearPhases();
        setPhase("idle");
        setBusy(false);
        $("#status-log").textContent = state.autoCallActive
          ? "没听清，请再说一遍…"
          : "识别为空，请重试。";
        toast("未识别到文字", false);
        return;
      }

      if ($("#edit-before-send").checked) {
        $("#preview-text").value = userText;
        setPreview(true);
        clearPhases();
        setPhase("idle");
        setBusy(false);
        $("#status-log").textContent = "请校对后点「确认」（通话模式会暂停听筒直到你确认或取消）";
        return;
      }

      await runLlmAndTts(userText, sourceTag);
      toast("本轮完成", true);
    } catch (e) {
      clearPhases();
      setPhase("idle");
      toast(e.message || String(e), false);
      $("#status-log").textContent = "出错：" + (e.message || e);
    } finally {
      if (!$("#preview-panel").classList.contains("show")) {
        setBusy(false);
      }
    }
  }

  $("#btn-preview-send").addEventListener("click", async function () {
    var text = $("#preview-text").value.trim();
    if (!text) {
      toast("请先填写或确认识别文字", false);
      return;
    }
    setPreview(false);
    var src = state.autoCallActive ? "auto" : "voice";
    try {
      await runLlmAndTts(text, src);
      toast("本轮完成", true);
    } catch (e) {
      toast(e.message || String(e), false);
      $("#status-log").textContent = "出错：" + (e.message || e);
    }
  });

  $("#btn-preview-cancel").addEventListener("click", function () {
    setPreview(false);
    $("#status-log").textContent = state.autoCallActive
      ? "已取消，继续听…"
      : "已取消本句，可重新录音。";
  });

  $("#btn-record").addEventListener("click", async function () {
    ensureAudioCtx();
    if (state.autoCallActive) {
      toast("请先「结束通话」再用手动录音", false);
      return;
    }
    if (state.busy || $("#preview-panel").classList.contains("show")) return;
    if (state.recording) {
      await stopManualAndProcess();
      return;
    }
    try {
      state.stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      var mime = "audio/webm;codecs=opus";
      if (!MediaRecorder.isTypeSupported(mime)) mime = "audio/webm";
      state.chunks = [];
      state.mediaRecorder = new MediaRecorder(state.stream, { mimeType: mime });
      state.mediaRecorder.ondataavailable = function (e) {
        if (e.data && e.data.size) state.chunks.push(e.data);
      };
      state.mediaRecorder.start(200);
      state.recording = true;
      clearPhases();
      setPhase("rec");
      $("#btn-record").textContent = "停止录音并识别";
      $("#btn-record").classList.add("active");
      $("#status-log").textContent = "录音中…说完后点「停止」。";
    } catch (e) {
      toast("无法访问麦克风：" + (e.message || e), false);
    }
  });

  async function stopManualAndProcess() {
    if (!state.mediaRecorder || !state.recording) return;
    state.recording = false;
    $("#btn-record").classList.remove("active");
    $("#btn-record").textContent = "开始说话（录音）";
    setBusy(true);
    $("#status-log").textContent = "处理录音…";

    var rec = state.mediaRecorder;
    var blob = await new Promise(function (resolve) {
      rec.onstop = function () {
        resolve(new Blob(state.chunks, { type: rec.mimeType || "audio/webm" }));
      };
      rec.stop();
    });
    if (state.stream) {
      state.stream.getTracks().forEach(function (t) {
        t.stop();
      });
      state.stream = null;
    }
    state.mediaRecorder = null;
    state.chunks = [];

    await handleRecordedBlob(blob, "voice");
  }

  $("#btn-auto-call").addEventListener("click", async function () {
    ensureAudioCtx();
    if (state.autoCallActive) {
      stopAutoCallInternal();
      $("#status-log").textContent = "已结束通话。";
      setBusy(false);
      toast("已结束自动通话", true);
      return;
    }
    if (state.recording) {
      toast("请先停止手动录音", false);
      return;
    }
    if (state.busy || $("#preview-panel").classList.contains("show")) return;

    try {
      state.autoStream = await navigator.mediaDevices.getUserMedia({ audio: true });
      // 复用 ensureAudioCtx 创建的 AudioContext（而非重新创建）
      var ctx = ensureAudioCtx();
      var srcN = ctx.createMediaStreamSource(state.autoStream);
      state.vadAnalyser = ctx.createAnalyser();
      state.vadAnalyser.fftSize = 1024;
      srcN.connect(state.vadAnalyser);

      state.autoCallActive = true;
      state.cooldownUntil = 0;
      state.vadTimer = setInterval(vadTick, VAD_MS);
      $("#btn-auto-call").textContent = "结束通话";
      $("#btn-auto-call").classList.add("active");
      $("#status-log").textContent =
        "通话中：直接说话即可，停顿后自动识别并回复。建议戴耳机减少回声。";
      toast("已开始自动听话", true);
    } catch (e) {
      stopAutoCallInternal();
      toast("无法访问麦克风：" + (e.message || e), false);
    }
  });

  $("#btn-send-text").addEventListener("click", async function () {
    ensureAudioCtx();
    if (state.busy || $("#preview-panel").classList.contains("show")) return;
    var text = $("#text-input").value.trim();
    if (!text) {
      toast("请输入文字", false);
      return;
    }
    $("#text-input").value = "";
    try {
      await runLlmAndTts(text, "text");
      toast("本轮完成", true);
    } catch (e) {
      toast(e.message || String(e), false);
      $("#status-log").textContent = "出错：" + (e.message || e);
    }
  });

  $("#text-input").addEventListener("keydown", function (ev) {
    if (ev.key === "Enter" && !ev.shiftKey) {
      ev.preventDefault();
      $("#btn-send-text").click();
    }
  });

  $("#btn-replay").addEventListener("click", async function () {
    ensureAudioCtx();
    if (!state.lastTtsBuf && !state.lastTtsUrl) {
      toast("没有可重播的语音", false);
      return;
    }
    var ctx = state.audioCtx;
    if (ctx && state.lastTtsBuf) {
      try {
        await playBufferViaCtx(ctx, state.lastTtsBuf);
      } catch (e) {
        toast(e.message || "播放失败", false);
      }
    } else if (state.lastTtsUrl) {
      var audio = new Audio(state.lastTtsUrl);
      audio.play().catch(function (e) {
        toast(e.message || "播放失败", false);
      });
    }
  });

  $("#btn-clear").addEventListener("click", function () {
    if (state.busy) return;
    if (state.autoCallActive) stopAutoCallInternal();
    state.messages = [];
    state.lastAssistantText = "";
    revokeLastAudio();
    $("#btn-replay").disabled = true;
    setPreview(false);
    renderThread();
    clearPhases();
    setPhase("idle");
    $("#status-log").textContent = "已清空对话";
  });

  $("#scenario-preset").addEventListener("change", async function () {
    var key = this.value;
    if (key === "custom") return;
    try {
      var data = await fetchJson("/api/chat/system-preset/" + encodeURIComponent(key));
      $("#system-prompt").value = data.system_prompt || "";
      toast("已载入场景「" + key + "」", true);
    } catch (e) {
      toast(e.message || String(e), false);
    }
  });

  async function loadScenarios() {
    try {
      var list = await fetchJson("/api/scenarios");
      var sel = $("#scenario-preset");
      sel.innerHTML = '<option value="custom">— 自定义 —</option>';
      list.forEach(function (item) {
        var opt = document.createElement("option");
        opt.value = item.key;
        opt.textContent = item.title + "（" + item.key + "）";
        sel.appendChild(opt);
      });
    } catch (e) {
      toast("场景列表加载失败", false);
    }
  }

  async function loadCfg() {
    try {
      var c = await fetchJson("/api/voice-sim/config");
      var providerLabel = c.tts_provider === "qianwen" ? "千问 DashScope" : "OpenAI";
      if (c.tts_provider === "qianwen" && !c.dashscope_configured) {
        toast("未配置 DASHSCOPE_API_KEY，TTS 将无法使用", false);
      } else if (c.tts_provider !== "qianwen" && !c.openai_configured) {
        toast("未配置 OPENAI_API_KEY，TTS 将无法使用", false);
      } else if (c.openai_key_suspicious) {
        toast(
          "OPENAI_API_KEY 疑似占位。如已在 .env 配置，请执行 bash scripts/restart_local.sh 重启。",
          false,
        );
      }
      $("#status-log").textContent =
        "转写: " + (c.default_stt_model || "—") +
        " · TTS（" + providerLabel + "）: " + (c.default_tts_model || "—") + "/" + (c.default_tts_voice || "—");
    } catch (e) {
      toast(e.message || String(e), false);
    }
  }

  clearPhases();
  setPhase("idle");
  renderThread();
  setBusy(false);
  loadCfg();
  loadScenarios();
})();
