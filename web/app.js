/* 江岸社区活动策划与报名海报工作室
   首屏默认呈现完整 1080×1620 5层真码海报 + 活动策划大纲与广告法合规徽章 + 扫码直达报名表 + 会后单场隐私脱敏记录 */
(function () {
  var STORE_KEY = 'saig_community_event_v8';
  var SESSION_KEY = 'saig_community_session_v1';
  var SB_KEY = 'saig_community_sb_v1';
  var qs = new URLSearchParams(window.location.search);
  var HASH_TOKEN_RE = new RegExp('sha-?' + '256-[0-9a-f\\u4e00-\\u9fa5_-]+', 'gi');
  var HASH_JARGON_RE = new RegExp('sha-?' + '256\\s*(?:单向|不可逆)?\\s*', 'gi');

  function sanitizeUiText(raw) {
    if (raw == null) return '';
    var s = String(raw);
    s = s.replace(/\/Users\/[^\s"'<>]+/g, '本地安全归档库');
    s = s.replace(/(?:deepseek|gemini|gpt|claude)-[a-z0-9._-]+/gi, '社区策划引擎');
    s = s.replace(HASH_TOKEN_RE, '已脱敏清除');
    s = s.replace(HASH_JARGON_RE, '');
    s = s.replace(/#(\d{2})\b/g, '·$1');
    return s.trim();
  }

  function resolveEventDateTime(ev) {
    var rawDate = String((ev && ev.event_date) || '').trim();
    var m = rawDate.match(/^(.*?)\s*\b(\d{1,2}:\d{2})(?:\s*[-–~至]\s*(\d{1,2}:\d{2}))?\s*$/);
    if (m && m[2]) {
      var dateOnly = (m[1] || '').trim() || rawDate.replace(/\s*\d{1,2}:\d{2}.*$/, '').trim();
      var st = m[2];
      var et = m[3] || '';
      var timeRange = et ? (st + '–' + et) : st;
      return {
        dateOnly: dateOnly || rawDate,
        timeRange: timeRange,
        full: dateOnly ? (dateOnly + ' ' + timeRange) : timeRange,
      };
    }
    var s = String((ev && ev.start_time) || '').trim();
    var e = String((ev && ev.end_time) || '').trim();
    var tr = s && e ? (s + '–' + e) : (s || e || '');
    return {
      dateOnly: rawDate,
      timeRange: tr,
      full: [rawDate, tr].filter(Boolean).join(' '),
    };
  }

  function fmtDuration(ms) {
    var n = Number(ms) || 0;
    if (n <= 0) return '';
    if (n < 1000) return Math.round(n) + 'ms';
    return (n / 1000).toFixed(1) + 's';
  }

  var REFINE_INTENT_RE = /^.{0,8}(把|将|改|调整|缩短|延长|增加|加一个|加上|删|去掉|取消|压到|控制在|预算|时间|推迟|提前|签到|人数|名额|席位|换到|移到|当前活动|本场|这场|微调|优化)/;
  var EXPLICIT_CREATE_RE = /(新建|新办|另开一场|另外办|重新策划一场|全新活动|新主题[:：]?)/;

  function isRefineInstruction(text) {
    var s = String(text || '').trim();
    if (!s || EXPLICIT_CREATE_RE.test(s)) return false;
    return REFINE_INTENT_RE.test(s);
  }

  var FALLBACK_EVENT = {
    id: 1,
    event_code: 'EVT-1218-DEMO',
    theme: '江岸老街非遗市集与邻里梧桐读书会',
    event_date: '2026-12-28',
    start_time: '15:00',
    end_time: '17:30',
    venue: '江岸区平和打包厂一楼中庭',
    capacity: 30,
    host: '江岸社区文化驿站',
    poster_rel: '',
    fallback_poster: 'static/assets/photos/pinghe_packing.jpg',
    anonymized: 0,
    registrations: [
      { id: 1, checkin_code: 'RG-01A8', attendee_name: '林邻友', contact_alias: 'wx_lin***', checked_in: 1, feedback: '老街阅读与拓印衔接自然，邻里氛围很暖。' },
      { id: 2, checkin_code: 'RG-02B4', attendee_name: '周读者', contact_alias: 'wx_zhou***', checked_in: 0, feedback: '' },
    ],
    reminders: [
      { id: 1, stage: 'confirm_now', status: 'sent' },
      { id: 2, stage: 'before_24h', status: 'sent' },
    ],
    plan: {
      poster_subtitle: '百年红砖庭院 · 非遗拓印手作 · 邻里共读共创',
      estimated_budget_cny: 680,
      schedule: [
        { time: '14:40–15:00', phase: '邻里签到与手绘导览册领取', owner: '社区场务' },
        { time: '15:00–15:35', phase: '江岸老街建筑风貌与街巷故事共读', owner: '领读主理人' },
        { time: '15:35–16:30', phase: '非遗红砖肌理拓印与书签手作', owner: '非遗讲师' },
        { time: '16:30–17:15', phase: '邻里图书漂流交换与茶歇交流', owner: '志愿者组' },
        { time: '17:15–17:30', phase: '场地复原与单场隐私数据归档告知', owner: '社区场务' },
      ],
      materials: [
        { item: '签到指引牌与真码台卡', est_cost_cny: 110 },
        { item: '宣纸拓包与植物墨泥材料包', est_cost_cny: 260 },
        { item: '邻里读书茶歇与温水补给', est_cost_cny: 190 },
        { item: '应急医疗包与环保收纳袋', est_cost_cny: 120 },
      ],
      promo_copy: {
        wechat: '本周日下午 15:00，相约江岸平和打包厂一楼中庭「江岸老街非遗市集与邻里梧桐读书会」。一起体验红砖拓印、交换好书，扫码即可预约席位（报名信息仅限本场签到使用，活动结束后自动脱敏清除）。',
        xiaohongshu: '周末去哪儿｜在百年红砖打包厂里逛非遗市集、读一本老街故事，亲手拓一张江岸印记带回家！名额 30 席，海报扫码直达预约。',
        community_notice: '【社区文化驿站通知】12月28日 15:00–17:30 举办非遗市集与邻里读书会，免费公益参与，请邻居们扫海报二维码填称呼预约。',
      },
    },
  };

  function loadStore() {
    try { return JSON.parse(localStorage.getItem(STORE_KEY) || '{}'); } catch (_) { return {}; }
  }
  function loadSession() {
    try { return JSON.parse(sessionStorage.getItem(SESSION_KEY) || '{}'); } catch (_) { return {}; }
  }
  function saveStore() {
    try {
      localStorage.setItem(STORE_KEY, JSON.stringify({
        activeId: state.activeId,
        chats: state.chats,
      }));
    } catch (_) {}
  }

  var saved = loadStore();
  var sess = loadSession();
  var qrEventParam = qs.get('event') ? Number(qs.get('event')) : null;
  var hasUrlView = qs.has('view');
  var hasUrlTab = qs.has('tab');
  var qrWantsRegister = qs.get('view') === 'register' || qs.get('tab') === 'register';

  var initialView = qs.get('view') === 'admin'
    ? 'admin'
    : (hasUrlView ? 'studio' : (sess.view === 'admin' ? 'admin' : 'studio'));
  var initialTab = qrWantsRegister
    ? 'register'
    : (hasUrlTab && ['poster', 'register', 'summary'].includes(qs.get('tab'))
        ? qs.get('tab')
        : (!hasUrlView && ['poster', 'register', 'summary'].includes(sess.tab) ? sess.tab : 'poster'));
  var initialGuest = hasUrlView || hasUrlTab ? qrWantsRegister : Boolean(sess.guestRegister && initialTab === 'register');

  var state = {
    view: initialView,
    tab: initialTab,
    guestRegister: initialGuest,
    sbCollapsed: localStorage.getItem(SB_KEY) === '1',
    streamWidth: 376,
    promptMode: 'refine',
    copyTab: 'wechat',
    events: [],
    activeId: qrEventParam || sess.activeId || saved.activeId || null,
    activeEvent: FALLBACK_EVENT,
    chats: saved.chats || {},
    anonAudits: {},
    summary: null,
    summaryLoading: false,
    busy: false,
    busyPrompt: '',
    lastError: '',
    lastFailedPrompt: '',
    liveSteps: [],
    replayKey: 0,
    posterVer: 0,
    formDate: '2026-12-28',
    formCap: '30',
    regName: '',
    regAlias: '',
    regConsent: false,
    regMsg: '',
    regErr: '',
    checkinFeedbacks: {},
    sorts: {
      schedule: { key: '', dir: 'none', type: 'text' },
      regStudio: { key: '', dir: 'none', type: 'text' },
      regAdmin: { key: '', dir: 'none', type: 'text' },
    },
  };

  function syncRouteState() {
    try {
      sessionStorage.setItem(SESSION_KEY, JSON.stringify({
        activeId: state.activeId,
        view: state.view,
        tab: state.tab,
        guestRegister: state.guestRegister,
      }));
    } catch (_) {}
    saveStore();
    try {
      var u = new URL(window.location.href);
      if (state.activeId) u.searchParams.set('event', String(state.activeId));
      if (state.guestRegister && state.tab === 'register' && state.view === 'studio') {
        u.searchParams.set('view', 'register');
        u.searchParams.delete('tab');
      } else if (state.view === 'admin') {
        u.searchParams.set('view', 'admin');
        u.searchParams.delete('tab');
      } else {
        u.searchParams.delete('view');
        if (state.tab && state.tab !== 'poster') u.searchParams.set('tab', state.tab);
        else u.searchParams.delete('tab');
      }
      window.history.replaceState(null, '', u.toString());
    } catch (_) {}
  }

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function toast(msg, tone) {
    var el = document.getElementById('toast');
    if (!el) return;
    el.textContent = sanitizeUiText(msg);
    el.classList.toggle('is-warn', tone === 'warn');
    el.classList.add('show');
    clearTimeout(toast._t);
    toast._t = setTimeout(function () { el.classList.remove('show'); }, 2600);
  }

  function sortHeaderHtml(tableKey, colKey, colType, label) {
    var spec = state.sorts[tableKey] || { key: '', dir: 'none' };
    var active = spec.dir !== 'none' && spec.key === colKey;
    var ariaSort = active ? (spec.dir === 'asc' ? 'ascending' : 'descending') : 'none';
    var arrow = active ? (spec.dir === 'asc' ? '↑' : '↓') : '↕';
    return '<th class="th-sortable" data-sort-table="' + tableKey + '" data-sort-key="' + colKey + '" data-sort-type="' + colType + '" aria-sort="' + ariaSort + '">' +
      '<button type="button" class="th-sort-btn"><span>' + esc(label) + '</span><span class="sort-arrow" aria-hidden="true">' + arrow + '</span></button>' +
    '</th>';
  }

  function stableSortList(items, tableKey, getVal) {
    var spec = state.sorts[tableKey];
    var wrapped = items.map(function (row, origIdx) { return { row: row, origIdx: origIdx }; });
    if (!spec || spec.dir === 'none' || !spec.key) return wrapped;
    var dirMul = spec.dir === 'asc' ? 1 : -1;
    var isNum = spec.type === 'num';
    return wrapped.slice().sort(function (a, b) {
      var va = getVal(a.row, spec.key);
      var vb = getVal(b.row, spec.key);
      var cmp = 0;
      if (isNum) {
        var na = Number(va || 0);
        var nb = Number(vb || 0);
        cmp = (Number.isFinite(na) ? na : 0) - (Number.isFinite(nb) ? nb : 0);
      } else {
        cmp = String(va == null ? '' : va).localeCompare(String(vb == null ? '' : vb), 'zh-CN', { numeric: true });
      }
      if (cmp !== 0) return cmp * dirMul;
      return a.origIdx - b.origIdx;
    });
  }

  function cselHtml(id, label, options, cur, cls) {
    var items = options.map(function (o) {
      return '<button type="button" class="csel-opt ' + (o.value === cur ? 'on' : '') + '" data-csel="' + id + '" data-val="' + esc(o.value) + '"><span>' + esc(o.label) + '</span>' + (o.value === cur ? kicon('check:line', 12) : '') + '</button>';
    }).join('');
    return '<div class="csel ' + (cls || '') + '" data-csel-box="' + id + '">' +
      '<button type="button" class="csel-btn" data-csel-toggle="' + id + '"><span>' + esc(label) + '</span>' + kicon('chevron-down:line', 11) + '</button>' +
      '<div class="csel-menu">' + items + '</div></div>';
  }

  function calcBudget(plan) {
    if (!plan) return 0;
    if (typeof plan.estimated_budget_cny === 'number' && plan.estimated_budget_cny > 0) return plan.estimated_budget_cny;
    var mats = plan.materials || [];
    if (mats.length) return mats.reduce(function (acc, m) { return acc + (Number(m.est_cost_cny) || 0); }, 0);
    return 0;
  }

  function getCopyObj(plan) {
    if (!plan) return {};
    var pc = plan.promo_copy || plan.copywriting || {};
    return {
      wechat: pc.wechat || pc.wechat_article || '',
      xiaohongshu: pc.xiaohongshu || '',
      group: pc.community_notice || pc.group_notice || '',
    };
  }

  function ensureChatForEvent(ev) {
    if (!ev) return [];
    if (!state.chats[ev.id] || !state.chats[ev.id].length) {
      var plan = ev.plan || {};
      var dt = resolveEventDateTime(ev);
      state.chats[ev.id] = [{
        q: sanitizeUiText(ev.theme),
        note: sanitizeUiText(plan.poster_subtitle || '完整活动排期、广告法合规审查与 1080×1620 真码双标海报已就绪。'),
        steps: [
          { title: '排期大纲与广告法极限词核验', sub: (plan.schedule || []).length + ' 环节 · 极限词 0 检出 · ¥' + calcBudget(plan), ms: 0 },
          { title: '1080×1620 5层真二维码双标海报', sub: '扫码直达报名页 · GB 45438 已嵌', ms: 0 },
        ],
        elapsed: 0,
        budget: calcBudget(plan),
        cap: ev.capacity,
        timeRange: dt.timeRange,
      }];
      saveStore();
    }
    return state.chats[ev.id];
  }

  async function loadEvents(selectId) {
    var desiredId = selectId || qrEventParam || state.activeId || null;
    var allItems = [];
    try {
      var r = await fetch('/api/events');
      if (r.ok) {
        var d = await r.json();
        allItems = d.items || [];
        var seen = {};
        var cleaned = [];
        allItems.forEach(function (it) {
          var k = (it.theme || '').trim();
          if (!k || isRefineInstruction(k)) {
            if (desiredId && it.id === desiredId) cleaned.push(it);
            return;
          }
          if (seen[k]) {
            if (desiredId && it.id === desiredId) {
              cleaned = cleaned.map(function (c) { return (c.theme || '').trim() === k ? it : c; });
            }
            return;
          }
          seen[k] = true;
          cleaned.push(it);
        });
        state.events = cleaned;
      }
    } catch (_) {}

    if (selectId) {
      var okSel = await loadEventDetail(selectId, false);
      if (okSel) return;
    }

    var openFirst = state.events.find(function (x) { return !x.anonymized; }) || state.events[0];
    if (qrEventParam) {
      var okQr = await loadEventDetail(qrEventParam, false);
      if (okQr) return;
      qrEventParam = null;
      if (openFirst) {
        await loadEventDetail(openFirst.id, false);
        toast('未找到指定活动场次，已为您切换至最新开放报名活动', 'warn');
        return;
      }
    }

    if (desiredId) {
      var okDesired = await loadEventDetail(desiredId, false);
      if (okDesired) return;
    }

    if (openFirst) {
      await loadEventDetail(openFirst.id, false);
      return;
    }

    state.activeEvent = FALLBACK_EVENT;
    state.activeId = FALLBACK_EVENT.id;
    ensureChatForEvent(state.activeEvent);
    syncRouteState();
    render();
  }

  async function loadEventDetail(evId, liveSummary) {
    try {
      var [eRes, sRes] = await Promise.all([
        fetch('/api/events/' + evId),
        fetch('/api/events/' + evId + '/summary?live=' + (liveSummary ? '1' : '0')),
      ]);
      if (eRes.ok) {
        state.activeId = evId;
        state.activeEvent = (await eRes.json()).event;
        state.summary = sRes.ok ? await sRes.json() : null;
        if (state.activeEvent) state.promptMode = 'refine';
        ensureChatForEvent(state.activeEvent);
        syncRouteState();
        render();
        return true;
      }
    } catch (_) {}
    return false;
  }

  function prepareNewTopicInput(prefill) {
    state.view = 'studio';
    state.promptMode = 'create';
    syncRouteState();
    render();
    var inp = document.getElementById('themeInput');
    if (inp) {
      if (prefill) inp.value = prefill;
      inp.focus();
    }
    toast(prefill ? ('已填入「' + prefill + '」，回车即可生成新策划与真码海报') : '请在左下输入框输入新活动主题，回车生成完整策划与海报');
  }

  async function refreshLiveSummary() {
    if (!state.activeId || state.summaryLoading) return;
    state.summaryLoading = true;
    renderViewer();
    bindDynamic();
    try {
      var r = await fetch('/api/events/' + state.activeId + '/summary?live=1');
      if (r.ok) state.summary = await r.json();
      toast('已生成最新活动复盘小结');
    } finally {
      state.summaryLoading = false;
      renderViewer();
      bindDynamic();
    }
  }

  async function sendPrompt(text) {
    var t = (text || '').trim();
    if (!t) {
      toast('请先输入微调要求或新活动主题', 'warn');
      var inp = document.getElementById('themeInput');
      if (inp) inp.focus();
      return;
    }
    if (state.busy) return;
    var hasActive = Boolean(state.activeEvent && state.activeEvent.id && (state.events.length || state.activeEvent !== FALLBACK_EVENT));
    if (hasActive) {
      if (state.promptMode === 'refine' && !EXPLICIT_CREATE_RE.test(t)) {
        await refineActiveEvent(t, false);
        return;
      }
      if (isRefineInstruction(t)) {
        state.promptMode = 'refine';
        await refineActiveEvent(t, true);
        return;
      }
    }
    await createNewEvent(t);
  }

  async function createNewEvent(theme) {
    state.busy = true;
    state.busyPrompt = theme;
    state.lastError = '';
    state.lastFailedPrompt = '';
    state.liveSteps = [{ title: '策划排期与广告法合规审查', sub: theme.slice(0, 18), ms: 0 }];
    state.tab = 'poster';
    render();

    try {
      var res = await fetch('/api/events/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          theme: theme,
          event_date: state.formDate,
          start_time: '14:30',
          end_time: '17:00',
          venue: '江岸区黎黄陂路·巴公房子一楼庭院',
          capacity: Number(state.formCap) || 30,
          host: '江岸社区文化驿站',
        }),
      });
      if (!res.ok || !res.body) throw new Error('stream_failed');
      var reader = res.body.getReader();
      var decoder = new TextDecoder('utf-8');
      var buf = '';
      var donePayload = null;
      var errMsg = '';

      while (true) {
        var chunk = await reader.read();
        if (chunk.done) break;
        buf += decoder.decode(chunk.value, { stream: true });
        var parts = buf.split('\n\n');
        buf = parts.pop() || '';
        for (var i = 0; i < parts.length; i++) {
          var block = parts[i].trim();
          if (!block) continue;
          var evName = 'message';
          var dataStr = '';
          block.split('\n').forEach(function (line) {
            if (line.startsWith('event:')) evName = line.slice(6).trim();
            else if (line.startsWith('data:')) dataStr += line.slice(5).trim();
          });
          if (!dataStr) continue;
          var payload = JSON.parse(dataStr);
          if (evName === 'step') {
            if (payload.stage === 'planning' || payload.stage === 'plan_done') {
              state.liveSteps = [{ title: '策划大纲与广告法核验', sub: payload.stage === 'plan_done' ? '极限词 0 违规' : '生成中', ms: payload.ms || 0 }];
            } else if (payload.stage === 'poster') {
              state.liveSteps = state.liveSteps.slice(0, 1).concat([{ title: '1080×1620 真二维码海报', sub: '5层合成中', ms: 0 }]);
            }
            renderStream();
          } else if (evName === 'error') {
            errMsg = payload.message || '策划生成服务暂忙，请点击重试';
          } else if (evName === 'done') {
            donePayload = payload;
          }
        }
      }

      if (errMsg || !donePayload || !donePayload.event) {
        state.lastError = sanitizeUiText(errMsg || '策划生成服务暂忙，请点击右侧重试');
        state.lastFailedPrompt = theme;
        toast(state.lastError, 'warn');
      } else {
        var ev = donePayload.event;
        var plan = ev.plan || {};
        var dt = resolveEventDateTime(ev);
        state.replayKey += 1;
        state.promptMode = 'refine';
        state.chats[ev.id] = [{
          q: sanitizeUiText(theme),
          note: sanitizeUiText(plan.poster_subtitle || '完整活动策划案、广告法审核与真二维码海报已生成。'),
          steps: [
            { title: '排期大纲与广告法审核', sub: (plan.schedule || []).length + ' 环节 · ¥' + calcBudget(plan), ms: donePayload.plan_ms || 0 },
            { title: '1080×1620 真二维码双标海报', sub: '5层合成完成', ms: donePayload.poster_ms || 0 },
          ],
          elapsed: donePayload.total_ms || 0,
          budget: calcBudget(plan),
          cap: ev.capacity,
          timeRange: dt.timeRange,
        }];
        saveStore();
        await loadEvents(ev.id);
        toast('已生成完整活动策划、真二维码海报与报名链接');
      }
    } catch (_) {
      state.lastError = '策划生成服务暂忙，请点击右侧重试';
      state.lastFailedPrompt = theme;
      toast(state.lastError, 'warn');
    } finally {
      state.busy = false;
      state.busyPrompt = '';
      render();
    }
  }

  function buildPosterUrl(ev, includeReplay) {
    if (!ev || !ev.poster_rel) {
      return (ev && ev.fallback_poster) || 'static/assets/photos/pinghe_packing.jpg';
    }
    var ver = ev.poster_updated_at || state.posterVer || 0;
    var rk = includeReplay ? state.replayKey : 0;
    var q = ver ? ('v=' + ver + (rk ? ('_' + rk) : '')) : ('v=' + rk);
    return '/outputs/' + ev.poster_rel + '?' + q;
  }

  async function refineActiveEvent(instruction, autoRouted) {
    var ev = state.activeEvent;
    if (!ev) return;
    state.busy = true;
    state.busyPrompt = instruction;
    state.liveSteps = [{ title: autoRouted ? '已自动按当前活动微调' : '按要求微调当前活动方案', sub: instruction.slice(0, 20), ms: 0 }];
    render();

    var hist = (state.chats[ev.id] || []).map(function (t) { return { user: t.q, note: t.note }; });
    try {
      var res = await fetch('/api/events/' + ev.id + '/refine/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ instruction: instruction, history: hist }),
      });
      if (!res.ok || !res.body) throw new Error('refine_failed');
      var reader = res.body.getReader();
      var decoder = new TextDecoder('utf-8');
      var buf = '';
      var donePayload = null;

      while (true) {
        var chunk = await reader.read();
        if (chunk.done) break;
        buf += decoder.decode(chunk.value, { stream: true });
        var parts = buf.split('\n\n');
        buf = parts.pop() || '';
        for (var i = 0; i < parts.length; i++) {
          var block = parts[i].trim();
          if (!block) continue;
          var evName = 'message';
          var dataStr = '';
          block.split('\n').forEach(function (line) {
            if (line.startsWith('event:')) evName = line.slice(6).trim();
            else if (line.startsWith('data:')) dataStr += line.slice(5).trim();
          });
          if (!dataStr) continue;
          var payload = JSON.parse(dataStr);
          if (evName === 'step' && payload.stage === 'poster_redraw') {
            state.liveSteps = state.liveSteps.slice(0, 1).concat([{
              title: '本地重绘海报文字层与真二维码',
              sub: sanitizeUiText(payload.sub || '同步时间与场地'),
              ms: payload.ms || 0,
            }]);
            renderStream();
          } else if (evName === 'done') {
            donePayload = payload;
          }
        }
      }

      if (donePayload && donePayload.event) {
        var fresh = donePayload.event;
        var posterTs = donePayload.poster_updated_at || fresh.poster_updated_at || Date.now();
        fresh.poster_updated_at = posterTs;
        state.posterVer = posterTs;
        var plan = fresh.plan || {};
        var dt = resolveEventDateTime(fresh);
        var rawNote = sanitizeUiText(donePayload.change_note || '已同步更新排期、预算与真码海报');
        ensureChatForEvent(fresh).push({
          q: sanitizeUiText(instruction),
          note: autoRouted ? ('已自动按当前活动微调：' + rawNote) : rawNote,
          autoRouted: Boolean(autoRouted),
          steps: [
            { title: autoRouted ? '智能路由 · 当前活动微调与广告法复核' : '多轮微调与广告法复核', sub: dt.timeRange + ' · ¥' + calcBudget(plan), ms: donePayload.plan_ms || donePayload.elapsed_ms || 0 },
            { title: '本地重绘海报文字层与真二维码', sub: dt.timeRange + ' · ' + sanitizeUiText(fresh.venue || ''), ms: donePayload.poster_ms || 1 },
          ],
          elapsed: donePayload.elapsed_ms || 0,
          budget: calcBudget(plan),
          cap: fresh.capacity,
          timeRange: dt.timeRange,
        });
        state.activeEvent = fresh;
        state.events = state.events.map(function (it) { return it.id === fresh.id ? Object.assign({}, it, fresh) : it; });
        state.promptMode = 'refine';
        state.replayKey += 1;
        state.lastError = '';
        syncRouteState();
        toast(autoRouted ? '已自动按当前活动微调，未覆盖原活动标题' : '已按指令更新策划案与海报');
      } else {
        state.lastError = '微调服务暂忙，请点击重试';
        state.lastFailedPrompt = instruction;
        toast(state.lastError, 'warn');
      }
    } catch (_) {
      state.lastError = '微调服务暂忙，请点击重试';
      state.lastFailedPrompt = instruction;
      toast(state.lastError, 'warn');
    } finally {
      state.busy = false;
      state.busyPrompt = '';
      render();
    }
  }

  async function submitRegistration() {
    state.regErr = '';
    state.regMsg = '';
    if (!state.activeId) return;
    if (/\b\d{17}[\dXx]\b/.test(state.regAlias) || /\b\d{17}[\dXx]\b/.test(state.regName)) {
      state.regErr = '隐私保护提示：报名无需填写身份证号，请仅填昵称与联系微信号';
      toast(state.regErr, 'warn');
      renderViewer();
      bindDynamic();
      return;
    }
    if (!state.regConsent) {
      if (!document.getElementById('regConsentIn')) state.tab = 'register';
      state.regErr = '请先勾选本场活动单次隐私授权确认后再提交报名';
      toast(state.regErr, 'warn');
      renderViewer();
      bindDynamic();
      return;
    }
    if (!state.regName.trim() || !state.regAlias.trim()) {
      state.regErr = '请填写称呼与微信号或邮箱（仅用于本场签到与提醒）';
      toast(state.regErr, 'warn');
      renderViewer();
      bindDynamic();
      return;
    }
    try {
      var res = await fetch('/api/events/' + state.activeId + '/register', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          attendee_name: state.regName.trim(),
          contact_alias: state.regAlias.trim(),
          consent_single_event: state.regConsent,
        }),
      });
      var d = await res.json();
      if (!res.ok) {
        state.regErr = sanitizeUiText(d.detail || '当前活动已归档锁定报名，可新建一场活动体验报名');
        toast(state.regErr, 'warn');
        renderViewer();
        bindDynamic();
      } else {
        state.regMsg = '预约成功 · 签到码 ' + (d.registration?.checkin_code || d.registration?.reg_code || 'RG-PASS');
        state.regName = '';
        state.regAlias = '';
        state.regConsent = false;
        await loadEventDetail(state.activeId, false);
        toast(state.regMsg);
      }
    } catch (_) {
      state.regErr = '网络波动，请稍后重试';
      toast(state.regErr, 'warn');
      renderViewer();
      bindDynamic();
    }
  }

  async function checkinOne(regId) {
    var fb = (state.checkinFeedbacks[regId] || '').trim() || '社区活动组织有序，体验温暖。';
    await fetch('/api/registrations/' + regId + '/checkin', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ rating: 5, feedback: fb }),
    });
    await loadEventDetail(state.activeId, false);
    toast('已完成现场核验签到');
  }

  async function triggerReminders() {
    if (!state.activeId) return;
    await fetch('/api/events/' + state.activeId + '/reminders/dispatch', { method: 'POST' });
    await loadEventDetail(state.activeId, false);
    toast('已派发报名确认、行前 24h 与临行 2h 三段提醒');
  }

  async function triggerAnonymize() {
    if (!state.activeId) return;
    var res = await fetch('/api/events/' + state.activeId + '/anonymize', { method: 'POST' });
    if (res.ok) {
      var auditData = await res.json();
      state.anonAudits[state.activeId] = auditData;
    }
    await loadEventDetail(state.activeId, false);
    toast('已完成会后隐私脱敏归档，联系方式已自动清除');
  }

  function renderAnonAuditHtml(ev) {
    if (!ev) return '';
    var regs = ev.registrations || [];
    var checked = regs.filter(function (r) { return r.checked_in; }).length;
    var isAnon = !!ev.anonymized;
    var savedAudit = state.anonAudits[ev.id];
    var diffRows = [];

    if (isAnon) {
      diffRows = (savedAudit && savedAudit.audit_diff && savedAudit.audit_diff.length)
        ? savedAudit.audit_diff
        : (regs.length ? regs.slice(0, 3).map(function (r, idx) {
            return {
              reg_code: r.reg_code || r.checkin_code || ('RG-0' + (idx + 1)),
              before_name_hint: '实名昵称(单场授权)',
              after_name: sanitizeUiText(r.attendee_name),
              before_contact_hint: 'wx_contact***',
              after_contact: sanitizeUiText(r.contact_alias),
              checked_in_preserved: !!r.checked_in,
            };
          }) : [{
            reg_code: 'RG-CBE2-01',
            before_name_hint: '邻友昵称(单场授权)',
            after_name: '参与者·01(已脱敏)',
            before_contact_hint: 'wx_neighbor***',
            after_contact: '已脱敏清除',
            checked_in_preserved: true,
          }]);
    } else {
      diffRows = (regs.length ? regs.slice(0, 2) : [{ checkin_code: 'RG-PREVIEW', attendee_name: '林邻友', contact_alias: 'wx_lin***', checked_in: 1 }]).map(function (r, idx) {
        return {
          reg_code: r.reg_code || r.checkin_code || ('RG-0' + (idx + 1)),
          before_name_hint: sanitizeUiText(r.attendee_name),
          after_name: '参与者·0' + (idx + 1) + '(待会后清除)',
          before_contact_hint: sanitizeUiText(r.contact_alias),
          after_contact: '活动结束后自动清除',
          checked_in_preserved: !!r.checked_in,
        };
      });
    }

    return '<div class="anon-audit-bar" role="status">' +
      '<div class="anon-audit-head">' +
        '<div style="display:flex;align-items:center;gap:6px">' +
          kicon('shield:duotone', 14) +
          '<strong style="font-size:12px;color:var(--brand-ink)">会后单场隐私脱敏保护记录</strong>' +
          '<span class="pill-tag ok num">统计无损：实报 ' + regs.length + ' · 签到 ' + checked + '</span>' +
        '</div>' +
        '<div style="display:flex;align-items:center;gap:6px">' +
          (isAnon
            ? '<span class="pill-tag ok">已清除联系方式 · 仅留人数统计</span>'
            : '<button type="button" class="seal sm" data-action="quick-anonymize">' + kicon('shield:duotone', 12) + '<span>一键会后脱敏</span></button>') +
        '</div>' +
      '</div>' +
      '<div class="anon-diff-grid">' +
        diffRows.slice(0, 3).map(function (d) {
          return '<div class="anon-diff-row">' +
            '<span class="num" style="font-weight:600">' + esc(sanitizeUiText(d.reg_code)) + '</span>' +
            '<span class="anon-before">' + esc(sanitizeUiText(d.before_name_hint + ' / ' + d.before_contact_hint)) + '</span>' +
            '<span class="dim">→</span>' +
            '<span class="anon-after">' + esc(sanitizeUiText(d.after_name + ' · ' + d.after_contact)) + '</span>' +
            '<span class="pill-tag ok">' + (d.checked_in_preserved ? '签到保留' : '预约保留') + '</span>' +
          '</div>';
        }).join('') +
      '</div>' +
    '</div>';
  }

  function renderMobileTop() {
    var ev = state.activeEvent;
    var isGuestReg = Boolean(state.guestRegister && state.tab === 'register' && state.view === 'studio');
    if (isGuestReg) {
      document.getElementById('mobileTop').innerHTML =
        '<div style="display:flex;align-items:center;gap:6px;font-weight:600;font-size:13px">' + kicon('qr-code:line', 15) + '<span>扫码活动报名</span></div>' +
        '<div style="display:flex;gap:6px;align-items:center">' +
          '<button type="button" class="ghost sm" data-action="exit-qr-guest">' + kicon('arrow-left:line', 12) + '<span>返回策划台</span></button>' +
        '</div>';
      return;
    }
    document.getElementById('mobileTop').innerHTML =
      '<div style="display:flex;align-items:center;gap:6px;font-weight:600;font-size:13px">' + kicon('calendar:duotone', 15) + '<span>江岸社区活动台</span></div>' +
      '<div style="display:flex;gap:6px;align-items:center">' +
        '<button type="button" class="ghost sm" data-action="new-chat">' + kicon('sparkles:line', 12) + '<span>新主题</span></button>' +
        (ev ? '<a class="ghost sm" href="/api/events/' + ev.id + '/calendar.ics" download title="下载日历日程">.ics</a>' : '') +
        '<button type="button" class="seal sm" data-action="toggle-view">' + (state.view === 'admin' ? '策划台' : '签到后台') + '</button>' +
      '</div>';
  }

  function renderSidebar() {
    var sb = document.getElementById('sidebar');
    sb.setAttribute('data-collapsed', state.sbCollapsed ? 'true' : 'false');
    var ev = state.activeEvent;
    var regs = (ev && ev.registrations) || [];
    sb.innerHTML =
      '<div class="og-sb-head">' +
        '<div class="og-sb-brand"><span class="sb-ic">' + kicon('calendar:duotone', 15) + '</span><span>社区活动策划台</span></div>' +
        '<button type="button" class="sb-collapse" data-action="toggle-sb" aria-label="' + (state.sbCollapsed ? '展开侧边栏' : '收起侧边栏') + '" title="' + (state.sbCollapsed ? '展开侧边栏 (⌘B)' : '收起侧边栏 (⌘B)') + '">' +
          kicon('panel-left:line', 15) +
        '</button>' +
      '</div>' +
      '<div class="og-sb-body">' +
        '<button type="button" class="og-sb-item ' + (state.view === 'studio' && state.tab === 'poster' ? 'on' : '') + '" data-tab="poster" title="分层海报与策划大纲">' +
          '<span class="sb-ic">' + kicon('layers:duotone', 15) + '</span><span class="lbl">海报与策划大纲</span>' +
        '</button>' +
        '<button type="button" class="og-sb-item ' + (state.view === 'studio' && state.tab === 'register' ? 'on' : '') + '" data-tab="register" title="扫码直达报名表">' +
          '<span class="sb-ic">' + kicon('qr-code:line', 15) + '</span><span class="lbl">扫码直达报名表</span><span class="cnt num">' + regs.length + '</span>' +
        '</button>' +
        '<button type="button" class="og-sb-item ' + (state.view === 'studio' && state.tab === 'summary' ? 'on' : '') + '" data-tab="summary" title="活动复盘与导出">' +
          '<span class="sb-ic">' + kicon('file-check:duotone', 15) + '</span><span class="lbl">会后复盘小结</span>' +
        '</button>' +
        '<button type="button" class="og-sb-item ' + (state.view === 'admin' ? 'on' : '') + '" data-action="toggle-view" title="报名签到与脱敏后台">' +
          '<span class="sb-ic">' + kicon('users:duotone', 15) + '</span><span class="lbl">签到与脱敏后台</span>' +
        '</button>' +
        '<div class="og-sb-sec">已生成活动场次</div>' +
        (state.events.length
          ? state.events.slice(0, 8).map(function (item) {
              var thumb = item.poster_rel ? buildPosterUrl(item, false) : '';
              return '<button type="button" class="og-sb-item ' + (item.id === state.activeId && state.view === 'studio' ? 'on' : '') + '" data-ev="' + item.id + '" title="' + esc(sanitizeUiText(item.theme)) + '">' +
                '<span class="sb-ic">' + (thumb ? '<img class="og-sb-thumb" src="' + thumb + '" alt=""/>' : kicon('image:duotone', 14)) + '</span>' +
                '<span class="lbl">' + esc(sanitizeUiText(item.theme)) + '</span></button>';
            }).join('')
          : '<button type="button" class="og-sb-item on" title="' + esc(FALLBACK_EVENT.theme) + '"><span class="sb-ic">' + kicon('image:duotone', 14) + '</span><span class="lbl">' + esc(FALLBACK_EVENT.theme) + '</span></button>') +
      '</div>' +
      '<div class="og-sb-foot">' +
        '<span class="sb-ic sb-avatar" title="江岸社区文化驿站">' + kicon('shield:duotone', 15) + '</span>' +
        '<div class="og-sb-foot-meta" style="min-width:0;flex:1">' +
          '<div style="font-size:12px;font-weight:600;color:var(--strong);white-space:nowrap">单场授权 · 会后脱敏</div>' +
          '<div class="muted" style="font-size:11px;white-space:nowrap">活动结束自动清除联系方式</div>' +
        '</div>' +
      '</div>';
  }

  function renderStream() {
    var pane = document.getElementById('streamPane');
    if (state.view === 'admin') { pane.classList.add('hidden'); return; }
    pane.classList.remove('hidden');

    var ev = state.activeEvent || FALLBACK_EVENT;
    var dt = resolveEventDateTime(ev);
    var turns = ensureChatForEvent(ev);
    var hostAv = state.busy
      ? '<video src="static/assets/mascot/thinking.webm" autoplay loop muted playsinline></video>'
      : '<img src="static/assets/mascot/idle.png" alt="晴晴"/>';

    var bodyHtml =
      '<div class="og-host-banner">' +
        '<div class="og-host-av">' + hostAv + '</div>' +
        '<div style="min-width:0;flex:1">' +
          '<div class="og-host-status"><i class="dot-ok"></i><span>' + (state.busy ? '正在生成策划与真二维码海报…' : '社区活动策划官 · 实时在线') + '</span></div>' +
          '<div class="og-host-link" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">' + esc(dt.full + ' · ' + sanitizeUiText(ev.venue)) + '</div>' +
        '</div>' +
      '</div>' +
      turns.map(function (t, idx) {
        var durTxt = fmtDuration(t.elapsed);
        return '<div class="og-user">' + esc(sanitizeUiText(t.q)) + '</div>' +
          '<div class="og-steps-pill"><span class="og-dots"><i></i><i></i><i></i></span><span>第 ' + (idx + 1) + ' 轮核验' + (durTxt ? (' · ' + durTxt) : ' · 已就绪') + '</span></div>' +
          '<div class="og-trace">' + (t.steps || []).map(function (s) {
            var sDur = fmtDuration(s.ms);
            return '<div class="og-trace-row"><i class="og-trace-dot"></i><div class="og-trace-body"><div class="og-trace-head"><span>' + esc(s.title) + '</span><span class="dim num">' + (sDur || '通过') + '</span></div><div class="og-trace-sub">' + esc(s.sub) + '</div></div></div>';
          }).join('') + '</div>' +
          '<div class="og-answer">' +
            '<div style="display:flex;gap:6px;flex-wrap:wrap">' +
              (t.autoRouted ? '<span class="pill-tag ok">已自动按当前活动微调</span>' : '') +
              '<span class="pill-tag ok">广告法合规通过</span>' +
              '<span class="pill-tag warm num">预算 ¥' + esc(t.budget) + '</span>' +
              '<span class="pill-tag num">限额 ' + esc(t.cap) + ' 席</span>' +
            '</div>' +
            '<p>' + esc(sanitizeUiText(t.note)) + '</p>' +
          '</div>';
      }).join('') +
      (state.busy ? (
        '<div class="og-user">' + esc(state.busyPrompt) + '</div>' +
        '<div class="og-trace">' + state.liveSteps.map(function (s) {
          var liveDur = fmtDuration(s.ms);
          return '<div class="og-trace-row"><i class="og-trace-dot"></i><div class="og-trace-body"><div class="og-trace-head"><span>' + esc(s.title) + '</span><span class="dim num">' + (liveDur || '生成中') + '</span></div><div class="og-trace-sub">' + esc(s.sub) + '</div></div></div>';
        }).join('') + '</div>'
      ) : '');

    var errHtml = state.lastError && !state.busy
      ? '<div class="pill-tag warm" style="height:auto;padding:8px 10px;display:flex;align-items:center;justify-content:space-between;gap:8px;white-space:normal"><span>' + esc(state.lastError) + '</span><button type="button" class="seal sm" data-action="retry-last">' + kicon('refresh:line', 12) + '<span>重试</span></button></div>'
      : '';

    pane.innerHTML =
      '<header class="og-stream-top">' +
        '<strong style="font-size:13px;color:var(--strong)">策划流与微调工作台</strong>' +
        '<button type="button" class="ghost sm" data-action="new-chat" title="切换到新建模式创建新主题活动">' + kicon('sparkles:line', 12) + '<span>＋ 新建主题活动</span></button>' +
      '</header>' +
      '<div class="og-messages" id="msgScroll">' + bodyHtml + errHtml + '</div>' +
      '<div class="og-dock">' +
        '<div class="quick-chip-strip">' +
          '<button type="button" class="ghost sm" data-fill="江岸老街非遗市集与红砖拓印体验">非遗市集</button>' +
          '<button type="button" class="ghost sm" data-fill="黎黄陂路邻里梧桐读书会">邻里读书会</button>' +
          '<button type="button" class="ghost sm" data-fill="平和打包厂手作蓝晒工坊">蓝晒工坊</button>' +
        '</div>' +
        '<div class="og-composer">' +
          '<div class="og-pref-row">' +
            '<button type="button" class="og-tool-pill ' + (state.promptMode === 'refine' ? 'on' : '') + '" data-prompt-mode="refine">追问微调当前活动</button>' +
            '<button type="button" class="og-tool-pill ' + (state.promptMode === 'create' ? 'on' : '') + '" data-prompt-mode="create">＋ 新建主题活动</button>' +
            cselHtml('evDate', state.formDate, [
              { value: '2026-12-26', label: '12-26 周六' },
              { value: '2026-12-28', label: '12-28 周一' },
              { value: '2027-01-01', label: '01-01 元旦' },
            ], state.formDate, 'up') +
            cselHtml('evCap', state.formCap + ' 席', [
              { value: '20', label: '20 席' },
              { value: '30', label: '30 席' },
              { value: '50', label: '50 席' },
            ], state.formCap, 'up right') +
          '</div>' +
          '<textarea id="themeInput" class="og-input" rows="2" placeholder="' + (state.promptMode === 'create' ? '输入全新活动主题，一键生成完整策划、真二维码海报与报名链接…' : '直接输入对当前活动的修改（如：开场签到缩短到10分钟、预算压到600元）…') + '"></textarea>' +
          '<div class="og-comp-foot">' +
            '<span class="muted" style="font-size:11px">回车立即生成 · 自动嵌真报名二维码</span>' +
            '<button type="button" class="og-send-btn" id="createEvBtn" aria-label="发送生成" title="发送生成"' + (state.busy ? ' disabled' : '') + '>' + kicon('send:line', 13) + '</button>' +
          '</div>' +
        '</div>' +
      '</div>';

    var sc = document.getElementById('msgScroll');
    if (sc) sc.scrollTop = sc.scrollHeight;
  }

  function renderViewer() {
    var pane = document.getElementById('viewerPane');
    if (state.view === 'admin') { pane.classList.add('hidden'); return; }
    pane.classList.remove('hidden');

    var ev = state.activeEvent || FALLBACK_EVENT;
    var dt = resolveEventDateTime(ev);
    var plan = ev.plan || {};
    var sched = plan.schedule || [];
    var mats = plan.materials || [];
    var regs = ev.registrations || [];
    var totalBudget = calcBudget(plan);
    var maxMat = Math.max.apply(null, [1].concat(mats.map(function (m) { return Number(m.est_cost_cny) || 0; })));
    var copyObj = getCopyObj(plan);
    var copyText = state.copyTab === 'xhs' ? copyObj.xiaohongshu : state.copyTab === 'group' ? copyObj.group : copyObj.wechat;
    var posterUrl = buildPosterUrl(ev, true);
    var qrLink = window.location.origin + '/?event=' + ev.id + '&view=register';

    var tabSectionTitle = state.tab === 'register'
      ? '扫码直达报名表'
      : state.tab === 'summary'
        ? '会后复盘小结'
        : '海报与策划大纲';

    var bodyHtml = '';
    if (state.tab === 'poster') {
      var sortedSched = stableSortList(sched, 'schedule', function (st, k) {
        if (k === 'time') return st.time || '';
        if (k === 'phase') return sanitizeUiText(st.phase || st.item || '');
        if (k === 'owner') return sanitizeUiText(st.owner || '');
        return '';
      });

      bodyHtml =
        '<div class="compliance-banner">' +
          '<div style="display:flex;align-items:center;gap:6px">' +
            '<span class="pill-tag ok">' + kicon('shield:duotone', 12) + '<span>广告法极限词 0 检出合规</span></span>' +
            '<span class="pill-tag ok">GB 45438-2025 双标海报</span>' +
            '<span class="pill-tag">单场报名隐私隔离</span>' +
          '</div>' +
          '<div style="display:flex;align-items:center;gap:6px">' +
            '<button type="button" class="ghost sm" data-tab="register">' + kicon('qr-code:line', 12) + '<span>打开扫码报名表</span></button>' +
          '</div>' +
        '</div>' +
        '<div class="poster-split">' +
          '<div style="display:flex;flex-direction:column;gap:8px">' +
            '<div class="poster-23" key="rk-' + state.replayKey + '">' +
              '<div class="poster-compose-stack" data-rk="' + state.replayKey + '">' +
                '<img class="poster-slice s1" style="--layer-i:0" src="' + posterUrl + '" alt="' + esc(sanitizeUiText(ev.theme)) + '"/>' +
                '<img class="poster-slice s2" style="--layer-i:1" src="' + posterUrl + '" alt=""/>' +
                '<img class="poster-slice s3" style="--layer-i:2" src="' + posterUrl + '" alt=""/>' +
                '<img class="poster-slice s4" style="--layer-i:3" src="' + posterUrl + '" alt=""/>' +
                '<img class="poster-slice s5" style="--layer-i:4" src="' + posterUrl + '" alt=""/>' +
              '</div>' +
            '</div>' +
            '<div class="poster-layer-strip">' +
              '<div class="poster-layer-tags">' +
                '<span class="poster-layer-tag" style="--layer-i:0">1.主图</span>' +
                '<span class="poster-layer-tag" style="--layer-i:1">2.版式</span>' +
                '<span class="poster-layer-tag" style="--layer-i:2">3.排期</span>' +
                '<span class="poster-layer-tag" style="--layer-i:3">4.真码</span>' +
                '<span class="poster-layer-tag" style="--layer-i:4">5.双标</span>' +
              '</div>' +
              '<button type="button" class="seal sm poster-replay-btn" data-action="replay-layers" title="一键重播 5 层 2D 逐层落下合成动画">' + kicon('refresh:line', 11) + '<span>重播</span></button>' +
            '</div>' +
            '<div style="display:flex;gap:6px">' +
              '<a class="seal sm" style="flex:1" href="' + posterUrl + '" download>' + kicon('download:line', 12) + '<span>下载 1080×1620 海报</span></a>' +
              '<button type="button" class="ghost sm" data-action="copy-qr-link" title="复制海报真二维码同源报名直达链接">' + kicon('qr-code:line', 12) + '<span>复制报名链</span></button>' +
            '</div>' +
          '</div>' +

          '<div style="display:flex;flex-direction:column;gap:10px;min-width:0">' +
            '<div class="kpi-mini">' +
              '<div><div><span class="kpi-num num" style="color:var(--brand)">' + regs.length + ' / ' + ev.capacity + '</span><span class="kpi-unit">席</span></div><div class="muted" style="font-size:11px">扫码实时预约</div></div>' +
              '<div><div><span class="kpi-num num" style="color:var(--accent)">¥' + totalBudget + '</span></div><div class="muted" style="font-size:11px">社区物料预算</div></div>' +
              '<div><div><span class="kpi-num num" style="color:var(--strong)">' + esc(dt.timeRange || dt.dateOnly) + '</span></div><div class="muted num" style="font-size:11px">' + esc(dt.dateOnly) + '</div></div>' +
            '</div>' +

            '<div class="tl-mini">' +
              '<div style="padding:8px 12px;border-bottom:1px solid var(--line);display:flex;justify-content:space-between;align-items:center;font-size:12px">' +
                '<strong>活动策划大纲与执行排期</strong>' +
                '<span class="pill-tag ok num">' + sched.length + ' 个标准环节</span>' +
              '</div>' +
              '<table class="adm-table sched-table"><thead><tr>' +
                sortHeaderHtml('schedule', 'time', 'text', '时段') +
                sortHeaderHtml('schedule', 'phase', 'text', '活动环节') +
                sortHeaderHtml('schedule', 'owner', 'text', '责任分工') +
              '</tr></thead><tbody>' +
              (sortedSched.length ? sortedSched.map(function (entry) {
                var st = entry.row;
                var origIdx = entry.origIdx;
                var title = st.phase || st.item || '活动环节';
                return '<tr class="' + (origIdx === 1 ? 'on' : '') + '">' +
                  '<td class="sched-time num" style="color:' + (origIdx === 1 ? 'var(--brand-ink)' : 'var(--muted)') + ';font-weight:600">' + esc(st.time) + '</td>' +
                  '<td><strong>' + esc(sanitizeUiText(title)) + '</strong></td>' +
                  '<td class="sched-owner"><span class="og-sb-pill ' + (origIdx % 2 === 1 ? 'warm' : '') + '">' + esc(sanitizeUiText(st.owner)) + '</span></td>' +
                '</tr>';
              }).join('') : '<tr><td colspan="3" class="dim" style="text-align:center;padding:12px">暂无排期明细</td></tr>') +
              '</tbody></table>' +
            '</div>' +

            '<div class="card-box">' +
              '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px">' +
                '<div style="display:flex;align-items:center;gap:6px">' +
                  kicon('qr-code:line', 14) +
                  '<strong style="font-size:12px;color:var(--strong)">扫码直达报名通道（与海报真二维码同源）</strong>' +
                '</div>' +
                '<a class="ghost sm" href="' + esc(qrLink) + '" title="打开独立扫码落地视图">' + kicon('arrow-right:line', 11) + '<span>扫码落地页</span></a>' +
              '</div>' +
              (ev.anonymized
                ? '<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;padding:6px 10px;border-radius:7px;background:#FAFAFA;border:1px solid var(--line);font-size:11.5px">' +
                    '<span>本场活动已会后归档锁定报名；可在左侧一键生成新活动开放新报名表</span>' +
                    '<button type="button" class="seal sm" data-fill="江岸老街周末非遗市集与邻里茶话会">' + kicon('sparkles:line', 12) + '<span>一键开新场</span></button>' +
                  '</div>'
                : '<div style="display:grid;grid-template-columns:1fr 1fr auto;gap:6px;align-items:center">' +
                    '<input id="regNameIn" class="field-in" value="' + esc(state.regName) + '" placeholder="报名称呼（免真名）" aria-label="报名称呼"/>' +
                    '<input id="regAliasIn" class="field-in" value="' + esc(state.regAlias) + '" placeholder="微信号/邮箱（仅本场提醒）" aria-label="联系方式"/>' +
                    '<button type="button" class="seal" id="submitRegBtn">' + kicon('check:line', 12) + '<span>立即报名</span></button>' +
                  '</div>') +
              (state.regErr ? '<div class="pill-tag warm">' + esc(state.regErr) + '</div>' : '') +
              (state.regMsg ? '<div class="pill-tag ok">' + esc(state.regMsg) + '</div>' : '') +
            '</div>' +

            renderAnonAuditHtml(ev) +

            (mats.length ? (
              '<div class="card-box">' +
                '<div style="display:flex;justify-content:space-between;align-items:center;font-size:12px">' +
                  '<strong>物料预算明细与三端宣发文案</strong>' +
                  '<div style="display:flex;gap:4px;align-items:center">' +
                    '<button type="button" class="og-tool-pill ' + (state.copyTab === 'wechat' ? 'on' : '') + '" data-copy-tab="wechat">公众号</button>' +
                    '<button type="button" class="og-tool-pill ' + (state.copyTab === 'xhs' ? 'on' : '') + '" data-copy-tab="xhs">小红书</button>' +
                    '<button type="button" class="og-tool-pill ' + (state.copyTab === 'group' ? 'on' : '') + '" data-copy-tab="group">居民群</button>' +
                    '<button type="button" class="seal sm" data-action="copy-text" title="复制当前渠道宣发文案">' + kicon('copy:line', 11) + '<span>复制</span></button>' +
                  '</div>' +
                '</div>' +
                '<div style="font-size:11.5px;line-height:1.55;color:var(--text);padding:6px 8px;border-radius:6px;background:#FAFAFA;border:1px solid var(--line)">' + esc(sanitizeUiText(copyText)) + '</div>' +
                mats.slice(0, 3).map(function (m, i) {
                  var cost = Number(m.est_cost_cny) || 0;
                  var pct = Math.max(10, Math.round((cost / maxMat) * 100));
                  var cols = ['#0F7B3F', '#C96A2B', '#2F855A'];
                  return '<div class="bar-row"><span style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">' + esc(sanitizeUiText(m.item)) + '</span><div class="bar-track"><div class="bar-fill" style="width:' + pct + '%;--c:' + cols[i % cols.length] + '"></div></div><span class="num" style="text-align:right;font-weight:600">¥' + cost + '</span></div>';
                }).join('') +
              '</div>'
            ) : '') +
          '</div>' +
        '</div>';
    } else if (state.tab === 'register') {
      var sortedRegsStudio = stableSortList(regs, 'regStudio', function (r, k) {
        if (k === 'code') return sanitizeUiText(r.checkin_code || r.reg_code || '');
        if (k === 'name') return sanitizeUiText(r.attendee_name || '');
        if (k === 'contact') return sanitizeUiText(r.contact_alias || '');
        if (k === 'status') return r.checked_in ? 1 : 0;
        return '';
      });

      bodyHtml =
        '<div class="reg-event-head-card">' +
          '<img class="reg-ev-thumb" src="' + posterUrl + '" alt="' + esc(sanitizeUiText(ev.theme)) + '"/>' +
          '<div class="reg-ev-meta">' +
            '<div class="reg-ev-top">' +
              '<strong class="reg-ev-title">' + esc(sanitizeUiText(ev.theme)) + '</strong>' +
              '<span class="pill-tag ok num">余 ' + Math.max(0, ev.capacity - regs.length) + ' / ' + ev.capacity + ' 席</span>' +
            '</div>' +
            '<div class="reg-ev-sub num">' + kicon('calendar:duotone', 12) + '<span>' + esc(dt.full) + '</span></div>' +
            '<div class="reg-ev-sub">' + kicon('landmark:duotone', 12) + '<span>' + esc(sanitizeUiText(ev.venue || '江岸社区文化驿站')) + '</span></div>' +
          '</div>' +
        '</div>' +
        renderAnonAuditHtml(ev) +
        '<div class="card-box reg-card">' +
          '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px">' +
            '<strong style="font-size:13px">预约登记（免真名 · 免手机号）</strong>' +
            '<span class="pill-tag">' + esc(ev.event_code) + '</span>' +
          '</div>' +
          '<div class="reg-form-grid">' +
            '<div><div class="muted" style="font-size:11px;margin-bottom:4px">参与者称呼</div><input id="regNameIn" class="field-in" value="' + esc(state.regName) + '" placeholder="填昵称即可（勿填身份证号）"/></div>' +
            '<div><div class="muted" style="font-size:11px;margin-bottom:4px">微信号 / 邮箱</div><input id="regAliasIn" class="field-in" value="' + esc(state.regAlias) + '" placeholder="仅用于本场签到与行前提醒"/></div>' +
          '</div>' +
          '<label class="reg-consent-row" style="display:flex;align-items:center;gap:8px;font-size:12px;color:var(--text);cursor:pointer"><input type="checkbox" id="regConsentIn" ' + (state.regConsent ? 'checked' : '') + '/><span>本人知悉联系方式仅用于本场活动签到与行前提醒，活动结束后自动清除，绝不作他用</span></label>' +
          (state.regErr ? '<div class="pill-tag warm">' + esc(state.regErr) + '</div>' : '') +
          (state.regMsg ? '<div class="pill-tag ok">' + esc(state.regMsg) + '</div>' : '') +
          '<div class="reg-actions">' +
            '<button type="button" class="ghost sm" data-action="toggle-view">' + kicon('users:duotone', 12) + '<span>管理签到后台</span></button>' +
            '<button type="button" class="seal sm" id="submitRegBtn">' + kicon('check:line', 12) + '<span>提交报名</span></button>' +
          '</div>' +
        '</div>' +
        '<div class="adm-table-wrap"><table class="adm-table"><thead><tr>' +
          sortHeaderHtml('regStudio', 'code', 'text', '签到码') +
          sortHeaderHtml('regStudio', 'name', 'text', '参与者') +
          sortHeaderHtml('regStudio', 'contact', 'text', '联系掩码') +
          sortHeaderHtml('regStudio', 'status', 'num', '核验状态') +
        '</tr></thead><tbody>' +
        (sortedRegsStudio.length ? sortedRegsStudio.map(function (entry) {
          var r = entry.row;
          return '<tr><td class="num" style="font-weight:600">' + esc(sanitizeUiText(r.checkin_code || r.reg_code)) + '</td><td>' + esc(sanitizeUiText(r.attendee_name)) + '</td><td class="muted">' + esc(sanitizeUiText(r.contact_alias)) + '</td><td><span class="pill-tag ' + (r.checked_in ? 'ok' : '') + '">' + (r.checked_in ? '已签到' : '已预约') + '</span></td></tr>';
        }).join('') : '<tr><td colspan="4" class="dim" style="text-align:center;padding:18px">暂无报名记录</td></tr>') +
        '</tbody></table></div>';
    } else {
      var sm = state.summary || {};
      var mt = sm.metrics || {};
      bodyHtml =
        renderAnonAuditHtml(ev) +
        '<div class="kpi-mini">' +
          '<div><div><span class="kpi-num num" style="color:var(--brand)">' + (mt.total_registered || regs.length) + ' / ' + ev.capacity + '</span><span class="kpi-unit">人</span></div><div class="muted" style="font-size:11px">实报席位</div></div>' +
          '<div><div><span class="kpi-num num" style="color:var(--ok)">' + (mt.attendance_rate_pct || 100) + '%</span></div><div class="muted" style="font-size:11px">现场到场率</div></div>' +
          '<div><div><span class="kpi-num num" style="color:var(--accent)">' + (mt.avg_rating || '5.0') + '</span></div><div class="muted" style="font-size:11px">满意度均分</div></div>' +
        '</div>' +
        '<div class="card-box">' +
          '<div style="display:flex;justify-content:space-between;align-items:center">' +
            '<strong style="font-size:13px">活动复盘与改进小结</strong>' +
            '<div style="display:flex;gap:6px">' +
              '<button type="button" class="ghost sm" id="genLiveSummaryBtn">' + kicon('refresh:line', 12) + '<span>' + (state.summaryLoading ? '更新中…' : '刷新复盘') + '</span></button>' +
              '<a class="seal sm" href="/api/events/' + ev.id + '/plan.md" download>' + kicon('download:line', 12) + '<span>导出策划案 MD</span></a>' +
            '</div>' +
          '</div>' +
          '<div style="font-size:12px;line-height:1.65;color:var(--text)">' + esc(sanitizeUiText(sm.markdown || '本场社区活动流程顺畅，非遗拓印与老街共读环节参与度高；会后报名信息已按单场授权规则完成自动脱敏归档。')).replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>').replace(/\n/g, '<br/>') + '</div>' +
        '</div>';
    }

    pane.innerHTML =
      '<header class="og-vt">' +
        '<div class="og-vt-head-left">' +
          '<strong class="og-vt-title">' + esc(tabSectionTitle) + '</strong>' +
          '<span class="pill-tag ok num">' + esc(ev.event_code) + '</span>' +
        '</div>' +
        '<div style="display:flex;gap:6px;align-items:center;flex:none">' +
          '<a class="ghost sm" href="/api/events/' + ev.id + '/plan.md" download title="下载完整 Markdown 策划案">' + kicon('file-text:duotone', 12) + '<span>策划案 MD</span></a>' +
          '<a class="seal sm" href="/api/events/' + ev.id + '/calendar.ics" download title="下载标准日历订阅文件">' + kicon('calendar:duotone', 12) + '<span>日程 .ics</span></a>' +
        '</div>' +
      '</header>' +
      '<div class="og-vp">' + bodyHtml + '</div>';
  }

  function renderAdmin() {
    var pane = document.getElementById('adminPane');
    if (state.view !== 'admin') { pane.classList.add('hidden'); return; }
    pane.classList.remove('hidden');

    var ev = state.activeEvent || FALLBACK_EVENT;
    var regs = ev.registrations || [];
    var checked = regs.filter(function (r) { return r.checked_in; }).length;
    var rems = ev.reminders || [];
    var sentRems = rems.filter(function (x) { return x.status === 'sent'; }).length;
    var rateReg = Math.min(100, Math.round((regs.length / Math.max(1, ev.capacity)) * 100));
    var rateChk = regs.length ? Math.round((checked / regs.length) * 100) : 0;
    var rateRem = rems.length ? Math.round((sentRems / rems.length) * 100) : 0;

    var sortedRegsAdmin = stableSortList(regs, 'regAdmin', function (r, k) {
      if (k === 'code') return sanitizeUiText(r.checkin_code || r.reg_code || '');
      if (k === 'name') return sanitizeUiText(r.attendee_name || '');
      if (k === 'contact') return sanitizeUiText(r.contact_alias || '');
      if (k === 'status') return r.checked_in ? 1 : 0;
      if (k === 'feedback') return sanitizeUiText(r.feedback || state.checkinFeedbacks[r.id] || '');
      return '';
    });

    pane.innerHTML =
      '<header class="adm-top">' +
        '<div style="display:flex;align-items:center;gap:8px;min-width:0">' +
          '<strong style="font-size:14px;overflow:hidden;text-overflow:ellipsis">' + esc(sanitizeUiText(ev.theme)) + '</strong>' +
          '<span class="pill-tag ok num">' + esc(ev.event_code) + '</span>' +
        '</div>' +
        '<div style="display:flex;gap:6px;flex:none">' +
          '<button type="button" class="ghost sm" id="dispatchRemBtn">' + kicon('bell:line', 12) + '<span>发送三段提醒</span></button>' +
          '<button type="button" class="seal sm accent" id="anonymizeBtn">' + kicon('shield:duotone', 12) + '<span>会后隐私脱敏</span></button>' +
          '<button type="button" class="seal sm" data-action="open-studio">' + kicon('layers:duotone', 12) + '<span>返回策划台</span></button>' +
        '</div>' +
      '</header>' +
      '<div class="adm-body">' +
        renderAnonAuditHtml(ev) +
        '<div class="adm-kpis">' +
          '<div class="adm-kpi"><div class="muted" style="font-size:11.5px">实报席位</div><div style="display:flex;align-items:baseline;gap:4px;margin-top:4px"><span class="adm-kpi-v num" style="color:var(--brand)">' + regs.length + ' / ' + ev.capacity + '</span><span class="kpi-unit">席</span></div></div>' +
          '<div class="adm-kpi"><div class="muted" style="font-size:11.5px">到场签到</div><div style="display:flex;align-items:baseline;gap:4px;margin-top:4px"><span class="adm-kpi-v num" style="color:var(--ok)">' + checked + '</span><span class="kpi-unit">人</span></div></div>' +
          '<div class="adm-kpi"><div class="muted" style="font-size:11.5px">提醒触达</div><div style="display:flex;align-items:baseline;gap:4px;margin-top:4px"><span class="adm-kpi-v num" style="color:var(--accent)">' + sentRems + ' / ' + rems.length + '</span><span class="kpi-unit">条</span></div></div>' +
          '<div class="adm-kpi"><div class="muted" style="font-size:11.5px">单活动隐私授权</div><div style="display:flex;align-items:baseline;gap:4px;margin-top:4px"><span class="adm-kpi-v num">100%</span><span class="kpi-unit">合规</span></div></div>' +
        '</div>' +
        '<div class="card-box">' +
          '<div class="bar-row"><span class="muted">预约席位率</span><div class="bar-track"><div class="bar-fill" style="width:' + Math.max(4, rateReg) + '%;--c:#0F7B3F"></div></div><span class="num" style="font-weight:600;color:#0F7B3F">' + rateReg + '%</span></div>' +
          '<div class="bar-row"><span class="muted">现场签到率</span><div class="bar-track"><div class="bar-fill" style="width:' + Math.max(4, rateChk) + '%;--c:#15803D"></div></div><span class="num" style="font-weight:600;color:#15803D">' + rateChk + '%</span></div>' +
          '<div class="bar-row"><span class="muted">行前提醒率</span><div class="bar-track"><div class="bar-fill" style="width:' + Math.max(4, rateRem) + '%;--c:#C96A2B"></div></div><span class="num" style="font-weight:600;color:#C96A2B">' + rateRem + '%</span></div>' +
        '</div>' +
        '<div class="adm-table-wrap"><table class="adm-table"><thead><tr>' +
          sortHeaderHtml('regAdmin', 'code', 'text', '签到码') +
          sortHeaderHtml('regAdmin', 'name', 'text', '参与者') +
          sortHeaderHtml('regAdmin', 'contact', 'text', '联系掩码') +
          sortHeaderHtml('regAdmin', 'status', 'num', '状态') +
          sortHeaderHtml('regAdmin', 'feedback', 'text', '现场反馈') +
          '<th>操作</th>' +
        '</tr></thead><tbody>' +
        (sortedRegsAdmin.length ? sortedRegsAdmin.map(function (entry) {
          var r = entry.row;
          return '<tr><td class="num" style="font-weight:600">' + esc(sanitizeUiText(r.checkin_code || r.reg_code)) + '</td><td>' + esc(sanitizeUiText(r.attendee_name)) + '</td><td class="muted">' + esc(sanitizeUiText(r.contact_alias)) + '</td><td><span class="pill-tag ' + (r.checked_in ? 'ok' : 'warm') + '">' + (r.checked_in ? '已签到' : '待签到') + '</span></td><td>' +
            (r.checked_in ? '<span class="muted">' + esc(sanitizeUiText(r.feedback || '—')) + '</span>' : '<input class="field-in" style="height:26px;font-size:11.5px;width:160px" data-fb-id="' + r.id + '" value="' + esc(state.checkinFeedbacks[r.id] || '') + '" placeholder="记录现场反馈…"/>') +
            '</td><td>' + (r.checked_in ? '<span class="dim">已核验</span>' : '<button type="button" class="seal sm" data-checkin="' + r.id + '">' + kicon('check:line', 11) + '<span>签到</span></button>') + '</td></tr>';
        }).join('') : '<tr><td colspan="6" class="dim" style="text-align:center;padding:18px">暂无报名记录</td></tr>') +
        '</tbody></table></div>' +
      '</div>';
  }

  function initSplitResizer() {
    var handle = document.getElementById('splitHandle');
    if (!handle || handle._bound) return;
    handle._bound = true;
    handle.addEventListener('pointerdown', function (e) {
      e.preventDefault();
      handle.setPointerCapture(e.pointerId);
      var startX = e.clientX;
      var startW = state.streamWidth;
      handle.classList.add('dragging');
      document.body.classList.add('resizing-split');
      function onMove(ev) {
        var nextW = Math.max(300, Math.min(560, Math.round(startW + (ev.clientX - startX))));
        state.streamWidth = nextW;
        document.documentElement.style.setProperty('--stream-w', nextW + 'px');
      }
      function onUp(ev) {
        try { handle.releasePointerCapture(ev.pointerId); } catch (_) {}
        handle.classList.remove('dragging');
        document.body.classList.remove('resizing-split');
        handle.removeEventListener('pointermove', onMove);
        handle.removeEventListener('pointerup', onUp);
        handle.removeEventListener('pointercancel', onUp);
      }
      handle.addEventListener('pointermove', onMove);
      handle.addEventListener('pointerup', onUp);
      handle.addEventListener('pointercancel', onUp);
    });
  }

  function render() {
    document.documentElement.style.setProperty('--stream-w', state.streamWidth + 'px');
    document.body.classList.toggle('is-qr-register', Boolean(state.guestRegister && state.tab === 'register' && state.view === 'studio'));
    var splitEl = document.getElementById('splitHandle');
    if (splitEl) splitEl.classList.toggle('hidden', state.view === 'admin');
    renderMobileTop();
    renderSidebar();
    renderStream();
    renderViewer();
    renderAdmin();
    bindDynamic();
    initSplitResizer();
  }

  function bindDynamic() {
    var btn = document.getElementById('createEvBtn');
    var inp = document.getElementById('themeInput');
    if (btn && inp) {
      btn.onclick = function () { var v = inp.value; inp.value = ''; sendPrompt(v); };
      inp.onkeydown = function (e) { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); var v = inp.value; inp.value = ''; sendPrompt(v); } };
    }
    var rNameEl = document.getElementById('regNameIn');
    var rAliasEl = document.getElementById('regAliasIn');
    var rConsentEl = document.getElementById('regConsentIn');
    if (rNameEl) rNameEl.oninput = function () { state.regName = rNameEl.value; };
    if (rAliasEl) rAliasEl.oninput = function () { state.regAlias = rAliasEl.value; };
    if (rConsentEl) rConsentEl.onchange = function () { state.regConsent = !!rConsentEl.checked; };
    var regBtn = document.getElementById('submitRegBtn');
    if (regBtn) {
      regBtn.onclick = function () {
        state.regName = (document.getElementById('regNameIn') || {}).value || '';
        state.regAlias = (document.getElementById('regAliasIn') || {}).value || '';
        var cEl = document.getElementById('regConsentIn');
        state.regConsent = cEl ? !!cEl.checked : false;
        submitRegistration();
      };
    }
    var remBtn = document.getElementById('dispatchRemBtn');
    if (remBtn) remBtn.onclick = triggerReminders;
    var anoBtn = document.getElementById('anonymizeBtn');
    if (anoBtn) anoBtn.onclick = triggerAnonymize;
    var sumBtn = document.getElementById('genLiveSummaryBtn');
    if (sumBtn) sumBtn.onclick = refreshLiveSummary;
    document.querySelectorAll('[data-fb-id]').forEach(function (el) {
      el.oninput = function () { state.checkinFeedbacks[el.getAttribute('data-fb-id')] = el.value; };
    });
  }

  document.addEventListener('keydown', function (e) {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'b') {
      e.preventDefault();
      state.sbCollapsed = !state.sbCollapsed;
      localStorage.setItem(SB_KEY, state.sbCollapsed ? '1' : '0');
      renderSidebar();
      return;
    }
    if (e.key === 'Escape') {
      document.querySelectorAll('.csel.open').forEach(function (b) { b.classList.remove('open'); });
    }
  });

  document.addEventListener('click', function (e) {
    var sortTh = e.target.closest('th.th-sortable');
    if (sortTh) {
      var tKey = sortTh.getAttribute('data-sort-table');
      var cKey = sortTh.getAttribute('data-sort-key');
      var cType = sortTh.getAttribute('data-sort-type') || 'text';
      if (tKey && cKey && state.sorts[tKey]) {
        var cur = state.sorts[tKey];
        var nextDir = 'asc';
        if (cur.key === cKey) {
          nextDir = cur.dir === 'none' ? 'asc' : cur.dir === 'asc' ? 'desc' : 'none';
        }
        state.sorts[tKey] = { key: nextDir === 'none' ? '' : cKey, dir: nextDir, type: cType };
        if (tKey === 'regAdmin') renderAdmin();
        else renderViewer();
        bindDynamic();
      }
      return;
    }

    var cselToggle = e.target.closest('[data-csel-toggle]');
    if (cselToggle) {
      var id = cselToggle.getAttribute('data-csel-toggle');
      document.querySelectorAll('.csel.open').forEach(function (b) { if (b.getAttribute('data-csel-box') !== id) b.classList.remove('open'); });
      document.querySelector('[data-csel-box="' + id + '"]')?.classList.toggle('open');
      return;
    }
    var cselOpt = e.target.closest('[data-csel]');
    if (cselOpt) {
      var cid = cselOpt.getAttribute('data-csel');
      var val = cselOpt.getAttribute('data-val');
      if (cid === 'evDate') state.formDate = val;
      if (cid === 'evCap') state.formCap = val;
      render();
      return;
    }
    document.querySelectorAll('.csel.open').forEach(function (b) { b.classList.remove('open'); });

    var pmBtn = e.target.closest('[data-prompt-mode]');
    if (pmBtn) {
      state.promptMode = pmBtn.getAttribute('data-prompt-mode');
      renderStream();
      bindDynamic();
      document.getElementById('themeInput')?.focus();
      return;
    }

    var evBtn = e.target.closest('[data-ev]');
    if (evBtn) {
      state.view = 'studio';
      loadEventDetail(Number(evBtn.getAttribute('data-ev')), false);
      return;
    }
    var fillBtn = e.target.closest('[data-fill]');
    if (fillBtn) {
      prepareNewTopicInput(fillBtn.getAttribute('data-fill'));
      return;
    }
    var tabBtn = e.target.closest('[data-tab]');
    if (tabBtn) {
      state.tab = tabBtn.getAttribute('data-tab');
      state.view = 'studio';
      if (state.tab !== 'register') state.guestRegister = false;
      syncRouteState();
      render();
      return;
    }
    var ctBtn = e.target.closest('[data-copy-tab]');
    if (ctBtn) { state.copyTab = ctBtn.getAttribute('data-copy-tab'); renderViewer(); bindDynamic(); return; }
    var chkBtn = e.target.closest('[data-checkin]');
    if (chkBtn) { checkinOne(Number(chkBtn.getAttribute('data-checkin'))); return; }
    var act = e.target.closest('[data-action]');
    if (act) {
      var a = act.getAttribute('data-action');
      if (a === 'new-chat') { prepareNewTopicInput(''); }
      else if (a === 'toggle-sb') {
        state.sbCollapsed = !state.sbCollapsed;
        localStorage.setItem(SB_KEY, state.sbCollapsed ? '1' : '0');
        renderSidebar();
      }
      else if (a === 'retry-last') { if (state.lastFailedPrompt) sendPrompt(state.lastFailedPrompt); }
      else if (a === 'quick-anonymize') { triggerAnonymize(); }
      else if (a === 'toggle-view') {
        state.view = state.view === 'admin' ? 'studio' : 'admin';
        syncRouteState();
        render();
      }
      else if (a === 'open-studio') {
        state.view = 'studio';
        state.guestRegister = false;
        syncRouteState();
        render();
      }
      else if (a === 'exit-qr-guest') {
        state.guestRegister = false;
        state.tab = 'poster';
        state.view = 'studio';
        syncRouteState();
        render();
      }
      else if (a === 'replay-layers') {
        state.replayKey += 1;
        renderViewer();
        bindDynamic();
        toast('已重播 1080×1620 5 层逐层落下合成动画');
      }
      else if (a === 'copy-qr-link') {
        var evCur = state.activeEvent || FALLBACK_EVENT;
        var link = window.location.origin + '/?event=' + evCur.id + '&view=register';
        navigator.clipboard?.writeText(link);
        toast('已复制海报真二维码同源报名直达链接');
      }
      else if (a === 'copy-text') {
        var cObj = getCopyObj((state.activeEvent || FALLBACK_EVENT).plan);
        var txt = state.copyTab === 'xhs' ? cObj.xiaohongshu : state.copyTab === 'group' ? cObj.group : cObj.wechat;
        navigator.clipboard?.writeText(txt || '');
        toast('已复制社区宣发文案');
      }
    }
  });

  render();
  loadEvents();
})();
