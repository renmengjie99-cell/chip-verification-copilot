(function () {
  'use strict';

  const RUN_KEY = 'chip_copilot_run_id';
  const MAX_UPLOAD_BYTES = 1024 * 1024;

  const $ = (sel, root) => (root || document).querySelector(sel);

  const ICONS = {
    file: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"></path><path d="M14 3v5h5"></path></svg>',
    cause: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"></circle><path d="M12 8v5"></path><path d="M12 16.5h.01"></path></svg>',
    fix: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L4 17l3 3 5.3-5.3a4 4 0 0 0 5.4-5.4l-2.4 2.4-2.5-.5-.5-2.5z"></path></svg>',
    tests: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 3h6"></path><path d="M10 3v6l-5 9a2 2 0 0 0 1.8 3h10.4a2 2 0 0 0 1.8-3l-5-9V3"></path><path d="M7.5 15h9"></path></svg>'
  };

  const state = {
    config: null,
    samples: [],
    selectedSampleId: null,
    uploadFile: null,
    uploadText: null,
    currentRun: null,
    busy: false,
    deciding: false,
    logCache: new Map(),
    timers: [],
    loadingStep: 1,
    toastTimer: null,
    drawerTimer: null
  };

  const els = {
    modeBadge: $('#modeBadge'),
    sampleList: $('#sampleList'),
    fileInput: $('#fileInput'),
    uploadZone: $('#uploadZone'),
    uploadInfo: $('#uploadInfo'),
    uploadName: $('#uploadName'),
    uploadSize: $('#uploadSize'),
    uploadClear: $('#uploadClear'),
    analyzeBtn: $('#analyzeBtn'),
    viewLogBtn: $('#viewLogBtn'),
    similarList: $('#similarList'),
    similarCount: $('#similarCount'),
    stepper: $('#stepper'),
    alertBar: $('#alertBar'),
    alertText: $('#alertText'),
    retryBtn: $('#retryBtn'),
    emptyState: $('#emptyState'),
    loadingState: $('#loadingState'),
    loadingSub: $('#loadingSub'),
    reportSection: $('#reportSection'),
    confirmModal: $('#confirmModal'),
    modalSummary: $('#modalSummary'),
    modalCancel: $('#modalCancel'),
    modalConfirm: $('#modalConfirm'),
    logDrawerOverlay: $('#logDrawerOverlay'),
    logDrawer: $('#logDrawer'),
    logDrawerTitle: $('#logDrawerTitle'),
    logDrawerClose: $('#logDrawerClose'),
    logContent: $('#logContent'),
    toast: $('#toast')
  };

  // ---------------------------------------------------------------- helpers
  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, function (ch) {
      return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch];
    });
  }

  function fmtSize(bytes) {
    const n = Number(bytes) || 0;
    if (n < 1024) return n + ' B';
    return (n / 1024).toFixed(1) + ' KB';
  }

  function formatTime(ts) {
    if (!ts) return '';
    const d = new Date(Number(ts) * 1000);
    if (isNaN(d.getTime())) return '';
    const pad = function (n) { return String(n).padStart(2, '0'); };
    return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()) + ' ' + pad(d.getHours()) + ':' + pad(d.getMinutes());
  }

  async function api(path, options) {
    const res = await fetch(path, options || {});
    let data = null;
    try { data = await res.json(); } catch (e) { /* ignore */ }
    if (!res.ok) {
      let msg = '请求失败（' + res.status + '）';
      if (data && data.detail) {
        msg = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail);
      }
      throw new Error(msg);
    }
    return data;
  }

  function showToast(msg) {
    if (!els.toast) return;
    els.toast.textContent = msg;
    els.toast.hidden = false;
    requestAnimationFrame(function () { els.toast.classList.add('show'); });
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(function () {
      els.toast.classList.remove('show');
      setTimeout(function () { els.toast.hidden = true; }, 220);
    }, 2300);
  }

  function showAlert(msg, canRetry) {
    els.alertText.textContent = msg;
    els.retryBtn.hidden = !canRetry;
    els.alertBar.hidden = false;
  }
  function hideAlert() { els.alertBar.hidden = true; }

  function showEmpty() { els.emptyState.hidden = false; els.loadingState.hidden = true; els.reportSection.hidden = true; }
  function hideEmpty() { els.emptyState.hidden = true; }
  function showLoading() { els.emptyState.hidden = true; els.loadingState.hidden = false; els.reportSection.hidden = true; }
  function hideLoading() { els.loadingState.hidden = true; }
  function hideReport() { els.reportSection.hidden = true; els.reportSection.innerHTML = ''; }

  // ---------------------------------------------------------------- samples / upload
  function sampleExists(id) {
    return state.samples.some(function (s) { return s.id === id; });
  }

  function renderSamples() {
    if (!state.samples.length) {
      els.sampleList.innerHTML = '<p class="empty-mini">没有找到样例日志。</p>';
      return;
    }
    els.sampleList.innerHTML = state.samples.map(function (s) {
      const selected = !state.uploadFile && s.id === state.selectedSampleId;
      return '<button type="button" class="sample-item ' + (selected ? 'selected' : '') + '" data-id="' + esc(s.id) + '" role="option" aria-selected="' + selected + '">' +
        '<span class="file-ic" aria-hidden="true">' + ICONS.file + '</span>' +
        '<span class="sample-meta"><span class="sample-name">' + esc(s.filename) + '</span><span class="sample-size">' + fmtSize(s.size) + '</span></span>' +
        '<span class="sample-check" aria-hidden="true">✓</span>' +
        '</button>';
    }).join('');
    els.sampleList.querySelectorAll('.sample-item').forEach(function (btn) {
      btn.addEventListener('click', function () {
        if (state.busy) return;
        selectSample(btn.dataset.id);
      });
    });
  }

  function selectSample(id) {
    state.selectedSampleId = id;
    if (state.uploadFile || state.uploadText) resetUpload(false);
    renderSamples();
    updateSourceControls();
  }

  function resetUpload(update) {
    state.uploadFile = null;
    state.uploadText = null;
    if (els.fileInput) els.fileInput.value = '';
    els.uploadInfo.hidden = true;
    if (update !== false) {
      renderSamples();
      updateSourceControls();
    }
  }

  async function handleFile(file) {
    if (!file || state.busy) return;
    const name = file.name || '';
    if (!name.toLowerCase().endsWith('.log')) { showToast('只支持 .log 文件'); return; }
    if (file.size === 0) { showToast('文件为空'); return; }
    if (file.size > MAX_UPLOAD_BYTES) { showToast('文件不能超过 1MB'); return; }
    state.uploadFile = file;
    try { state.uploadText = await file.text(); } catch (e) { state.uploadText = ''; }
    els.uploadName.textContent = name;
    els.uploadSize.textContent = fmtSize(file.size) + ' · 已就绪';
    els.uploadInfo.hidden = false;
    renderSamples();
    updateSourceControls();
    showToast('已选择 ' + name);
  }

  function hasLogSource() {
    if (state.uploadFile && state.uploadText != null) return true;
    if (state.selectedSampleId) return true;
    return !!(state.currentRun && sampleExists(state.currentRun.log_name) && !state.uploadFile);
  }

  function updateSourceControls() {
    els.analyzeBtn.disabled = state.busy || (!state.uploadFile && !state.selectedSampleId);
    if (!state.busy) els.analyzeBtn.innerHTML = '开始分析';
    els.viewLogBtn.disabled = !hasLogSource();
    els.viewLogBtn.title = hasLogSource() ? '查看当前日志原文' : '没有可查看的日志';
  }

  function setBusyUI(busy) {
    state.busy = busy;
    if (busy) {
      els.analyzeBtn.disabled = true;
      els.analyzeBtn.innerHTML = '<span class="spinner"></span>分析中…';
    } else {
      updateSourceControls();
    }
  }

  // ---------------------------------------------------------------- stepper
  function setStepClass(stepEl, cls, dotText) {
    stepEl.classList.remove('done', 'active', 'error', 'rejected', 'success', 'skipped');
    if (cls) stepEl.classList.add(cls);
    const dot = stepEl.querySelector('.dot');
    dot.textContent = dotText || stepEl.dataset.step;
  }

  function resetStepper() {
    els.stepper.querySelectorAll('.step').forEach(function (step) {
      setStepClass(step, '', step.dataset.step);
    });
  }

  function clearTimers() {
    state.timers.forEach(clearTimeout);
    state.timers = [];
  }

  function startStepperAnimation() {
    clearTimers();
    const steps = Array.from(els.stepper.querySelectorAll('.step'));
    const subs = ['正在解析日志事件…', '正在检索相似历史案例…', '正在调用模型生成根因报告…'];
    function activate(idx) {
      state.loadingStep = idx + 1;
      steps.forEach(function (step, i) {
        if (i < idx) setStepClass(step, 'done', '✓');
        else if (i === idx) setStepClass(step, 'active', step.dataset.step);
        else setStepClass(step, '', step.dataset.step);
      });
      els.loadingSub.textContent = subs[idx] || subs[subs.length - 1];
    }
    activate(0);
    state.timers.push(setTimeout(function () { activate(1); }, 650));
    state.timers.push(setTimeout(function () { activate(2); }, 1350));
  }

  function markStepError() {
    clearTimers();
    const steps = Array.from(els.stepper.querySelectorAll('.step'));
    const idx = Math.max(0, Math.min(steps.length - 1, state.loadingStep - 1));
    steps.forEach(function (step, i) {
      if (i < idx) setStepClass(step, 'done', '✓');
      else if (i === idx) setStepClass(step, 'error', '!');
      else setStepClass(step, '', step.dataset.step);
    });
  }

  function applyRunStepper(status) {
    clearTimers();
    const steps = Array.from(els.stepper.querySelectorAll('.step'));
    steps.forEach(function (step, i) {
      const n = i + 1;
      if (status === 'approved') {
        if (n <= 4) setStepClass(step, 'done', '✓');
        else setStepClass(step, 'success', '✓');
      } else if (status === 'rejected') {
        if (n <= 3) setStepClass(step, 'done', '✓');
        else if (n === 4) setStepClass(step, 'rejected', '×');
        else setStepClass(step, 'skipped', '–');
      } else {
        if (n <= 3) setStepClass(step, 'done', '✓');
        else if (n === 4) setStepClass(step, 'active', '4');
        else setStepClass(step, '', '5');
      }
    });
  }

  // ---------------------------------------------------------------- similar cases
  function resetSimilar(text) {
    els.similarCount.textContent = '';
    els.similarList.innerHTML = '<p class="empty-mini">' + esc(text) + '</p>';
  }

  function renderSimilar(items) {
    const list = Array.isArray(items) ? items : [];
    els.similarCount.textContent = list.length ? 'Top ' + list.length : '';
    if (!list.length) {
      els.similarList.innerHTML = '<p class="empty-mini">没有找到相似历史案例。</p>';
      return;
    }
    els.similarList.innerHTML = list.map(function (item, idx) {
      const c = item.case || {};
      const score = Math.max(0, Math.min(1, Number(item.score) || 0));
      return '<div class="similar-item ' + (idx === 0 ? 'rank-1' : '') + '">' +
        '<div class="similar-top"><span class="case-id">' + esc(c.id || ('H' + (idx + 1))) + '</span>' +
        '<span class="case-code">' + esc(c.error_code || 'UNKNOWN') + '</span>' +
        '<span class="case-score">' + score.toFixed(2) + '</span></div>' +
        '<div class="score-bar" aria-hidden="true"><span style="width:' + Math.max(4, Math.round(score * 100)) + '%"></span></div>' +
        '<p class="case-cause">' + esc(c.root_cause || c.message || '') + '</p>' +
        '<p class="case-comp" title="' + esc(c.component || '') + '">' + esc(c.component || '') + '</p>' +
        '</div>';
    }).join('');
  }

  // ---------------------------------------------------------------- report
  function buildReportHTML(run) {
    const report = run.report || {};
    const causes = Array.isArray(report.root_causes) ? report.root_causes : [];
    const missing = Array.isArray(report.missing_tests) ? report.missing_tests : [];
    const status = run.status || 'awaiting_review';
    const reviewCls = report.needs_human_review ? 'yes' : 'no';
    const reviewText = report.needs_human_review ? '需人工复核：是' : '需人工复核：否';

    let banner = '';
    if (status === 'approved') {
      banner = '<div class="decision-banner approved" id="decisionBanner"><span>已批准并创建工单</span>' +
        '<span class="ticket-pill">' + esc(run.ticket_id || 'TCK-1001') + '</span><span>报告已归档</span></div>';
    } else if (status === 'rejected') {
      banner = '<div class="decision-banner rejected" id="decisionBanner"><span>已拒绝，未创建工单</span>' +
        '<span>报告已保留，可复制或重新分析</span></div>';
    }

    const causesHtml = causes.length ? causes.map(function (c, idx) {
      const conf = Math.max(0, Math.min(1, Number(c.confidence) || 0));
      return '<li class="cause-item ' + (idx === 0 ? 'top' : '') + '">' +
        '<div class="cause-top">' +
        '<span class="cause-rank">' + (idx + 1) + '</span>' +
        '<p class="cause-text">' + esc(c.cause || '') + '</p>' +
        '<span class="cause-conf" title="模型置信度">' + conf.toFixed(2) + '</span>' +
        '</div>' +
        '<div class="conf-bar" aria-hidden="true"><span style="width:' + Math.round(conf * 100) + '%"></span></div>' +
        '<div class="evidence"><span class="evidence-label">证据</span><code>' + esc(c.evidence || '（未提供证据）') + '</code></div>' +
        '</li>';
    }).join('') : '<li class="cause-item"><p class="cause-text">模型未返回根因候选，请人工复核日志。</p></li>';

    const testsHtml = missing.length
      ? '<ul class="test-list">' + missing.map(function (t) { return '<li>' + esc(t) + '</li>'; }).join('') + '</ul>'
      : '<p class="fix-text">暂无补充测试建议。</p>';

    const actionsHtml = status === 'awaiting_review'
      ? '<button id="approveBtn" class="btn success" type="button">✓ 批准并创建工单</button>' +
        '<button id="rejectBtn" class="btn ghost" type="button">仅返回报告（不建单）</button>' +
        '<button id="copyBtn" class="btn ghost fit" type="button">复制报告 Markdown</button>'
      : '<button id="copyBtn" class="btn ghost fit" type="button">复制报告 Markdown</button>';

    const modeLabel = run.demo_mode ? '演示模式（预置回放）' : '真实模式（DeepSeek）';
    const created = formatTime(run.created_at);

    return '<article class="card report-card">' +
      '<div class="report-head">' +
        '<div>' +
          '<div class="eyebrow"><span>分析报告</span><span class="run-id">' + esc(run.run_id || '') + '</span></div>' +
          '<h2>' + esc(report.test_name || '未命名测试') + '</h2>' +
        '</div>' +
        '<div class="report-badges">' +
          '<span class="badge type-badge">' + esc(report.failure_type || 'unknown') + '</span>' +
          '<span class="badge review-badge ' + reviewCls + '">' + reviewText + '</span>' +
        '</div>' +
      '</div>' +
      '<div class="meta-row">' +
        '<span>日志：<strong class="mono">' + esc(run.log_name || '-') + '</strong></span>' +
        '<span>模式：<strong>' + esc(modeLabel) + '</strong></span>' +
        (created ? '<span>时间：<strong>' + esc(created) + '</strong></span>' : '') +
      '</div>' +
      banner +
      '<section class="report-block">' +
        '<h3><span class="block-ic" aria-hidden="true">' + ICONS.cause + '</span>根因候选<span class="count-pill">' + causes.length + ' 条</span></h3>' +
        '<ol class="cause-list">' + causesHtml + '</ol>' +
      '</section>' +
      '<div class="report-grid">' +
        '<section class="report-block">' +
          '<h3><span class="block-ic" aria-hidden="true">' + ICONS.fix + '</span>建议修复</h3>' +
          '<p class="fix-text">' + esc(report.suggested_fix || '暂无修复建议。') + '</p>' +
        '</section>' +
        '<section class="report-block">' +
          '<h3><span class="block-ic" aria-hidden="true">' + ICONS.tests + '</span>建议补充测试<span class="count-pill">' + missing.length + ' 条</span></h3>' +
          testsHtml +
        '</section>' +
      '</div>' +
      '<div class="report-actions">' + actionsHtml + '</div>' +
      '</article>';
  }

  function bindReportActions() {
    const approve = $('#approveBtn');
    const reject = $('#rejectBtn');
    const copy = $('#copyBtn');
    if (approve) approve.addEventListener('click', openConfirmModal);
    if (reject) reject.addEventListener('click', function () { submitDecision(false); });
    if (copy) copy.addEventListener('click', copyReport);
  }

  function renderRun(run) {
    state.currentRun = run;
    hideEmpty();
    hideLoading();
    hideAlert();
    els.reportSection.hidden = false;
    els.reportSection.innerHTML = buildReportHTML(run);
    renderSimilar(run.similar_cases || []);
    applyRunStepper(run.status || 'awaiting_review');
    bindReportActions();
    updateSourceControls();
  }

  // ---------------------------------------------------------------- analysis flow
  async function startAnalysis() {
    if (state.busy) return;
    const file = state.uploadFile;
    const sampleId = state.selectedSampleId;
    if (!file && !sampleId) { showToast('请先选择或上传日志'); return; }

    hideAlert();
    hideReport();
    resetSimilar('正在检索相似历史案例…');
    showLoading();
    setBusyUI(true);
    startStepperAnimation();

    try {
      let run;
      if (file) {
        const fd = new FormData();
        fd.append('file', file, file.name);
        run = await api('/api/triage', { method: 'POST', body: fd });
      } else {
        run = await api('/api/triage', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ sample_id: sampleId })
        });
      }
      clearTimers();
      hideLoading();
      try { localStorage.setItem(RUN_KEY, run.run_id); } catch (e) { /* ignore */ }
      renderRun(run);
      setBusyUI(false);
      showToast('分析完成，等待人工确认');
    } catch (err) {
      clearTimers();
      hideLoading();
      markStepError();
      showEmpty();
      resetSimilar('分析成功后展示 TF-IDF 检索出的 Top-3 相似历史案例。');
      setBusyUI(false);
      showAlert('分析失败：' + err.message, true);
    }
  }

  // ---------------------------------------------------------------- decision
  function openConfirmModal() {
    const run = state.currentRun;
    if (!run || run.status !== 'awaiting_review') return;
    const report = run.report || {};
    const rows = [
      ['日志文件', esc(run.log_name || '-'), true],
      ['测试名称', esc(report.test_name || '-'), false],
      ['失败类型', esc(report.failure_type || 'unknown'), true],
      ['根因候选', ((report.root_causes || []).length) + ' 条', false],
      ['需人工复核', report.needs_human_review ? '是' : '否', false],
      ['工单号', '确认后生成（mock）', false]
    ];
    els.modalSummary.innerHTML = rows.map(function (row) {
      return '<div class="sum-row"><span>' + row[0] + '</span><strong class="' + (row[2] ? 'mono' : '') + '">' + row[1] + '</strong></div>';
    }).join('');
    els.confirmModal.hidden = false;
    els.modalConfirm.focus();
  }

  function closeConfirmModal() {
    els.confirmModal.hidden = true;
  }

  function setDecisionBusy(busy) {
    const a = $('#approveBtn');
    const r = $('#rejectBtn');
    if (a) {
      a.disabled = busy;
      a.innerHTML = busy ? '<span class="spinner"></span>处理中…' : '✓ 批准并创建工单';
    }
    if (r) r.disabled = busy;
  }

  async function submitDecision(approved) {
    const run = state.currentRun;
    if (!run || run.status !== 'awaiting_review' || state.deciding) return;
    state.deciding = true;
    setDecisionBusy(true);
    hideAlert();
    try {
      const res = await api('/api/triage/' + encodeURIComponent(run.run_id) + '/decision', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          approved: approved,
          comment: approved ? 'web 控制台确认建单' : 'web 控制台仅返回报告'
        })
      });
      state.deciding = false;
      const updated = Object.assign({}, run, {
        status: res.status,
        approved: res.approved,
        ticket_id: res.ticket_id,
        comment: res.comment,
        approval_prompt: null
      });
      renderRun(updated);
      showToast(approved ? ('工单已创建：' + (res.ticket_id || 'TCK-1001')) : '已拒绝，未创建工单');
    } catch (err) {
      state.deciding = false;
      setDecisionBusy(false);
      showAlert('提交审批失败：' + err.message, false);
      showToast('提交审批失败');
    }
  }

  async function copyReport() {
    const run = state.currentRun;
    if (!run) return;
    const text = run.markdown || '';
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
      } else {
        throw new Error('clipboard unavailable');
      }
      showToast('已复制 Markdown 报告');
    } catch (e) {
      let ok = false;
      try {
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.select();
        ok = document.execCommand('copy');
        ta.remove();
      } catch (e2) { ok = false; }
      showToast(ok ? '已复制 Markdown 报告' : '复制失败，请手动选择文本');
    }
  }

  // ---------------------------------------------------------------- log drawer
  function highlightLog(text) {
    return String(text || '').split(/\r?\n/).map(function (line) {
      let cls = 'log-line';
      if (/UVM_(ERROR|FATAL)|\b(ERROR|FATAL)\b/.test(line)) cls += ' err';
      else if (/UVM_WARNING|\bWARNING\b/.test(line)) cls += ' warn';
      return '<span class="' + cls + '">' + (esc(line) || ' ') + '</span>';
    }).join('');
  }

  async function openLogDrawer() {
    let title = '日志原文';
    let text = null;
    if (state.uploadFile && state.uploadText != null) {
      title = state.uploadFile.name;
      text = state.uploadText;
    } else {
      let sid = state.selectedSampleId;
      if (!sid && state.currentRun && sampleExists(state.currentRun.log_name)) {
        sid = state.currentRun.log_name;
      }
      if (sid) {
        title = sid;
        if (state.logCache.has(sid)) {
          text = state.logCache.get(sid);
        } else {
          try {
            const data = await api('/api/samples/' + encodeURIComponent(sid));
            text = data.content || '';
            state.logCache.set(sid, text);
          } catch (err) {
            showToast('加载日志失败：' + err.message);
            return;
          }
        }
      }
    }
    if (text == null) { showToast('没有可查看的日志原文'); return; }

    els.logDrawerTitle.textContent = title;
    els.logContent.innerHTML = highlightLog(text);
    clearTimeout(state.drawerTimer);
    els.logDrawer.hidden = false;
    els.logDrawerOverlay.hidden = false;
    requestAnimationFrame(function () { els.logDrawer.classList.add('open'); });
    els.logDrawerClose.focus();
  }

  function closeLogDrawer() {
    els.logDrawer.classList.remove('open');
    state.drawerTimer = setTimeout(function () {
      els.logDrawer.hidden = true;
      els.logDrawerOverlay.hidden = true;
    }, 210);
  }

  // ---------------------------------------------------------------- init / restore
  async function restoreRun() {
    let runId = null;
    try { runId = localStorage.getItem(RUN_KEY); } catch (e) { /* ignore */ }
    if (!runId) return;
    try {
      const run = await api('/api/triage/' + encodeURIComponent(runId));
      if (run.log_name && sampleExists(run.log_name)) {
        state.selectedSampleId = run.log_name;
        state.uploadFile = null;
        state.uploadText = null;
        els.uploadInfo.hidden = true;
        renderSamples();
      } else if (run.log_name) {
        state.selectedSampleId = null;
        renderSamples();
      }
      renderRun(run);
    } catch (err) {
      try { localStorage.removeItem(RUN_KEY); } catch (e) { /* ignore */ }
    }
  }

  function renderModeBadge(cfg) {
    const demo = !!(cfg && cfg.demo_mode);
    els.modeBadge.hidden = false;
    els.modeBadge.textContent = demo ? '演示模式' : '真实模式';
    els.modeBadge.className = 'badge mode-badge ' + (demo ? 'demo' : 'real');
    els.modeBadge.title = demo
      ? '未配置模型 Key 或 DEMO_MODE=1：回放 data/demo_reports.json 预置报告'
      : '调用 DeepSeek 实时分析（' + ((cfg && cfg.model) || 'deepseek-chat') + '）';
  }

  function bindEvents() {
    els.analyzeBtn.addEventListener('click', startAnalysis);
    els.retryBtn.addEventListener('click', startAnalysis);
    els.viewLogBtn.addEventListener('click', openLogDrawer);
    els.uploadClear.addEventListener('click', function (e) {
      e.preventDefault();
      if (state.busy) return;
      resetUpload(true);
    });
    els.fileInput.addEventListener('change', function (e) {
      const f = e.target.files && e.target.files[0];
      if (f) handleFile(f);
    });
    ['dragenter', 'dragover'].forEach(function (evt) {
      els.uploadZone.addEventListener(evt, function (e) {
        e.preventDefault();
        if (!state.busy) els.uploadZone.classList.add('dragover');
      });
    });
    ['dragleave', 'dragend'].forEach(function (evt) {
      els.uploadZone.addEventListener(evt, function (e) {
        e.preventDefault();
        els.uploadZone.classList.remove('dragover');
      });
    });
    els.uploadZone.addEventListener('drop', function (e) {
      e.preventDefault();
      els.uploadZone.classList.remove('dragover');
      const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
      if (f) handleFile(f);
    });
    els.modalCancel.addEventListener('click', closeConfirmModal);
    els.modalConfirm.addEventListener('click', function () {
      closeConfirmModal();
      submitDecision(true);
    });
    els.confirmModal.addEventListener('click', function (e) {
      if (e.target === els.confirmModal) closeConfirmModal();
    });
    els.logDrawerClose.addEventListener('click', closeLogDrawer);
    els.logDrawerOverlay.addEventListener('click', closeLogDrawer);
    document.addEventListener('keydown', function (e) {
      if (e.key !== 'Escape') return;
      if (!els.confirmModal.hidden) closeConfirmModal();
      if (!els.logDrawer.hidden) closeLogDrawer();
    });
  }

  async function init() {
    bindEvents();
    resetStepper();
    try {
      const results = await Promise.all([api('/api/config'), api('/api/samples')]);
      const cfg = results[0];
      const samplesData = results[1];
      state.config = cfg;
      renderModeBadge(cfg);
      state.samples = (samplesData && samplesData.samples) || [];
      if (state.samples.length) state.selectedSampleId = state.samples[0].id;
      renderSamples();
      updateSourceControls();
      await restoreRun();
    } catch (err) {
      showAlert('初始化失败：' + err.message, false);
      updateSourceControls();
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
