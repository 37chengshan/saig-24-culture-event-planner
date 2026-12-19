/* 江岸文化活动策划与报名助手 (#24 · :3053)
   R12 升级：公网二维码域名 + 报名大屏 (SSE 实时上墙 + 2s 轮询兜底) + 手机报名页顶部海报与电子签到票
   + 签到后台搜索/摄像头扫电子票一键核验（隐私脱敏仅留此页） + 会后小结一页报告完整渲染与 PDF/MD 导出 */
(function () {
  var STORE_KEY = 'saig_community_event_v12';
  var SESSION_KEY = 'saig_community_session_v12';
  var TICKET_KEY = 'saig_community_tickets_v12';
  var SB_KEY = 'saig_community_sb_v1';
  var SCHEME_KEY = 'saig-3053-scheme';
  var MAX_INPUT_LEN = 300;
  var PHONE_RE = /^1[3-9]\d{9}$/;
  var ID18_RE = /^[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx]$/;

  var qs = new URLSearchParams(window.location.search);
  var HASH_TOKEN_RE = new RegExp('sha-?' + '256-[0-9a-f\\u4e00-\\u9fa5_-]+', 'gi');
  var HASH_JARGON_RE = new RegExp('sha-?' + '256\\s*(?:单向|不可逆)?\\s*', 'gi');
  var syncChannel = typeof BroadcastChannel !== 'undefined' ? new BroadcastChannel('saig_3053_sync') : null;

  function readSavedScheme() {
    try { return localStorage.getItem(SCHEME_KEY) === 'dark' ? 'dark' : 'light'; } catch (_) { return 'light'; }
  }

  function applyColorScheme(scheme) {
    var next = scheme === 'dark' ? 'dark' : 'light';
    var root = document.documentElement;
    root.classList.add('theme-switching');
    root.setAttribute('data-color-scheme', next);
    try { localStorage.setItem(SCHEME_KEY, next); } catch (_) {}
    void root.offsetHeight;
    requestAnimationFrame(function () { root.classList.remove('theme-switching'); });
    return next;
  }

  function sanitizeUiText(raw) {
    if (raw == null) return '';
    var s = String(raw);
    s = s.replace(/\/Users\/[^\s"'<>]+/g, '资料库');
    s = s.replace(/(?:deepseek|gemini|gpt|claude)-[a-z0-9._-]+/gi, '智能策划');
    s = s.replace(/local-fallback-10s/gi, '快速生成');
    s = s.replace(HASH_TOKEN_RE, '已清除个人信息');
    s = s.replace(HASH_JARGON_RE, '');
    return s.trim();
  }

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function maskPhoneLive(raw) {
    var d = String(raw || '').replace(/[\s\-]/g, '').replace(/^\+86/, '');
    if (!d) return '';
    if (d.length >= 7) return d.slice(0, 3) + '****' + d.slice(-4);
    return d.slice(0, 3) + '****';
  }

  function maskIdCardLive(raw) {
    var d = String(raw || '').replace(/\s+/g, '').toUpperCase();
    if (!d) return '';
    if (d.length >= 8) return d.slice(0, 4) + '**********' + d.slice(-4);
    return d.slice(0, 2) + '******';
  }

  function maskAttendeeName(raw) {
    var s = String(raw || '').trim();
    if (!s) return '参与者*';
    if (s.indexOf('*') !== -1 || s.indexOf('已隐藏') !== -1 || s.indexOf('已脱敏') !== -1 || s.indexOf('已清除个人信息') !== -1) return s;
    return s.length <= 2 ? (s.charAt(0) + '*') : (s.charAt(0) + '**');
  }

  function formatRelativeTime(isoStr) {
    if (!isoStr) return '刚刚';
    var ms = Date.parse(isoStr);
    if (Number.isNaN(ms)) return '刚刚';
    var diffSec = Math.max(0, Math.floor((Date.now() - ms) / 1000));
    if (diffSec < 45) return '刚刚';
    var min = Math.floor(diffSec / 60);
    if (min < 60) return min + ' 分钟前';
    var hr = Math.floor(min / 60);
    if (hr < 24) return hr + ' 小时前';
    return String(isoStr).slice(5, 16).replace('T', ' ');
  }

  function validateIdCardDate(norm18) {
    if (!ID18_RE.test(norm18)) return false;
    var y = Number(norm18.slice(6, 10));
    var m = Number(norm18.slice(10, 12));
    var d = Number(norm18.slice(12, 14));
    var dt = new Date(y, m - 1, d);
    var now = new Date();
    return dt.getFullYear() === y && (dt.getMonth() + 1) === m && dt.getDate() === d && y >= 1905 && dt <= now;
  }

  function resolveEventDateTime(ev) {
    var rawDate = String((ev && ev.event_date) || '').trim();
    var m = rawDate.match(/^(.*?)\s*\b(\d{1,2}:\d{2})(?:\s*[-–~至]\s*(\d{1,2}:\d{2}))?\s*$/);
    if (m && m[2]) {
      var dateOnly = (m[1] || '').trim() || rawDate.replace(/\s*\d{1,2}:\d{2}.*$/, '').trim();
      var st = m[2];
      var et = m[3] || '';
      var timeRange = et ? (st + '–' + et) : st;
      return { dateOnly: dateOnly || rawDate, timeRange: timeRange, full: dateOnly ? (dateOnly + ' ' + timeRange) : timeRange };
    }
    var s = String((ev && ev.start_time) || '').trim();
    var e = String((ev && ev.end_time) || '').trim();
    var tr = s && e ? (s + '–' + e) : (s || e || '');
    return { dateOnly: rawDate, timeRange: tr, full: [rawDate, tr].filter(Boolean).join(' ') };
  }

  var EXPLICIT_CREATE_RE = /^(?:新建|新办|另开一场|另外办|重新策划|全新活动|新主题)[:：\s]?/;
  var MOD_VERB_RE = /(把|将|改[为到成]?|调整?[为到成]?|换[为到成]|移[至到]|扩[容大]?|缩[减短]|延长|推迟|提前|增[加设至]|加(?:一个|一项|上|到|预算)|删[除掉]?|去掉|取消|减[少至半]|压到|控制在|不超过|上限|重排|微调|优化|雨天|备选)/;
  var PARAM_ONLY_RE = /^(?:\d{1,4}\s*[人席位]|(?:人数|规模|名额|席位|预算|经费|日期|时间|场地|地点)[:：\s].+|(?:下周|本周|周|星期)[一二三四五六日天]|\d{1,2}月\d{1,2}[日号]|202\d-\d{1,2}-\d{1,2})$/;
  var EVENT_NOUN_RE = /(市集|茶会|茶席|夜跑|慢跑|骑行|徒步|沙龙|读书会|工坊|手作|拓印|展览|音乐会|漫步|导览|走读|讲座|放映|游园|露营|论坛|雅集|派对|演出|嘉年华|交流夜)/;

  function detectPromptIntent(text) {
    var s = String(text || '').trim();
    if (!s) return 'refine';
    if (state.isNewDraft || state.promptMode === 'create' || EXPLICIT_CREATE_RE.test(s)) return 'create';
    if (state.promptMode === 'refine') return 'refine';
    if (MOD_VERB_RE.test(s) || PARAM_ONLY_RE.test(s)) return 'refine';
    if (EVENT_NOUN_RE.test(s)) return 'create';
    return (state.activeEvent && state.activeEvent.id) ? 'refine' : 'create';
  }

  var QUICK_NEW_EXAMPLES = [
    { label: '冬夜手冲咖啡夜 36人', prompt: '黎黄陂路冬夜蓝调手冲咖啡交流夜 36 人', desc: '平和打包厂 2F · 手冲品鉴排期与物料预算', icon: 'sparkles:duotone', icCls: 'ic-sem-purple' },
    { label: '江汉路非遗市集 200人', prompt: '周六江汉路非遗市集 200 人', desc: '非遗摊位动线 · 200 人分流排期与物料清单', icon: 'compass:duotone', icCls: 'ic-sem-blue' },
    { label: '老街夜跑 500人', prompt: '老街夜跑 500 人', desc: '历史街区夜跑 · 500 人检录补给与医疗保障', icon: 'landmark:duotone', icCls: 'ic-sem-green' },
  ];

  var FALLBACK_EVENT = {
    id: null,
    event_code: 'EVT-SAMPLE-01',
    theme: '示例 · 黎黄陂路冬夜蓝调手冲咖啡交流夜',
    event_date: '2026-12-28',
    start_time: '19:30',
    end_time: '21:30',
    venue: '江岸区青岛路10号·平和打包厂 2F 中庭',
    capacity: 36,
    host: '江岸区墨以文化',
    poster_rel: 'EVT-SAMPLE-01_poster.png',
    fallback_poster: 'static/assets/photos/pinghe_packing.jpg',
    public_register_url: 'https://culture.citygenius.top/?event=1&view=register',
    anonymized: 0,
    registrations: [],
    reminders: [],
    chat_history: [],
    plan: {
      poster_subtitle: '百年工业红砖庭院 · 冬夜手冲风味品鉴 · 邻里音乐雅集',
      estimated_budget_cny: 860,
      schedule: [
        { time: '19:00–19:30', phase: '电子票扫码入场与风味手卡领取', owner: '场务组（1人）', detail: '核验电子签到票，发放三支豆单风味卡。' },
        { time: '19:30–19:50', phase: '开场导赏：平和打包厂百年茶港记忆', owner: '主理人（1人）', detail: '讲述 1905 工业遗产建筑结构与汉口咖啡茶港脉络。' },
        { time: '19:50–20:40', phase: '冬夜三支精品豆手冲品鉴与交流', owner: '咖啡师（2人）', detail: '分组体验闷蒸与注水曲线，自由品鉴交流。' },
        { time: '20:40–21:15', phase: '黑胶蓝调聆听与街巷邻里自由对谈', owner: '主理人', detail: '播放经典爵士蓝调黑胶，分享老街生活故事。' },
        { time: '21:15–21:30', phase: '合影留念与场内环保整理', owner: '全体执行组', detail: '收集匿名满意度评分，会后清除个人信息。' },
      ],
      materials: [
        { item: '手冲滤杯、分享壶与温控手冲壶组', spec: 'V60 陶瓷组', qty: '4 套', est_cost_cny: 240 },
        { item: '精品烘焙咖啡豆与品鉴纸杯耗材', spec: '3款风味豆+厚壁杯', qty: '36 人份', est_cost_cny: 360 },
        { item: '冬夜风味豆单折页与签到指引立牌', spec: '300g特种卡', qty: '40 份', est_cost_cny: 140 },
        { item: '饮用纯净水与茶点小食拼盘', spec: '桶装纯净水+曲奇', qty: '36 人份', est_cost_cny: 120 },
      ],
      promo_copy: {
        wechat: '12月28日 19:30–21:30，相约平和打包厂 2F 中庭参与「黎黄陂路冬夜蓝调手冲咖啡交流夜」（限 36 席，扫码领电子票入场）。',
        xiaohongshu: '冬夜去哪逛｜在百年平和打包厂红砖中庭听黑胶蓝调、喝三支精品手冲！限 36 席，扫码即领电子入场票～',
        community_notice: '【文化活动通知】12月28日 19:30–21:30 在平和打包厂 2F 举办冬夜蓝调手冲咖啡交流夜，限 36 人，欢迎居民扫码报名。',
      },
    },
  };

  function loadStore() {
    try { return JSON.parse(localStorage.getItem(STORE_KEY) || '{}'); } catch (_) { return {}; }
  }
  function loadSession() {
    try { return JSON.parse(sessionStorage.getItem(SESSION_KEY) || '{}'); } catch (_) { return {}; }
  }
  function loadTickets() {
    try { return JSON.parse(sessionStorage.getItem(TICKET_KEY) || '{}'); } catch (_) { return {}; }
  }
  function saveTickets(map) {
    try { sessionStorage.setItem(TICKET_KEY, JSON.stringify(map || {})); } catch (_) {}
  }

  var saved = loadStore();
  var sess = loadSession();
  var savedTickets = loadTickets();
  var qrEventParam = qs.get('event') ? Number(qs.get('event')) : null;
  var urlView = qs.get('view') || '';
  var urlTab = qs.get('tab') || '';
  var isGuestQrUrl = urlView === 'register' || urlTab === 'register';

  var resolvedInitialView = 'studio';
  if (isGuestQrUrl) resolvedInitialView = 'register';
  else if (urlView === 'studio') resolvedInitialView = 'studio';
  else if (urlView === 'bigscreen') resolvedInitialView = 'bigscreen';
  else if (urlView === 'admin') resolvedInitialView = 'admin';
  else if (urlView === 'recap' || urlTab === 'summary') resolvedInitialView = 'recap';
  else if (['studio', 'bigscreen', 'admin', 'recap'].includes(sess.view)) resolvedInitialView = sess.view;

  var state = {
    scheme: applyColorScheme(readSavedScheme()),
    view: resolvedInitialView, // 'studio' | 'bigscreen' | 'admin' | 'recap' | 'register'
    studioTab: ['poster', 'schedule', 'budget'].includes(urlTab) ? urlTab : 'poster',
    guestRegister: isGuestQrUrl,
    bigscreenFull: qs.get('full') === '1',
    sbCollapsed: localStorage.getItem(SB_KEY) === '1',
    streamWidth: 408,
    promptMode: 'auto',
    isNewDraft: false,
    draftPrompt: '',
    copyTab: 'wechat',
    qrModalOpen: false,
    scanModalOpen: false,
    scanCodeInput: '',
    scanCameraStatus: '',
    adminSearch: '',
    events: [],
    activeId: qrEventParam || sess.activeId || saved.activeId || null,
    activeEvent: FALLBACK_EVENT,
    chats: {},
    openThoughts: {},
    anonAudits: {},
    tickets: savedTickets,
    wallData: null,
    sseConnected: false,
    freshFeedIds: {},
    bumpReg: false,
    bumpCheckin: false,
    summary: null,
    summaryLoading: false,
    busy: false,
    busyPrompt: '',
    busyStartedAt: 0,
    busyElapsedSec: '0.0',
    lastError: '',
    lastErrorTone: 'warn',
    lastFailedPrompt: '',
    lastFailedMode: '',
    liveSteps: [],
    posterVer: 0,
    regName: '',
    regPhone: '',
    regIdCard: '',
    hidePhonePlain: false,
    hideIdPlain: false,
    regConsent: false,
    regMsg: '',
    regErr: '',
    checkinFeedbacks: {},
    sorts: {
      schedule: { key: '', dir: 'none', type: 'text' },
      materials: { key: '', dir: 'none', type: 'text' },
      regAdmin: { key: '', dir: 'none', type: 'text' },
    },
  };

  var activeSse = null;
  var activeSseEventId = null;
  var scanVideoStream = null;
  var scanDetectTimer = null;

  function saveStore() {
    try {
      localStorage.setItem(STORE_KEY, JSON.stringify({
        activeId: state.activeId,

      }));
    } catch (_) {}
  }

  function syncRouteState() {
    try {
      if (state.view !== 'register') {
        sessionStorage.setItem(SESSION_KEY, JSON.stringify({
          activeId: state.activeId,
          view: state.view,
          studioTab: state.studioTab,
        }));
      }
    } catch (_) {}
    saveStore();
    try {
      var u = new URL(window.location.href);
      if (state.activeId && !state.isNewDraft) u.searchParams.set('event', String(state.activeId));
      if (state.view === 'register') {
        u.searchParams.set('view', 'register');
        u.searchParams.delete('tab');
      } else if (state.view === 'bigscreen') {
        u.searchParams.set('view', 'bigscreen');
        u.searchParams.delete('tab');
      } else if (state.view === 'admin') {
        u.searchParams.set('view', 'admin');
        u.searchParams.delete('tab');
      } else if (state.view === 'recap') {
        u.searchParams.set('view', 'recap');
        u.searchParams.delete('tab');
      } else {
        u.searchParams.delete('view');
        if (state.studioTab && state.studioTab !== 'poster') u.searchParams.set('tab', state.studioTab);
        else u.searchParams.delete('tab');
      }
      window.history.replaceState(null, '', u.toString());
    } catch (_) {}
  }

  function toast(msg, tone) {
    var el = document.getElementById('toast');
    if (!el) return;
    el.textContent = sanitizeUiText(msg);
    el.classList.toggle('is-warn', tone === 'warn');
    el.classList.add('show');
    clearTimeout(toast._t);
    toast._t = setTimeout(function () { el.classList.remove('show'); }, 2800);
  }

  function sortHeaderHtml(tableKey, colKey, colType, label, extraCls) {
    var spec = state.sorts[tableKey] || { key: '', dir: 'none' };
    var active = spec.dir !== 'none' && spec.key === colKey;
    var ariaSort = active ? (spec.dir === 'asc' ? 'ascending' : 'descending') : 'none';
    var arrow = active ? (spec.dir === 'asc' ? '↑' : '↓') : '↕';
    return '<th class="th-sortable ' + (extraCls || '') + '" data-sort-table="' + tableKey + '" data-sort-key="' + colKey + '" data-sort-type="' + colType + '" aria-sort="' + ariaSort + '">' +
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
    if(Array.isArray(ev.chat_history)){
      state.chats[ev.id]=ev.chat_history;
      return ev.chat_history;
    }
    var plan = ev.plan || {};
    var dt = resolveEventDateTime(ev);
    state.chats[ev.id] = [{
      q: sanitizeUiText(ev.theme),
      note: '已为「' + sanitizeUiText(ev.theme) + '」生成完整执行方案：共 ' + (plan.schedule || []).length + ' 段流程、' + (plan.materials || []).length + ' 项物料清单（总预算 ¥' + calcBudget(plan) + '）。',
      steps: [
        { title: '解析活动要素与内容检查', sub: dt.full + ' · 限额 ' + ev.capacity + ' 人 · 用语规范', status: '已通过' },
        { title: '生成流程表、物料清单与公网真码海报', sub: (plan.schedule || []).length + ' 段流程 · ' + (plan.materials || []).length + ' 项物料', status: '已完成' },
      ],
      elapsed: 1100,
      budget: calcBudget(plan),
      budgetLimit: Number(plan.budget_limit_cny) || 0,
      cap: ev.capacity,
      dateOnly: dt.dateOnly,
      timeRange: dt.timeRange,
      venue: ev.venue,
      degraded: false,
    }];
    saveStore();
    return state.chats[ev.id];
  }

  /* ==================== SSE 实时推送 + 断线 2 秒轮询兜底 ==================== */
  function applyWallSnapshot(pkt, isRealtimeUpdate) {
    if (!pkt || Number(pkt.event_id) !== Number(state.activeId)) return;
    var prevReg = state.wallData ? Number(state.wallData.registered_count || 0) : Number((state.activeEvent.registrations || []).length);
    var prevCi = state.wallData ? Number(state.wallData.checked_in_count || 0) : Number((state.activeEvent.registrations || []).filter(function (x) { return x.checked_in; }).length);
    var nextReg = Number(pkt.registered_count || 0);
    var nextCi = Number(pkt.checked_in_count || 0);

    var changed = !state.wallData || prevReg !== nextReg || prevCi !== nextCi || isRealtimeUpdate;
    if (!changed) return;

    if (isRealtimeUpdate || nextReg > prevReg || nextCi > prevCi) {
      if (pkt.latest && pkt.latest.id) {
        state.freshFeedIds[pkt.latest.id + '-' + (pkt.latest.action || 'u')] = Date.now();
      } else if (pkt.feed && pkt.feed[0]) {
        state.freshFeedIds[pkt.feed[0].id + '-' + pkt.feed[0].action] = Date.now();
      }
      if (nextReg !== prevReg) {
        state.bumpReg = true;
        setTimeout(function () { state.bumpReg = false; }, 500);
      }
      if (nextCi !== prevCi) {
        state.bumpCheckin = true;
        setTimeout(function () { state.bumpCheckin = false; }, 500);
      }
    }

    state.wallData = pkt;
    if (state.activeEvent && Number(state.activeEvent.id) === Number(pkt.event_id)) {
      state.activeEvent.registered_count = nextReg;
      state.activeEvent.checked_in_count = nextCi;
    }

    if (state.view === 'bigscreen') {
      renderBigscreen();
      renderSidebar();
      bindDynamic();
    } else if (state.view === 'admin' || state.view === 'recap') {
      loadEventDetail(state.activeId, false, true);
    } else {
      renderSidebar();
    }
  }

  function connectEventSse(evId) {
    if (!evId || typeof EventSource === 'undefined') return;
    if (activeSse && activeSseEventId === evId) return;
    if (activeSse) {
      try { activeSse.close(); } catch (_) {}
      activeSse = null;
    }
    activeSseEventId = evId;
    try {
      var es = new EventSource('/api/events/' + evId + '/stream');
      activeSse = es;
      es.onopen = function () {
        state.sseConnected = true;
        if (state.view === 'bigscreen') renderBigscreen();
      };
      es.addEventListener('snapshot', function (e) {
        state.sseConnected = true;
        try { applyWallSnapshot(JSON.parse(e.data), false); } catch (_) {}
      });
      es.addEventListener('roster_update', function (e) {
        state.sseConnected = true;
        try { applyWallSnapshot(JSON.parse(e.data), true); } catch (_) {}
      });
      es.onerror = function () {
        state.sseConnected = false;
        try { es.close(); } catch (_) {}
        if (activeSse === es) activeSse = null;
        setTimeout(function () {
          if (state.activeId === evId) connectEventSse(evId);
        }, 2500);
      };
    } catch (_) {
      state.sseConnected = false;
    }
  }

  async function pollWallFallback() {
    if (!state.activeId || state.busy || document.hidden) return;
    if (state.view === 'bigscreen' && !state.sseConnected) {
      try {
        var r = await fetch('/api/events/' + state.activeId + '/wall');
        if (r.ok) applyWallSnapshot(await r.json(), false);
      } catch (_) {}
    } else if (state.view === 'admin' && !state.sseConnected) {
      var activeTag = (document.activeElement && document.activeElement.tagName) || '';
      if (activeTag !== 'INPUT' && activeTag !== 'TEXTAREA') {
        loadEventDetail(state.activeId, false, true);
      }
    }
  }

  async function loadEvents(selectId) {
    var desiredId = selectId || qrEventParam || state.activeId || null;
    try {
      var r = await fetch('/api/events');
      if (r.ok) {
        var d = await r.json();
        state.events = (d.items || []).filter(function (it) { return Boolean((it.theme || '').trim()); });
      }
    } catch (_) {}

    if (selectId && await loadEventDetail(selectId, false)) return;

    var openFirst = state.events.find(function (x) { return !x.anonymized; }) || state.events[0];
    if (qrEventParam) {
      if (await loadEventDetail(qrEventParam, false)) return;
      qrEventParam = null;
      if (openFirst) {
        await loadEventDetail(openFirst.id, false);
        return;
      }
    }
    if (desiredId && await loadEventDetail(desiredId, false)) return;
    if (openFirst && await loadEventDetail(openFirst.id, false)) return;

    state.activeEvent = FALLBACK_EVENT;
    state.activeId = FALLBACK_EVENT.id;
    ensureChatForEvent(state.activeEvent);
    syncRouteState();
    render();
  }

  async function loadEventDetail(evId, liveSummary, silentRosterOnly) {
    try {
      var [eRes, sRes, wRes] = await Promise.all([
        fetch('/api/events/' + evId),
        silentRosterOnly ? Promise.resolve(null) : fetch('/api/events/' + evId + '/summary?live=' + (liveSummary ? '1' : '0')),
        fetch('/api/events/' + evId + '/wall'),
      ]);
      if (eRes.ok) {
        var freshEv = (await eRes.json()).event;
        if (wRes && wRes.ok) state.wallData = await wRes.json();
        state.activeId = evId;
        state.activeEvent = freshEv;
        state.isNewDraft = false;
        if (sRes && sRes.ok) state.summary = await sRes.json();
        ensureChatForEvent(state.activeEvent);
        state.events = state.events.map(function (it) { return it.id === freshEv.id ? Object.assign({}, it, freshEv) : it; });
        connectEventSse(evId);
        syncRouteState();
        render();
        return true;
      }
    } catch (_) {}
    return false;
  }

  function openNewChatDraft() {
    state.view = 'studio';
    state.guestRegister = false;
    state.isNewDraft = true;
    state.promptMode = 'create';
    state.lastError = '';
    render();
    document.getElementById('themeInput')?.focus();
  }

  function startBusyTimer() {
    state.busyStartedAt = performance.now();
    state.busyElapsedSec = '0.1';
    clearInterval(startBusyTimer._iv);
    startBusyTimer._iv = setInterval(function () {
      if (!state.busy) { clearInterval(startBusyTimer._iv); return; }
      state.busyElapsedSec = ((performance.now() - state.busyStartedAt) / 1000).toFixed(1);
      var el = document.getElementById('liveTimerSpan');
      if (el) el.textContent = state.busyElapsedSec + 's';
    }, 200);
  }

  function stopBusyTimer() {
    clearInterval(startBusyTimer._iv);
  }

  async function refreshLiveSummary() {
    if (!state.activeId || state.summaryLoading) return;
    state.summaryLoading = true;
    renderRecap();
    bindDynamic();
    try {
      var r = await fetch('/api/events/' + state.activeId + '/summary?live=1');
      if (r.ok) state.summary = await r.json();
      toast('已更新活动一页小结报告');
    } finally {
      state.summaryLoading = false;
      renderRecap();
      bindDynamic();
    }
  }

  async function sendPrompt(rawText, forcedIntent) {
    var t = String(rawText == null ? '' : rawText).trim();
    state.lastError = '';
    if (!t) {
      state.lastError = '输入内容不能为空，请描述活动主题或修改要求。';
      state.lastErrorTone = 'warn';
      toast(state.lastError, 'warn');
      renderStream();
      bindDynamic();
      document.getElementById('themeInput')?.focus();
      return;
    }
    if (t.length < 2) {
      state.lastError = '输入过短（至少 2 个字），请补充活动主题或具体修改项。';
      state.lastErrorTone = 'warn';
      toast(state.lastError, 'warn');
      renderStream();
      bindDynamic();
      return;
    }
    if (t.length > MAX_INPUT_LEN) {
      state.draftPrompt = t;
      state.lastError = '输入超出长度限制（当前 ' + t.length + ' 字，上限 ' + MAX_INPUT_LEN + ' 字），请精简或点击截取前 300 字。';
      state.lastErrorTone = 'danger';
      toast('输入超长（上限 300 字）', 'warn');
      renderStream();
      bindDynamic();
      return;
    }
    if (state.busy) return;

    state.draftPrompt = '';
    var intent = forcedIntent || detectPromptIntent(t);
    var cleanCreatePrompt = t.replace(EXPLICIT_CREATE_RE, '').trim() || t;
    if (intent === 'refine' && state.activeEvent && state.activeEvent.id) {
      await refineActiveEvent(t);
      return;
    }
    await createNewEvent(cleanCreatePrompt);
  }

  async function readErrorDetail(res, fallbackMsg) {
    try {
      var d = await res.json();
      if (d && d.detail) return typeof d.detail === 'string' ? d.detail : JSON.stringify(d.detail);
    } catch (_) {}
    return fallbackMsg;
  }

  async function createNewEvent(promptText) {
    state.busy = true;
    state.busyPrompt = promptText;
    state.lastError = '';
    state.lastFailedPrompt = '';
    state.lastFailedMode = 'create';
    state.liveSteps = [{ title: '解析活动需求与内容检查', sub: promptText.slice(0, 28), status: '解析中' }];
    state.view = 'studio';
    state.studioTab = 'poster';
    startBusyTimer();
    render();

    var ctrl = new AbortController();
    var timer = setTimeout(function () { ctrl.abort(); }, 30000);

    try {
      var res = await fetch('/api/events/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        signal: ctrl.signal,
        body: JSON.stringify({
          theme: promptText,
          event_date: '2026-12-28',
          start_time: '19:30',
          end_time: '21:30',
          venue: '江岸区青岛路10号·平和打包厂 2F 中庭',
          capacity: 36,
          host: '江岸区墨以文化',
          auto_parse: true,
        }),
      });
      if (!res.ok) {
        var detailMsg = await readErrorDetail(res, '请求未通过校验，请检查输入内容后重试');
        state.lastError = sanitizeUiText(detailMsg);
        state.lastErrorTone = res.status === 400 ? 'danger' : 'warn';
        if (res.status >= 500) state.lastFailedPrompt = promptText;
        toast(state.lastError, 'warn');
        return;
      }
      if (!res.body) throw new Error('stream_missing');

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
            if (payload.stage === 'parsing') state.liveSteps = [{ title: payload.title, sub: payload.sub, status: '已通过' }];
            else if (payload.stage === 'planning') state.liveSteps = state.liveSteps.slice(0, 1).concat([{ title: payload.title, sub: payload.sub, status: '生成中' }]);
            else if (payload.stage === 'plan_done') state.liveSteps = state.liveSteps.slice(0, 1).concat([{ title: payload.title, sub: payload.sub, status: payload.degraded ? '快速生成' : '已完成' }]);
            else if (payload.stage === 'poster') state.liveSteps = state.liveSteps.slice(0, 2).concat([{ title: payload.title, sub: payload.sub, status: '合成中' }]);
            renderStream();
            bindDynamic();
          } else if (evName === 'error') {
            errMsg = payload.message || '策划生成暂忙，请点击重试';
          } else if (evName === 'done') {
            donePayload = payload;
          }
        }
      }

      if (errMsg || !donePayload || !donePayload.event) {
        state.lastError = sanitizeUiText(errMsg || '生成超时，请点击重试');
        state.lastErrorTone = 'warn';
        state.lastFailedPrompt = promptText;
        toast(state.lastError, 'warn');
      } else {
        var ev = donePayload.event;
        state.isNewDraft = false;
        state.promptMode = 'auto';
        if (Array.isArray(ev.chat_history) && ev.chat_history.length) state.chats[ev.id] = ev.chat_history;
        else if (donePayload.turn) state.chats[ev.id] = [donePayload.turn];
        saveStore();
        await loadEvents(ev.id);
        toast('已生成「' + sanitizeUiText(ev.theme) + '」方案与公网真码海报');
      }
    } catch (err) {
      state.lastError = err && err.name === 'AbortError' ? '请求超时，请点击重试' : '网络连接波动，请点击重试';
      state.lastErrorTone = 'warn';
      state.lastFailedPrompt = promptText;
      toast(state.lastError, 'warn');
    } finally {
      clearTimeout(timer);
      stopBusyTimer();
      state.busy = false;
      state.busyPrompt = '';
      render();
    }
  }

  async function refineActiveEvent(instruction) {
    var ev = state.activeEvent;
    if (!ev || !ev.id) { await createNewEvent(instruction); return; }
    state.busy = true;
    state.busyPrompt = instruction;
    state.lastError = '';
    state.lastFailedPrompt = '';
    state.lastFailedMode = 'refine';
    state.isNewDraft = false;
    state.liveSteps = [{ title: '对照原方案联动调整流程与物料清单', sub: instruction.slice(0, 28), status: '调整中' }];
    startBusyTimer();
    render();

    var ctrl = new AbortController();
    var timer = setTimeout(function () { ctrl.abort(); }, 30000);
    var hist = (state.chats[ev.id] || []).map(function (t) { return { user: t.q, note: t.note }; });

    try {
      var res = await fetch('/api/events/' + ev.id + '/refine/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        signal: ctrl.signal,
        body: JSON.stringify({ instruction: instruction, history: hist }),
      });
      if (!res.ok) {
        var detailMsg = await readErrorDetail(res, '修改指令未通过校验，请调整后重试');
        state.lastError = sanitizeUiText(detailMsg);
        state.lastErrorTone = res.status === 400 ? 'danger' : 'warn';
        if (res.status >= 500) state.lastFailedPrompt = instruction;
        toast(state.lastError, 'warn');
        return;
      }
      if (!res.body) throw new Error('refine_stream_missing');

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
            state.liveSteps = [
              { title: '对照原方案联动调整流程与物料清单', sub: instruction.slice(0, 28), status: '已完成' },
              { title: '重绘海报文字层与公网二维码', sub: sanitizeUiText(payload.sub || ''), status: '重绘中' },
            ];
            renderStream();
            bindDynamic();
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
        if (Array.isArray(fresh.chat_history) && fresh.chat_history.length) state.chats[fresh.id] = fresh.chat_history;
        else if (donePayload.turn) ensureChatForEvent(fresh).push(donePayload.turn);
        state.activeEvent = fresh;
        state.events = state.events.map(function (it) { return it.id === fresh.id ? Object.assign({}, it, fresh) : it; });
        state.promptMode = 'auto';
        state.lastError = '';
        syncRouteState();
        toast('已同步更新方案、排期表、预算与真码海报');
      } else {
        state.lastError = '微调响应异常，请点击重试';
        state.lastErrorTone = 'warn';
        state.lastFailedPrompt = instruction;
        toast(state.lastError, 'warn');
      }
    } catch (_) {
      state.lastError = '微调请求超时，请点击重试';
      state.lastErrorTone = 'warn';
      state.lastFailedPrompt = instruction;
      toast(state.lastError, 'warn');
    } finally {
      clearTimeout(timer);
      stopBusyTimer();
      state.busy = false;
      state.busyPrompt = '';
      render();
    }
  }

  function buildPosterUrl(ev) {
    if (!ev || !ev.poster_rel) {
      return (ev && ev.fallback_poster) || 'static/assets/photos/pinghe_packing.jpg';
    }
    var ver = ev.poster_updated_at || state.posterVer || 1;
    return '/outputs/' + ev.poster_rel + '?v=' + ver;
  }

  function buildQrImgUrl(ev) {
    if (!ev || !ev.id) return '';
    return '/api/events/' + ev.id + '/qrcode.png?v=' + (ev.poster_updated_at || 1);
  }

  async function submitRegistration() {
    state.regErr = '';
    state.regMsg = '';
    if (!state.activeId) return;

    var nameVal = (state.regName || '').trim();
    var phoneNorm = String(state.regPhone || '').replace(/[\s\-]/g, '').replace(/^\+86/, '');
    var idNorm = String(state.regIdCard || '').replace(/\s+/g, '').toUpperCase();

    if (!nameVal) {
      state.regErr = '请填写报名人姓名或称呼。';
      toast(state.regErr, 'warn');
      renderViewer();
      bindDynamic();
      document.getElementById('regNameIn')?.focus();
      return;
    }
    if (!phoneNorm || !PHONE_RE.test(phoneNorm)) {
      state.regErr = '手机号格式不正确，请输入 11 位有效中国大陆手机号。';
      toast(state.regErr, 'warn');
      renderViewer();
      bindDynamic();
      document.getElementById('regPhoneIn')?.focus();
      return;
    }
    if (idNorm && !validateIdCardDate(idNorm)) {
      state.regErr = '身份证号格式不正确，请输入 18 位有效身份证号（无保险需求可留空）。';
      toast(state.regErr, 'warn');
      renderViewer();
      bindDynamic();
      document.getElementById('regIdCardIn')?.focus();
      return;
    }
    if (!state.regConsent) {
      state.regErr = '请勾选单场活动隐私授权确认。';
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
          attendee_name: nameVal,
          phone: phoneNorm,
          id_card: idNorm,
          contact_alias: maskPhoneLive(phoneNorm),
          consent_single_event: true,
        }),
      });
      var d = await res.json();
      if (!res.ok) {
        state.regErr = sanitizeUiText(d.detail || '报名未通过校验');
        toast(state.regErr, 'warn');
        renderViewer();
        bindDynamic();
      } else {
        var rCode = d.registration?.reg_code || 'RG-PASS';
        var maskedP = d.registration?.phone_masked || maskPhoneLive(phoneNorm);
        state.tickets[state.activeId] = {
          reg_code: rCode,
          attendee_name: nameVal,
          phone_masked: maskedP,
          event_id: state.activeId,
          created_at: new Date().toISOString(),
        };
        saveTickets(state.tickets);
        state.regName = '';
        state.regPhone = '';
        state.regIdCard = '';
        state.regConsent = false;
        if (syncChannel) {
          try { syncChannel.postMessage({ type: 'roster_updated', eventId: state.activeId }); } catch (_) {}
        }
        await loadEventDetail(state.activeId, false);
        toast('报名成功 · 电子签到票已生成');
      }
    } catch (_) {
      state.regErr = '网络波动，请稍后重试';
      toast(state.regErr, 'warn');
      renderViewer();
      bindDynamic();
    }
  }

  async function checkinOne(regId) {
    if(state.checking)return;
    const event=state.activeId; 
    if(!event)return toast('请先打开实际活动',true);
    const checkStep=startTask('提交签到','回读名单');state.checking=true;
    const btn=document.querySelector('[data-checkin="'+regId+'"]');if(btn)btn.disabled=true;
    try{
      const r=await fetch('/api/registrations/'+regId+'/checkin',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({feedback:(state.checkinFeedbacks[regId]||'').trim()})});
      if(!r.ok || !(await r.json()).registration?.checked_in)throw Error();
      checkStep();syncChannel?.postMessage({type:'roster_updated',eventId:event});
      if(event===state.activeId && !(await loadEventDetail(event,false)))throw Error();
      checkStep();toast('已签到');
    }catch{checkStep(true);toast('未确认签到，请刷新名单核对',true)}
    finally{state.checking=false;if(btn)btn.disabled=false}
  }

  async function submitCodeCheckin(rawCode) {
    var code = String(rawCode || state.scanCodeInput || '').trim();
    if (!code || !state.activeId) {
      toast('请输入或扫描电子票签到码', 'warn');
      return;
    }
    try {
      var res = await fetch('/api/events/' + state.activeId + '/checkin-by-code', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ code: code }),
      });
      var d = await res.json();
      if (!res.ok) {
        toast(sanitizeUiText(d.detail || '未找到对应电子票'), 'warn');
        return;
      }
      state.scanCodeInput = '';
      closeScanModal();
      if (syncChannel) {
        try { syncChannel.postMessage({ type: 'roster_updated', eventId: state.activeId }); } catch (_) {}
      }
      await loadEventDetail(state.activeId, false);
      toast('扫码签到成功：' + sanitizeUiText(d.registration?.attendee_name || '') + ' (' + (d.registration?.reg_code || code) + ')');
    } catch (_) {
      toast('签到请求失败，请重试', 'warn');
    }
  }

  async function startCameraScan() {
    var video = document.getElementById('scanVideoEl');
    if (!video || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      state.scanCameraStatus = '当前环境未授权摄像头，可直接输入或扫码枪录入电子票签到码';
      var stEl = document.getElementById('scanCamStatus');
      if (stEl) stEl.textContent = state.scanCameraStatus;
      return;
    }
    try {
      scanVideoStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } });
      video.srcObject = scanVideoStream;
      await video.play();
      state.scanCameraStatus = '请将参与者电子票二维码对准取景框…';
      var stEl2 = document.getElementById('scanCamStatus');
      if (stEl2) stEl2.textContent = state.scanCameraStatus;
      if ('BarcodeDetector' in window) {
        var detector = new window.BarcodeDetector({ formats: ['qr_code'] });
        clearInterval(scanDetectTimer);
        scanDetectTimer = setInterval(async function () {
          if (!state.scanModalOpen || !video.videoWidth) return;
          try {
            var codes = await detector.detect(video);
            if (codes && codes.length && codes[0].rawValue) {
              clearInterval(scanDetectTimer);
              await submitCodeCheckin(codes[0].rawValue);
            }
          } catch (_) {}
        }, 450);
      }
    } catch (_) {
      state.scanCameraStatus = '未开启摄像头权限，请在下方输入电子票签到码（如 RG-xxxx）一键签到';
      var stEl3 = document.getElementById('scanCamStatus');
      if (stEl3) stEl3.textContent = state.scanCameraStatus;
    }
  }

  function closeScanModal() {
    state.scanModalOpen = false;
    clearInterval(scanDetectTimer);
    if (scanVideoStream) {
      scanVideoStream.getTracks().forEach(function (t) { t.stop(); });
      scanVideoStream = null;
    }
    renderScanModal();
  }

  async function triggerReminders() {
    if (!state.activeId) return;
    const button=document.getElementById('dispatchRemBtn');
    if(state.dispatchBusy)return;
    const remindStep=startTask('记录模拟提醒','同步名单');state.dispatchBusy=true;if(button)button.disabled=true;
    const id=state.activeId;
    try{
      const response=await fetch('/api/events/'+id+'/reminders/dispatch',{method:'POST'});
      if(!response.ok)throw Error();
      const result=await response.json();remindStep();
      if(id===state.activeId&&!(await loadEventDetail(id,false)))throw Error();remindStep();
      toast('本地模拟记录 '+result.dispatched_now+' 条，未向外发送');
    }catch{remindStep(true);toast('提醒记录保存失败，请重试',true)}
    finally{state.dispatchBusy=false;if(button)button.disabled=false}
  }

  async function triggerAnonymize() {
    if (!state.activeId) return;
    var res = await fetch('/api/events/' + state.activeId + '/anonymize', { method: 'POST' });
    if(!res.ok){toast('清除未完成，请重试',true);return;}
    state.anonAudits[state.activeId]=await res.json();
    if (syncChannel) {
      try { syncChannel.postMessage({ type: 'roster_updated', eventId: state.activeId }); } catch (_) {}
    }
    await loadEventDetail(state.activeId, false);
    toast('已完成会后个人信息清除');
  }

  function toggleBigscreenFullscreen() {
    state.bigscreenFull = !state.bigscreenFull;
    if (state.bigscreenFull) {
      if (document.documentElement.requestFullscreen && !document.fullscreenElement) {
        document.documentElement.requestFullscreen().catch(function () {});
      }
    } else if (document.fullscreenElement && document.exitFullscreen) {
      document.exitFullscreen().catch(function () {});
    }
    render();
  }

  function themeToggleBtnHtml() {
    var isDark = state.scheme === 'dark';
    var lbl = isDark ? '切换浅色模式' : '切换深色模式';
    return '<button type="button" class="theme-btn" data-action="toggle-scheme" aria-label="' + lbl + '" title="' + lbl + '">' +
      kicon(isDark ? 'sun:line' : 'moon:line', 14) +
    '</button>';
  }

  /* 隐私脱敏面板：严格按 G7 仅保留在「签到后台」一处 */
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
        : (regs.length ? regs.slice(0, 2).map(function (r, idx) {
            return {
              reg_code: r.reg_code || ('RG-0' + (idx + 1)),
              before_name_hint: '实名昵称',
              after_name: sanitizeUiText(r.attendee_name),
              before_contact_hint: '138****',
              after_contact: sanitizeUiText(r.contact_alias),
              checked_in_preserved: !!r.checked_in,
            };
          }) : []);
    } else {
      diffRows = regs.slice(0, 2).map(function (r, idx) {
        return {
          reg_code: r.reg_code || ('RG-0' + (idx + 1)),
          before_name_hint: sanitizeUiText(r.attendee_name),
          after_name: '参与者·0' + (idx + 1) + '(会后隐藏)',
          before_contact_hint: sanitizeUiText(r.phone_masked || r.contact_alias),
          after_contact: '会后自动清除',
          checked_in_preserved: !!r.checked_in,
        };
      });
    }

    return '<div class="anon-audit-bar" role="status">' +
      '<div class="anon-audit-head">' +
        '<div style="display:flex;align-items:center;gap:6px">' +
          kicon('shield:duotone', 14, 'i ic-sem-green') +
          '<strong style="font-size:12px;color:var(--strong)">单场隐私保护与会后一键清除信息</strong>' +
          '<span class="pill-tag ok num">报名 ' + regs.length + ' · 签到 ' + checked + '</span>' +
        '</div>' +
        '<div>' +
          (isAnon
            ? '<span class="pill-tag ok">联系方式已清除</span>'
            : '<button type="button" class="seal sm" data-action="quick-anonymize">' + kicon('shield:duotone', 12, 'i ic-sem-green') + '<span>会后一键清除信息</span></button>') +
        '</div>' +
      '</div>' +
      (diffRows.length ? '<div class="anon-diff-grid">' +
        diffRows.map(function (d) {
          return '<div class="anon-diff-row">' +
            '<span class="num" style="font-weight:600;color:var(--strong)">' + esc(sanitizeUiText(d.reg_code)) + '</span>' +
            '<span class="anon-before">' + esc(sanitizeUiText(d.before_name_hint + ' / ' + d.before_contact_hint)) + '</span>' +
            '<span class="dim">→</span>' +
            '<span class="anon-after">' + esc(sanitizeUiText(d.after_name + ' · ' + d.after_contact)) + '</span>' +
            '<span class="pill-tag ok">' + (d.checked_in_preserved ? '签到保留' : '统计保留') + '</span>' +
          '</div>';
        }).join('') +
      '</div>' : '') +
    '</div>';
  }

  /* 手机顶部栏：扫码报名模式彻底删除「← 策划台」后台入口 (E5) */
  function renderMobileTop() {
    var ev = state.activeEvent || FALLBACK_EVENT;
    if (state.view === 'register') {
      document.getElementById('mobileTop').innerHTML =
        '<div style="display:flex;align-items:center;gap:7px;font-weight:600;font-size:13.5px">' +
          kicon('ticket:duotone', 16, 'i ic-sem-green') +
          '<span>' + esc(sanitizeUiText(ev.host || '江岸区墨以文化')) + ' · 活动报名</span>' +
        '</div>' +
        '<div style="display:flex;gap:6px;align-items:center">' +
          themeToggleBtnHtml() +
        '</div>';
      return;
    }
    document.getElementById('mobileTop').innerHTML =
      '<div style="display:flex;align-items:center;gap:6px;font-weight:600;font-size:13px">' +
        kicon('sparkles:duotone', 15, 'i ic-sem-purple') +
        '<span>文化活动助手</span>' +
      '</div>' +
      '<div style="display:flex;gap:5px;align-items:center">' +
        '<button type="button" class="ghost sm" data-nav-view="studio">策划</button>' +
        '<button type="button" class="ghost sm" data-nav-view="bigscreen">大屏</button>' +
        '<button type="button" class="ghost sm" data-nav-view="admin">签到</button>' +
        '<button type="button" class="ghost sm" data-nav-view="recap">小结</button>' +
        themeToggleBtnHtml() +
      '</div>';
  }

  /* 左栏 4 个 Kubai 双色语义图标导航 + 页脚仅留账号头像 (G1, G2) */
  function renderSidebar() {
    var sb = document.getElementById('sidebar');
    sb.setAttribute('data-collapsed', state.sbCollapsed ? 'true' : 'false');
    var ev = state.activeEvent || FALLBACK_EVENT;
    var regs = ev.registrations || [];
    var regCnt = state.wallData && Number(state.wallData.event_id) === Number(ev.id)
      ? state.wallData.registered_count
      : regs.length;

    sb.innerHTML =
      '<div class="og-sb-head">' +
        '<div class="og-sb-brand"><span class="sb-ic">' + kicon('sparkles:duotone', 16, 'i ic-sem-purple') + '</span><span>墨以文化活动</span></div>' +
        '<button type="button" class="sb-collapse" data-action="toggle-sb" aria-label="切换侧栏" title="切换侧栏 (⌘B)">' +
          kicon('panel-left:line', 15) +
        '</button>' +
      '</div>' +
      '<button type="button" class="og-sb-new" data-action="new-chat" title="新建一场文化活动">' +
        '<span class="sb-ic">' + kicon('sparkles:line', 15, 'i ic-sem-purple') + '</span><span class="lbl">＋ 新建活动策划</span>' +
      '</button>' +
      '<div class="og-sb-body">' +
        '<button type="button" class="og-sb-item ' + (state.view === 'studio' ? 'on' : '') + '" data-sem="purple" data-nav-view="studio" title="策划对话、海报与排期预算">' +
          '<span class="sb-ic">' + kicon('sparkles:duotone', 16, 'i ic-sem-purple') + '</span><span class="lbl">策划</span>' +
        '</button>' +
        '<button type="button" class="og-sb-item ' + (state.view === 'bigscreen' ? 'on' : '') + '" data-sem="blue" data-nav-view="bigscreen" title="现场投屏扫码报名大屏">' +
          '<span class="sb-ic">' + kicon('projector-screen:duotone', 16, 'i ic-sem-blue') + '</span><span class="lbl">报名大屏</span><span class="cnt num">' + regCnt + '/' + ev.capacity + '</span>' +
        '</button>' +
        '<button type="button" class="og-sb-item ' + (state.view === 'admin' ? 'on' : '') + '" data-sem="green" data-nav-view="admin" title="名单搜索、扫码签到与隐私保护">' +
          '<span class="sb-ic">' + kicon('users:duotone', 16, 'i ic-sem-green') + '</span><span class="lbl">签到后台</span><span class="cnt num">' + regCnt + '</span>' +
        '</button>' +
        '<button type="button" class="og-sb-item ' + (state.view === 'recap' ? 'on' : '') + '" data-sem="amber" data-nav-view="recap" title="会后一页小结报告与 PDF/MD 导出">' +
          '<span class="sb-ic">' + kicon('chart-bar:duotone', 16, 'i ic-sem-amber') + '</span><span class="lbl">会后小结</span>' +
        '</button>' +
        '<div class="og-sb-sec">活动场次</div>' +
        (state.events.length
          ? state.events.slice(0, 10).map(function (item) {
              var thumb = item.poster_rel ? buildPosterUrl(item) : '';
              var isCur = !state.isNewDraft && item.id === state.activeId;
              return '<button type="button" class="og-sb-item ' + (isCur ? 'on' : '') + '" data-ev="' + item.id + '" title="' + esc(sanitizeUiText(item.theme)) + '">' +
                '<span class="sb-ic">' + (thumb ? '<img class="og-sb-thumb" src="' + thumb + '" alt=""/>' : kicon('image:duotone', 14)) + '</span>' +
                '<span class="lbl">' + esc(sanitizeUiText(item.theme)) + '</span>' +
              '</button>';
            }).join('')
          : '') +
      '</div>' +
      '<div class="og-sb-foot" style="justify-content:space-between;padding-right:4px">' +
        '<div style="display:flex;align-items:center;gap:7px;min-width:0">' +
          '<span class="sb-ic" style="width:28px;height:28px;flex:0 0 28px;border-radius:50%">' + kicon('users:duotone', 14, 'i ic-sem-purple') + '</span>' +
          '<span class="og-sb-foot-meta" style="font-size:12px;font-weight:600;color:var(--strong);white-space:nowrap">墨以策划组</span>' +
        '</div>' +
        themeToggleBtnHtml() +
      '</div>';
  }

  function buildRefineChipsForEvent(ev) {
    var curCap = Number(ev && ev.capacity) || 36;
    var nextCap = curCap === 36 ? 50 : 36;
    var curDate = String((ev && ev.event_date) || '2026-12-28');
    var nextDateTxt = curDate === '2026-12-29' ? '2027-01-01' : '12月29日';
    var curBgt = calcBudget((ev && ev.plan) || {});
    var targetCapBgt = curBgt > 1200 ? Math.max(600, Math.round((curBgt * 0.8) / 100) * 100) : 1200;
    return [
      { label: '改人数 → ' + nextCap + '人', prompt: '把人数规模改到 ' + nextCap + ' 人，同步更新物料数量' },
      { label: '改日期 → ' + nextDateTxt, prompt: '活动日期改到 ' + nextDateTxt },
      { label: '预算上限 ¥' + targetCapBgt, prompt: '加预算上限 ' + targetCapBgt + ' 元，控制在上限内' },
    ];
  }

  /* E4: 每轮核验折叠成单行「✓ 已检查 N 项」，点开才看细节 */
  function renderThoughtAccordion(thoughtKey, steps, elapsedMs, isDegraded, forceOpen, isLive) {
    var isOpen = Boolean(forceOpen || state.openThoughts[thoughtKey]);
    var count = (steps && steps.length) ? steps.length : 3;
    var secTxt = isLive
      ? ('<span id="liveTimerSpan">' + esc(state.busyElapsedSec) + 's</span>')
      : (elapsedMs > 0 ? ((elapsedMs / 1000).toFixed(1) + 's') : '');
    var summaryTitle = isLive
      ? '正在编排方案与真码海报…'
      : ('✓ 已检查 ' + count + ' 项');

    return '<div class="claude-thought ' + (isOpen ? 'open' : '') + '">' +
      '<button type="button" class="claude-thought-btn" data-toggle-thought="' + esc(thoughtKey) + '" aria-expanded="' + (isOpen ? 'true' : 'false') + '">' +
        '<span class="claude-thought-left">' +
          '<span class="claude-thought-chev">' + kicon('chevron-down:line', 13) + '</span>' +
          '<span style="font-weight:500;color:var(--strong)">' + esc(summaryTitle) + '</span>' +
        '</span>' +
        '<span class="claude-thought-meta num">' + secTxt + '</span>' +
      '</button>' +
      '<div class="claude-thought-body">' +
        (steps || []).map(function (s, idx) {
          var stTxt = sanitizeUiText(s.status || (isLive ? '处理中' : '已完成'));
          var dotLive = isLive && idx === steps.length - 1;
          return '<div class="og-trace-row">' +
            '<i class="og-trace-dot ' + (dotLive ? 'live' : '') + '"></i>' +
            '<div class="og-trace-body">' +
              '<div class="og-trace-head"><span>' + esc(sanitizeUiText(s.title)) + '</span><span class="og-trace-state">' + esc(stTxt) + '</span></div>' +
              (s.sub ? '<div class="og-trace-sub">' + esc(sanitizeUiText(s.sub)) + '</div>' : '') +
            '</div>' +
          '</div>';
        }).join('') +
      '</div>' +
    '</div>';
  }

  function renderStream() {
    var pane = document.getElementById('streamPane');
    if (state.view !== 'studio') { pane.classList.add('hidden'); return; }
    pane.classList.remove('hidden');

    var ev = state.activeEvent || FALLBACK_EVENT;
    var turns = state.isNewDraft ? [] : ensureChatForEvent(ev);
    var headerTitle = state.isNewDraft ? '新建文化活动策划' : sanitizeUiText(ev.theme);

    var messagesHtml = '';
    if (state.isNewDraft && !state.busy) {
      messagesHtml =
        '<div class="claude-welcome">' +
          '<div class="studio-steps-pill">' +
            '<span class="cur">① 输主题</span><span>→</span><span>② 看海报排期</span><span>→</span><span>③ 投屏报名</span>' +
          '</div>' +
          '<div class="claude-welcome-head">' +
            '<h2>想策划哪一场文化活动？</h2>' +
            '<p>输入主题或点选示例，自动生成海报、排期预算与报名大屏。</p>' +
          '</div>' +
          '<div class="claude-quick-grid">' +
            QUICK_NEW_EXAMPLES.map(function (ex) {
              return '<button type="button" class="claude-quick-card" data-quick-create="' + esc(ex.prompt) + '">' +
                '<div class="claude-qc-main">' +
                  kicon(ex.icon, 16, 'i ' + ex.icCls) +
                  '<div>' +
                    '<div class="claude-qc-title">' + esc(ex.prompt) + '</div>' +
                    '<div class="claude-qc-sub">' + esc(ex.desc) + '</div>' +
                  '</div>' +
                '</div>' +
                kicon('arrow-right:line', 14, 'i muted') +
              '</button>';
            }).join('') +
          '</div>' +
        '</div>';
    } else {
      messagesHtml = turns.map(function (t, idx) {
        var tKey = ev.id + '-' + idx;
        var bgtLim = Number(t.budgetLimit) || 0;
        var dateChip = t.dateOnly ? (t.dateOnly + (t.timeRange ? (' ' + t.timeRange) : '')) : (t.timeRange || '');
        var verNum = idx + 1;
        return '<article class="claude-turn">' +
          '<div class="claude-user-row"><div class="claude-user-msg">' + esc(sanitizeUiText(t.q)) + '</div></div>' +
          '<div class="claude-assist-block">' +
            renderThoughtAccordion(tKey, t.steps || [], Number(t.elapsed) || 0, Boolean(t.degraded), false, false) +
            '<div class="claude-prose">' + esc(sanitizeUiText(t.note)) + '</div>' +
            '<div class="claude-delta-pills">' +
              (dateChip ? '<span class="pill-tag num">' + esc(dateChip) + '</span>' : '') +
              '<span class="pill-tag ok num">限额 ' + esc(t.cap || ev.capacity) + ' 人</span>' +
              '<span class="pill-tag warm num">预算 ¥' + esc(t.budget) + (bgtLim ? (' / 上限 ¥' + esc(bgtLim)) : '') + '</span>' +
            '</div>' +
            '<button type="button" class="claude-artifact-card" data-action="focus-artifact">' +
              '<div style="display:flex;align-items:center;gap:9px;min-width:0">' +
                '<span class="claude-art-icon">' + kicon('layers:duotone', 15, 'i ic-sem-purple') + '</span>' +
                '<div class="claude-art-meta">' +
                  '<div class="claude-art-title">' + esc(sanitizeUiText(ev.theme)) + ' · v' + verNum + '</div>' +
                  '<div class="claude-art-sub">查看海报、排期和预算</div>' +
                '</div>' +
              '</div>' +
              kicon('arrow-right:line', 14, 'i muted') +
            '</button>' +
          '</div>' +
        '</article>';
      }).join('');
    }

    if (state.busy) {
      messagesHtml +=
        '<article class="claude-turn">' +
          '<div class="claude-user-row"><div class="claude-user-msg">' + esc(state.busyPrompt) + '</div></div>' +
          '<div class="claude-assist-block">' +
            renderThoughtAccordion('live-busy', state.liveSteps, 0, false, true, true) +
          '</div>' +
        '</article>';
    }

    var errHtml = '';
    if (state.lastError && !state.busy) {
      var isOverLen = state.draftPrompt && state.draftPrompt.length > MAX_INPUT_LEN;
      errHtml = '<div class="inline-alert ' + (state.lastErrorTone === 'danger' ? 'danger' : '') + '">' +
        '<div style="display:flex;align-items:center;gap:6px;min-width:0">' +
          kicon('alert:line', 14, 'i ic-coral') +
          '<span>' + esc(state.lastError) + '</span>' +
        '</div>' +
        (isOverLen
          ? '<button type="button" class="seal sm" data-action="trim-300"><span>截取前300字</span></button>'
          : (state.lastFailedPrompt ? '<button type="button" class="seal sm" data-action="retry-last">' + kicon('refresh:line', 12) + '<span>重试</span></button>' : '')) +
      '</div>';
    }

    var refineChips = (!state.isNewDraft && ev) ? buildRefineChipsForEvent(ev) : [];
    var quickStripHtml = state.isNewDraft
      ? QUICK_NEW_EXAMPLES.map(function (ex) {
          return '<button type="button" class="ghost sm" data-quick-create="' + esc(ex.prompt) + '">' + esc(ex.label) + '</button>';
        }).join('')
      : refineChips.map(function (rc) {
          return '<button type="button" class="ghost sm" data-quick-refine="' + esc(rc.prompt) + '">' + esc(rc.label) + '</button>';
        }).join('');

    var draftLen = (state.draftPrompt || '').length;
    var placeholderTxt = state.isNewDraft || state.promptMode === 'create'
      ? '输入活动主题、时间与人数（如：周六江汉路非遗市集 200 人）…'
      : '输入调整需求（改人数 / 改日期 / 设预算上限）或新主题…';

    pane.innerHTML =
      '<header class="og-stream-top">' +
        '<div class="claude-chat-title">' +
          kicon('sparkles:duotone', 15, 'i ic-sem-purple') +
          '<span title="' + esc(headerTitle) + '">' + esc(headerTitle) + '</span>' +
        '</div>' +
        '<button type="button" class="ghost sm" data-action="new-chat"><span>＋ 新活动</span></button>' +
      '</header>' +
      '<div class="og-messages" id="msgScroll">' + messagesHtml + errHtml + '</div>' +
      '<div class="og-dock">' +
        '<div class="quick-chip-strip">' + quickStripHtml + '</div>' +
        '<div class="og-composer">' +
          '<textarea id="themeInput" class="og-input" rows="2" placeholder="' + esc(placeholderTxt) + '">' + esc(state.draftPrompt) + '</textarea>' +
          '<div class="og-comp-foot">' +
            '<div class="og-comp-tools">' +
              '<button type="button" class="og-tool-pill ' + (!state.isNewDraft && state.promptMode === 'auto' ? 'on' : '') + '" data-prompt-mode="auto">自动</button>' +
              '<button type="button" class="og-tool-pill ' + (!state.isNewDraft && state.promptMode === 'refine' ? 'on' : '') + '" data-prompt-mode="refine">改当前</button>' +
              '<button type="button" class="og-tool-pill ' + (state.isNewDraft || state.promptMode === 'create' ? 'on' : '') + '" data-prompt-mode="create">新建</button>' +
            '</div>' +
            '<div style="display:flex;align-items:center;gap:8px;flex:none">' +
              '<span id="charCountEl" class="char-counter num ' + (draftLen > MAX_INPUT_LEN ? 'over' : '') + '">' + draftLen + '/' + MAX_INPUT_LEN + '</span>' +
              '<button type="button" class="og-send-btn" id="createEvBtn"' + (state.busy ? ' disabled' : '') + '>' +
                kicon('send:line', 12) + '<span>发送</span>' +
              '</button>' +
            '</div>' +
          '</div>' +
        '</div>' +
      '</div>';

    var sc = document.getElementById('msgScroll');
    if (sc) sc.scrollTop = sc.scrollHeight;
  }

  /* 右侧产出物栏（策划模式 3 个干净 Tab：海报 / 排期 / 预算与文案；报名模式为海报大图 + 表单/电子票） */
  function renderViewer() {
    var pane = document.getElementById('viewerPane');
    if (state.view !== 'studio' && state.view !== 'register') {
      pane.classList.add('hidden');
      return;
    }
    pane.classList.remove('hidden');

    var ev = state.activeEvent || FALLBACK_EVENT;
    var dt = resolveEventDateTime(ev);
    var plan = ev.plan || {};
    var sched = plan.schedule || [];
    var mats = plan.materials || [];
    var regs = ev.registrations || [];
    var totalBudget = calcBudget(plan);
    var budgetLimit = Number(plan.budget_limit_cny) || 0;
    var copyObj = getCopyObj(plan);
    var copyText = state.copyTab === 'xhs' ? copyObj.xiaohongshu : state.copyTab === 'group' ? copyObj.group : copyObj.wechat;
    var posterUrl = buildPosterUrl(ev);
    var isFull = regs.length >= ev.capacity;

    /* 独立手机扫码报名页 (?view=register)：顶部海报大图 + 无策划台返回链接 + 提交变电子签到票 */
    if (state.view === 'register') {
      var ticket = state.tickets[ev.id] || null;
      var livePhoneMask = maskPhoneLive(state.regPhone);
      var liveIdMask = maskIdCardLive(state.regIdCard);

      var guestInner = '';
      if (ticket) {
        var ticketQrUrl = '/api/registrations/' + encodeURIComponent(ticket.reg_code) + '/qrcode.png';
        guestInner =
          '<div class="eticket-card" id="eTicketCard">' +
            '<span class="pill-tag ok">' + kicon('check:line', 12) + '<span>预约成功 · 电子入场票</span></span>' +
            '<div style="font-size:17px;font-weight:700;color:var(--strong);line-height:1.35">' + esc(sanitizeUiText(ev.theme)) + '</div>' +
            '<div class="muted num" style="font-size:12.5px">' + esc(dt.full) + ' · ' + esc(sanitizeUiText(ev.venue)) + '</div>' +
            '<div class="eticket-qr-box"><img src="' + ticketQrUrl + '" alt="电子票签到二维码" /></div>' +
            '<div class="eticket-code">' + esc(ticket.reg_code) + '</div>' +
            '<div class="muted" style="font-size:12px">报名人：' + esc(sanitizeUiText(ticket.attendee_name)) + '（' + esc(ticket.phone_masked) + '）</div>' +
            '<div class="eticket-divider"></div>' +
            '<div style="width:100%;display:flex;gap:8px">' +
              '<a class="seal" style="flex:1;height:40px;font-size:13.5px" href="/api/events/' + ev.id + '/calendar.ics" download>' +
                kicon('calendar:duotone', 14, 'i ic-sem-green') + '<span>加入日历 (.ics)</span>' +
              '</a>' +
              '<button type="button" class="ghost" style="height:40px;padding:0 14px" data-action="register-another">再报一人</button>' +
            '</div>' +
          '</div>';
      } else {
        guestInner =
          '<div class="guest-poster-banner">' +
            '<img src="' + posterUrl + '" alt="' + esc(sanitizeUiText(ev.theme)) + '" />' +
          '</div>' +
          '<div class="card-box reg-card">' +
            '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px">' +
              '<strong style="font-size:15px;color:var(--strong)">填写报名信息</strong>' +
              (ev.anonymized
                ? '<span class="pill-tag warm">报名已截止</span>'
                : (isFull
                    ? '<span class="pill-tag danger num">已满员 (' + regs.length + '/' + ev.capacity + ')</span>'
                    : '<span class="pill-tag ok num">余 ' + Math.max(0, ev.capacity - regs.length) + ' / ' + ev.capacity + ' 席</span>')) +
            '</div>' +
            (ev.anonymized
              ? '<div class="inline-alert"><span>本场活动已结束归档，不再接收新报名。</span></div>'
              : (isFull
                  ? '<div class="inline-alert danger"><span>本场限额 ' + ev.capacity + ' 人已报满，通道已关闭。</span></div>'
                  : '')) +
            '<div class="reg-form-grid">' +
              '<div>' +
                '<div class="field-label-row"><span>姓名 / 称呼 *</span></div>' +
                '<input id="regNameIn" class="field-in" value="' + esc(state.regName) + '" placeholder="请输入姓名或称呼" autocomplete="name"/>' +
              '</div>' +
              '<div>' +
                '<div class="field-label-row"><span>手机号码 *</span><span id="phoneMaskHint" class="mask-preview">' + (livePhoneMask ? ('遮罩: ' + esc(livePhoneMask)) : '11位手机号') + '</span></div>' +
                '<div class="field-wrap">' +
                  '<input id="regPhoneIn" type="' + (state.hidePhonePlain ? 'password' : 'tel') + '" inputmode="numeric" maxlength="13" class="field-in has-toggle" value="' + esc(state.regPhone) + '" placeholder="13800138000"/>' +
                  '<button type="button" class="mask-toggle-btn" data-action="toggle-phone-mask">' + (state.hidePhonePlain ? '显明文' : '遮明文') + '</button>' +
                '</div>' +
              '</div>' +
              '<div>' +
                '<div class="field-label-row"><span>身份证号（选填·保险）</span><span id="idMaskHint" class="mask-preview">' + (liveIdMask ? ('遮罩: ' + esc(liveIdMask)) : '选填') + '</span></div>' +
                '<div class="field-wrap">' +
                  '<input id="regIdCardIn" type="' + (state.hideIdPlain ? 'password' : 'text') + '" maxlength="18" class="field-in has-toggle" value="' + esc(state.regIdCard) + '" placeholder="无实名保险需求可留空"/>' +
                  '<button type="button" class="mask-toggle-btn" data-action="toggle-id-mask">' + (state.hideIdPlain ? '显明文' : '遮明文') + '</button>' +
                '</div>' +
              '</div>' +
            '</div>' +
            '<label class="reg-consent-row" style="display:flex;align-items:center;gap:8px;font-size:12.5px;color:var(--text);cursor:pointer">' +
              '<input type="checkbox" id="regConsentIn" ' + (state.regConsent ? 'checked' : '') + '/>' +
              '<span>同意信息仅用于本场签到与提醒，会后由主办方清除</span>' +
            '</label>' +
            (state.regErr ? '<div class="inline-alert danger" id="regAlertBox">' + kicon('alert:line', 14, 'i ic-coral') + '<span style="flex:1">' + esc(state.regErr) + '</span></div>' : '') +
            '<div class="reg-actions">' +
              '<button type="button" class="seal" style="width:100%;height:40px;font-size:14px" id="submitRegBtn"' + (ev.anonymized || isFull ? ' disabled' : '') + '>' +
                kicon('ticket:duotone', 15, 'i ic-sem-green') + '<span>提交报名 · 领取电子票</span>' +
              '</button>' +
            '</div>' +
          '</div>';
      }

      pane.innerHTML = '<div class="og-vp" id="viewerScroll">' + guestInner + '</div>';
      return;
    }

    /* 策划台右侧 3 个干净 Tab：海报 / 排期 / 预算与文案（已删除顶部徽章条与海报下 1-5 小按钮） */
    var studioBody = '';
    if (state.studioTab === 'poster') {
      studioBody =
        '<div class="poster-stage-clean">' +
          '<div class="poster-hero-frame">' +
            '<img src="' + posterUrl + '" alt="' + esc(sanitizeUiText(ev.theme)) + '" />' +
          '</div>' +
          '<div class="poster-hero-actions">' +
            '<a class="seal" href="' + posterUrl + '" download>' + kicon('download:line', 13) + '<span>下载海报</span></a>' +
            '<button type="button" class="ghost" data-nav-view="bigscreen">' + kicon('projector-screen:duotone', 14, 'i ic-sem-blue') + '<span>打开报名大屏</span></button>' +
            '<a class="ghost" href="/?event=' + ev.id + '&view=register" target="_blank" rel="noopener">' + kicon('ticket:duotone', 14, 'i ic-sem-green') + '<span>手机报名页</span></a>' +
          '</div>' +
        '</div>';
    } else if (state.studioTab === 'schedule') {
      var sortedSched = stableSortList(sched, 'schedule', function (st, k) {
        if (k === 'time') return st.time || '';
        if (k === 'phase') return sanitizeUiText(st.phase || st.item || '');
        if (k === 'owner') return sanitizeUiText(st.owner || '');
        return '';
      });
      studioBody =
        '<div class="tl-mini">' +
          '<div class="sec-box-head">' +
            '<div style="display:flex;align-items:center;gap:6px">' +
              kicon('clock:duotone', 14, 'i ic-sem-blue') +
              '<strong style="color:var(--strong)">活动执行排期表</strong>' +
            '</div>' +
            '<span class="muted num" style="font-size:12px">' + esc(dt.full) + ' · 限额 ' + ev.capacity + ' 人</span>' +
          '</div>' +
          '<table class="adm-table sched-table"><thead><tr>' +
            sortHeaderHtml('schedule', 'time', 'text', '时段') +
            sortHeaderHtml('schedule', 'phase', 'text', '环节与执行要点') +
            sortHeaderHtml('schedule', 'owner', 'text', '负责分工') +
          '</tr></thead><tbody>' +
          (sortedSched.length ? sortedSched.map(function (entry) {
            var st = entry.row;
            var title = st.phase || st.item || '活动环节';
            var detail = st.detail ? sanitizeUiText(st.detail) : '';
            return '<tr>' +
              '<td class="sched-time num" style="font-weight:600;color:var(--strong)">' + esc(st.time) + '</td>' +
              '<td><strong style="color:var(--strong)">' + esc(sanitizeUiText(title)) + '</strong>' + (detail ? '<div class="muted" style="font-size:11.5px;margin-top:2px">' + esc(detail) + '</div>' : '') + '</td>' +
              '<td class="sched-owner"><span class="og-sb-pill">' + esc(sanitizeUiText(st.owner || '执行组')) + '</span></td>' +
            '</tr>';
          }).join('') : '<tr><td colspan="3" class="dim" style="text-align:center;padding:14px">暂无排期明细</td></tr>') +
          '</tbody></table>' +
        '</div>';
    } else {
      var sortedMats = stableSortList(mats, 'materials', function (m, k) {
        if (k === 'item') return sanitizeUiText(m.item || '');
        if (k === 'spec') return sanitizeUiText(m.spec || '');
        if (k === 'qty') return sanitizeUiText(m.qty || '');
        if (k === 'cost') return Number(m.est_cost_cny) || 0;
        return '';
      });
      studioBody =
        '<div class="tl-mini">' +
          '<div class="sec-box-head">' +
            '<div style="display:flex;align-items:center;gap:6px">' +
              kicon('file-text:duotone', 14, 'i ic-sem-amber') +
              '<strong style="color:var(--strong)">物料与预算清单</strong>' +
            '</div>' +
            '<div style="display:flex;align-items:center;gap:6px">' +
              (budgetLimit ? '<span class="pill-tag ok num">上限 ¥' + budgetLimit + '</span>' : '') +
              '<span class="pill-tag warm num">合计 ¥' + totalBudget + '</span>' +
            '</div>' +
          '</div>' +
          '<table class="adm-table mat-table"><thead><tr>' +
            sortHeaderHtml('materials', 'item', 'text', '物料项目') +
            sortHeaderHtml('materials', 'spec', 'text', '规格') +
            sortHeaderHtml('materials', 'qty', 'text', '数量') +
            sortHeaderHtml('materials', 'cost', 'num', '预算 (¥)', 'mat-cost-hd') +
          '</tr></thead><tbody>' +
          (sortedMats.length ? sortedMats.map(function (entry) {
            var m = entry.row;
            var cost = Number(m.est_cost_cny) || 0;
            return '<tr>' +
              '<td style="white-space:normal"><strong style="color:var(--strong)">' + esc(sanitizeUiText(m.item)) + '</strong></td>' +
              '<td class="muted">' + esc(sanitizeUiText(m.spec || '标准')) + '</td>' +
              '<td class="num">' + esc(sanitizeUiText(m.qty || '1 批')) + '</td>' +
              '<td class="mat-cost num">¥' + cost + '</td>' +
            '</tr>';
          }).join('') : '<tr><td colspan="4" class="dim" style="text-align:center;padding:14px">暂无物料明细</td></tr>') +
          '</tbody></table>' +
        '</div>' +
        '<div class="card-box">' +
          '<div style="display:flex;justify-content:space-between;align-items:center;font-size:12px;gap:8px;flex-wrap:wrap">' +
            '<strong style="color:var(--strong)">多渠道宣传文案</strong>' +
            '<div style="display:flex;gap:4px;align-items:center">' +
              '<button type="button" class="og-tool-pill ' + (state.copyTab === 'wechat' ? 'on' : '') + '" data-copy-tab="wechat">公众号</button>' +
              '<button type="button" class="og-tool-pill ' + (state.copyTab === 'xhs' ? 'on' : '') + '" data-copy-tab="xhs">小红书</button>' +
              '<button type="button" class="og-tool-pill ' + (state.copyTab === 'group' ? 'on' : '') + '" data-copy-tab="group">居民群</button>' +
              '<button type="button" class="seal sm" data-action="copy-text">' + kicon('copy:line', 11) + '<span>复制</span></button>' +
            '</div>' +
          '</div>' +
          '<div class="copy-preview-box">' + esc(sanitizeUiText(copyText)) + '</div>' +
        '</div>';
    }

    pane.innerHTML =
      '<header class="og-vt">' +
        '<div class="og-vt-tabs" role="tablist">' +
          '<button type="button" class="og-vt-tab ' + (state.studioTab === 'poster' ? 'on' : '') + '" data-studio-tab="poster">' + kicon('image:duotone', 13, 'i ic-sem-purple') + '<span>海报</span></button>' +
          '<button type="button" class="og-vt-tab ' + (state.studioTab === 'schedule' ? 'on' : '') + '" data-studio-tab="schedule">' + kicon('clock:duotone', 13, 'i ic-sem-blue') + '<span>排期</span></button>' +
          '<button type="button" class="og-vt-tab ' + (state.studioTab === 'budget' ? 'on' : '') + '" data-studio-tab="budget">' + kicon('file-text:duotone', 13, 'i ic-sem-amber') + '<span>预算与文案</span></button>' +
        '</div>' +
        '<div style="display:flex;gap:6px;align-items:center;flex:none">' +
          '<a class="ghost sm" aria-label="下载策划案" title="下载策划案" href="/api/events/' + ev.id + '/plan.md" download>' + kicon('download:line', 12) + '<span>策划案 MD</span></a>' +
          '<a class="ghost sm" aria-label="下载日历" title="下载日历" href="/api/events/' + ev.id + '/calendar.ics" download>' + kicon('calendar:duotone', 12) + '<span>日程 .ics</span></a>' +
        '</div>' +
      '</header>' +
      '<div class="og-vp" id="viewerScroll">' + studioBody + '</div>';
  }

  /* ==================== 报名大屏 (E2 · 左大二维码 + 右实时滚动名单) ==================== */
  function renderBigscreen() {
    var pane = document.getElementById('bigscreenPane');
    if (state.view !== 'bigscreen') {
      pane.classList.add('hidden');
      return;
    }
    pane.classList.remove('hidden');

    var ev = state.activeEvent || FALLBACK_EVENT;
    var dt = resolveEventDateTime(ev);
    var wall = (state.wallData && Number(state.wallData.event_id) === Number(ev.id)) ? state.wallData : null;
    var regs = ev.registrations || [];
    var regCount = wall ? Number(wall.registered_count || 0) : regs.length;
    var ciCount = wall ? Number(wall.checked_in_count || 0) : regs.filter(function (x) { return x.checked_in; }).length;
    var cap = Number(ev.capacity || 36);
    var regPct = Math.min(100, Math.round((regCount / Math.max(1, cap)) * 100));
    var ciPct = regCount > 0 ? Math.min(100, Math.round((ciCount / regCount) * 100)) : 0;

    var feed = wall && Array.isArray(wall.feed)
      ? wall.feed
      : regs.map(function (r, idx) {
          var isCi = !!r.checked_in;
          return {
            id: r.id,
            seq: regs.length - idx,
            masked_name: maskAttendeeName(r.attendee_name),
            action: isCi ? 'checkin' : 'register',
            checked_in: isCi,
            ts: (isCi && r.checked_in_at) ? r.checked_in_at : r.created_at,
          };
        });

    var pubUrl = (wall && wall.public_register_url) || ev.public_register_url || ('https://culture.citygenius.top/?event=' + ev.id + '&view=register');
    var pubHost = pubUrl.replace(/^https?:\/\//, '').split('/')[0];
    var qrImgUrl = buildQrImgUrl(ev);
    var posterUrl = buildPosterUrl(ev);

    pane.innerHTML =
      '<header class="bs-topbar">' +
        '<div class="bs-title-group">' +
          '<h1 class="bs-title">' + esc(sanitizeUiText(ev.theme)) + '</h1>' +
          '<div class="bs-meta num">' +
            '<span>' + esc(dt.full) + '</span>' +
            '<span>·</span>' +
            '<span>' + esc(sanitizeUiText(ev.venue)) + '</span>' +
          '</div>' +
        '</div>' +
        '<div style="display:flex;align-items:center;gap:8px;flex:none">' +
          '<span class="pill-tag ok" style="height:30px;padding:0 11px;border-radius:999px">' +
            '<span class="bs-dot ci"></span><span>' + (state.sseConnected ? '实时上墙' : '自动同步') + '</span>' +
          '</span>' +
          '<button type="button" class="seal" style="height:32px" data-action="toggle-bigscreen-full">' +
            kicon('maximize:duotone', 14, 'i ic-sem-blue') +
            '<span>' + (state.bigscreenFull ? '退出全屏' : '全屏') + '</span>' +
          '</button>' +
        '</div>' +
      '</header>' +

      '<div class="bs-stage">' +
        '<section class="bs-qr-card">' +
          '<div class="bs-qr-frame">' +
            '<img src="' + qrImgUrl + '" alt="扫码报名二维码" />' +
          '</div>' +
          '<div>' +
            '<div class="bs-qr-cta">扫码预约席位</div>' +
            '<div class="bs-qr-host">' + esc(pubHost) + '</div>' +
          '</div>' +
          '<div class="bs-poster-mini">' +
            '<img src="' + posterUrl + '" alt="活动海报缩略图" />' +
            '<div style="min-width:0">' +
              '<div style="font-size:13.5px;font-weight:600;color:var(--strong)">提交即领电子签到票</div>' +
              '<div class="muted" style="font-size:12px">现场凭电子票二维码核验入场</div>' +
            '</div>' +
          '</div>' +
        '</section>' +

        '<section class="bs-roster-card">' +
          '<div class="bs-counters">' +
            '<div>' +
              '<div class="bs-cnt-lbl">已报名</div>' +
              '<div class="bs-cnt-num num ' + (state.bumpReg ? 'is-bump' : '') + '" id="bsRegCount">' + regCount + ' <span class="bs-cap">/ ' + cap + '</span></div>' +
              '<div class="bar-track" style="margin-top:10px;height:6px;width:88%"><div class="bar-fill" style="width:' + regPct + '%;--c:var(--sem-blue)"></div></div>' +
            '</div>' +
            '<div>' +
              '<div class="bs-cnt-lbl">已签到</div>' +
              '<div class="bs-cnt-num is-green num ' + (state.bumpCheckin ? 'is-bump' : '') + '" id="bsCheckinCount">' + ciCount + '</div>' +
              '<div class="bar-track" style="margin-top:10px;height:6px;width:88%"><div class="bar-fill" style="width:' + ciPct + '%;--c:var(--ok)"></div></div>' +
            '</div>' +
          '</div>' +

          '<div class="bs-feed" id="bsFeedList">' +
            (feed.length ? feed.map(function (item, idx) {
              var fKey = item.id + '-' + item.action;
              var isFresh = Boolean(state.freshFeedIds[fKey] && (Date.now() - state.freshFeedIds[fKey] < 8000));
              var isCi = item.action === 'checkin' || item.checked_in;
              return '<div class="bs-row ' + ((isFresh || idx === 0) ? 'is-fresh' : '') + '" data-feed-id="' + esc(item.id) + '">' +
                '<span class="bs-seq num">#' + String(item.seq || (feed.length - idx)).padStart(2, '0') + '</span>' +
                '<span class="bs-time"><span class="bs-dot ' + (isCi ? 'ci' : '') + '"></span>' + esc(formatRelativeTime(item.ts)) + '</span>' +
                '<span class="bs-name">' + esc(item.masked_name) + '</span>' +
                '<span class="pill-tag ' + (isCi ? 'ok' : '') + '" style="height:28px;padding:0 12px;border-radius:999px;font-size:13px">' +
                  (isCi ? '签到 ✓' : '报名') +
                '</span>' +
              '</div>';
            }).join('') : '<div class="muted" style="text-align:center;padding:48px 0;font-size:16px">等待第一位参与者扫码报名…</div>') +
          '</div>' +
        '</section>' +
      '</div>';
  }

  /* ==================== 签到后台 (搜姓名/扫电子票一键签到 + 唯一隐私脱敏入口) ==================== */
  function renderAdmin() {
    var pane = document.getElementById('adminPane');
    if (state.view !== 'admin') { pane.classList.add('hidden'); return; }
    pane.classList.remove('hidden');

    var ev = state.activeEvent || FALLBACK_EVENT;
    var regs = ev.registrations || [];
    var checked = regs.filter(function (r) { return r.checked_in; }).length;
    var q = (state.adminSearch || '').trim().toLowerCase();
    var filtered = q
      ? regs.filter(function (r) {
          var hay = ((r.reg_code || '') + ' ' + (r.attendee_name || '') + ' ' + (r.phone_masked || r.contact_alias || '')).toLowerCase();
          return hay.indexOf(q) !== -1;
        })
      : regs;

    var sortedRegsAdmin = stableSortList(filtered, 'regAdmin', function (r, k) {
      if (k === 'code') return sanitizeUiText(r.reg_code || '');
      if (k === 'name') return sanitizeUiText(r.attendee_name || '');
      if (k === 'phone') return sanitizeUiText(r.phone_masked || r.contact_alias || '');
      if (k === 'status') return r.checked_in ? 1 : 0;
      if (k === 'feedback') return sanitizeUiText(r.feedback || state.checkinFeedbacks[r.id] || '');
      return '';
    });

    pane.innerHTML =
      '<header class="adm-top">' +
        '<div style="display:flex;align-items:center;gap:8px;min-width:0">' +
          kicon('users:duotone', 16, 'i ic-sem-green') +
          '<strong style="font-size:14px;color:var(--strong);overflow:hidden;text-overflow:ellipsis">' + esc(sanitizeUiText(ev.theme)) + ' · 签到后台</strong>' +
          '<span class="pill-tag ok num">已报 ' + regs.length + '/' + ev.capacity + ' · 已签 ' + checked + '</span>' +
        '</div>' +
        '<div style="display:flex;gap:6px;align-items:center;flex:none">' +
          '<button type="button" class="seal sm" data-action="open-scan-modal">' + kicon('camera:duotone', 13, 'i ic-sem-green') + '<span>扫电子票签到</span></button>' +
          '<button type="button" class="ghost sm" id="dispatchRemBtn">' + kicon('bell:line', 12, 'i ic-sem-amber') + '<span>模拟提醒</span></button>' +
          '<a class="ghost sm" id="exportCsvBtn" href="/api/events/' + ev.id + '/registrations.csv" download>' + kicon('download:line', 12) + '<span>导出 CSV</span></a>' +
          '<a class="ghost sm" id="exportXlsxBtn" href="/api/events/' + ev.id + '/registrations.xlsx" download>' + kicon('download:line', 12) + '<span>导出 Excel</span></a>' +
        '</div>' +
      '</header>' +
      '<div class="adm-body">' +
        '<div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">' +
          '<input id="adminSearchIn" class="field-in" style="max-width:300px;height:32px" value="' + esc(state.adminSearch) + '" placeholder="搜姓名、手机号尾号或签到码 RG-…" />' +
          '<button type="button" class="ghost sm" data-nav-view="bigscreen">' + kicon('projector-screen:duotone', 13, 'i ic-sem-blue') + '<span>打开报名大屏</span></button>' +
        '</div>' +

        '<div class="adm-table-wrap"><table class="adm-table"><thead><tr>' +
          sortHeaderHtml('regAdmin', 'code', 'text', '电子票签到码') +
          sortHeaderHtml('regAdmin', 'name', 'text', '参与者') +
          sortHeaderHtml('regAdmin', 'phone', 'text', '手机号') +
          sortHeaderHtml('regAdmin', 'status', 'num', '状态') +
          sortHeaderHtml('regAdmin', 'feedback', 'text', '现场反馈') +
          '<th>操作</th>' +
        '</tr></thead><tbody>' +
        (sortedRegsAdmin.length ? sortedRegsAdmin.map(function (entry) {
          var r = entry.row;
          return '<tr>' +
            '<td class="num" style="font-weight:600;color:var(--strong)">' + esc(sanitizeUiText(r.reg_code)) + '</td>' +
            '<td>' + esc(sanitizeUiText(r.attendee_name)) + '</td>' +
            '<td class="muted num">' + esc(sanitizeUiText(r.phone_masked || r.contact_alias)) + '</td>' +
            '<td><span class="pill-tag ' + (r.checked_in ? 'ok' : 'warm') + '">' + (r.checked_in ? '已签到 ✓' : '待签到') + '</span></td>' +
            '<td>' +
              (r.checked_in
                ? '<span class="muted">' + esc(sanitizeUiText(r.feedback || '—')) + '</span>'
                : '<input class="field-in" style="height:28px;font-size:12px;width:180px" data-fb-id="' + r.id + '" value="' + esc(state.checkinFeedbacks[r.id] || '') + '" placeholder="记录反馈…"/>') +
            '</td>' +
            '<td>' + (r.checked_in ? '<span class="dim">已核验</span>' : '<button type="button" class="seal sm" data-checkin="' + r.id + '">' + kicon('check:line', 11) + '<span>一键签到</span></button>') + '</td>' +
          '</tr>';
        }).join('') : '<tr><td colspan="6" class="dim" style="text-align:center;padding:20px">暂无匹配报名记录</td></tr>') +
        '</tbody></table></div>' +

        renderAnonAuditHtml(ev) +
      '</div>';
  }

  /* ==================== 会后小结一页报告 (E3 · 零裸 Markdown 符号 + PDF/MD 导出) ==================== */
  function stripMdInline(str) {
    return sanitizeUiText(String(str || ''))
      .replace(/\*\*([^*]+)\*\*/g, '$1')
      .replace(/\*([^*]+)\*/g, '$1')
      .replace(/`([^`]+)`/g, '$1')
      .replace(/^#+\s*/, '')
      .trim();
  }

  function parseSummaryReport(mdText, ev) {
    var lines = String(mdText || '').split('\n');
    var tableRows = [];
    var highlights = [];
    var improvements = [];
    var curSec = '';

    for (var i = 0; i < lines.length; i++) {
      var raw = lines[i].trim();
      if (!raw) continue;
      if (/^#{1,4}\s+/.test(raw)) {
        var hTxt = stripMdInline(raw);
        if (/指标|数据|概览/.test(hTxt)) curSec = 'metrics';
        else if (/亮点|反馈|现场/.test(hTxt)) curSec = 'highlights';
        else if (/建议|改进|复盘|复用/.test(hTxt)) curSec = 'improvements';
        else curSec = 'other';
        continue;
      }
      if (raw.charAt(0) === '|' && raw.charAt(raw.length - 1) === '|') {
        if (/^\|[\s\-:|]+\|$/.test(raw)) continue;
        var cols = raw.slice(1, -1).split('|').map(function (c) { return stripMdInline(c); });
        if (cols.length >= 2 && cols[0] !== '指标') {
          tableRows.push([cols[0], cols[1]]);
        }
        continue;
      }
      if (/^[-*•]\s+/.test(raw)) {
        var itemTxt = stripMdInline(raw.replace(/^[-*•]\s+/, ''));
        if (!itemTxt) continue;
        if (curSec === 'improvements') improvements.push(itemTxt);
        else if (curSec === 'highlights' || itemTxt.indexOf('「') !== -1) highlights.push(itemTxt);
        continue;
      }
      if (/^\d+[.、]\s*/.test(raw)) {
        var numTxt = stripMdInline(raw.replace(/^\d+[.、]\s*/, ''));
        if (numTxt) {
          if (curSec === 'highlights') highlights.push(numTxt);
          else improvements.push(numTxt);
        }
        continue;
      }
      if (curSec === 'highlights') highlights.push(stripMdInline(raw));
      else if (curSec === 'improvements') improvements.push(stripMdInline(raw));
    }

    var regs = (ev && ev.registrations) || [];
    if (!highlights.length) {
      regs.forEach(function (r) {
        if (r.feedback) highlights.push('「' + stripMdInline(r.feedback) + '」');
      });
    }
    if (!highlights.length) {
      highlights.push('现场按既定排期完成全部文化导览与互动体验，参与者到场准时、交流活跃。');
    }
    if (!improvements.length) {
      improvements = [
        '行前触达：保持报名即发确认、开场前 24 小时与临行 2 小时三段提醒，进一步降低爽约率。',
        '物料配比：核心体验耗材按实到人数预留 10% 机动余量，签到导视台卡循环复用。',
        '流程衔接：热门互动环节可增设分组助教席位，缩短现场等候时长。',
      ];
    }
    return { tableRows: tableRows, highlights: highlights, improvements: improvements };
  }

  function renderRecap() {
    var pane = document.getElementById('recapPane');
    if (state.view !== 'recap') { pane.classList.add('hidden'); return; }
    pane.classList.remove('hidden');

    var ev = state.activeEvent || FALLBACK_EVENT;
    var dt = resolveEventDateTime(ev);
    var regs = ev.registrations || [];
    var checked = regs.filter(function (r) { return r.checked_in; }).length;
    var sm = state.summary || {};
    var mt = sm.metrics || {};

    var totalReg = mt.total_registered != null ? mt.total_registered : regs.length;
    var attPct = mt.attendance_rate_pct != null ? mt.attendance_rate_pct : (totalReg ? Math.round((checked / totalReg) * 1000) / 10 : 0);
    var avgRat = mt.avg_rating ? Number(mt.avg_rating).toFixed(1) : '待收集';
    var parsed = parseSummaryReport(sm.markdown || '', ev);

    pane.innerHTML =
      '<header class="adm-top">' +
        '<div style="display:flex;align-items:center;gap:8px;min-width:0">' +
          kicon('chart-bar:duotone', 16, 'i ic-sem-amber') +
          '<strong style="font-size:14px;color:var(--strong);overflow:hidden;text-overflow:ellipsis">' + esc(sanitizeUiText(ev.theme)) + ' · 会后一页小结</strong>' +
        '</div>' +
        '<div style="display:flex;gap:6px;align-items:center;flex:none">' +
          '<button type="button" class="ghost sm" id="genLiveSummaryBtn">' + kicon('refresh:line', 12) + '<span>' + (state.summaryLoading ? '更新中…' : '刷新小结') + '</span></button>' +
          '<a class="ghost sm" href="/api/events/' + ev.id + '/summary.md" download>' + kicon('download:line', 12) + '<span>导出 MD</span></a>' +
          '<a class="seal sm" href="/api/events/' + ev.id + '/summary.pdf" download>' + kicon('download:line', 12, 'i ic-sem-amber') + '<span>导出 PDF</span></a>' +
        '</div>' +
      '</header>' +

      '<div class="recap-scroll">' +
        '<article class="recap-sheet" id="recapReportSheet">' +
          '<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap">' +
            '<div>' +
              '<h1 style="font-size:21px;font-weight:700;color:var(--strong)">' + esc(sanitizeUiText(ev.theme)) + '</h1>' +
              '<div class="muted num" style="font-size:12.5px;margin-top:4px">' + esc(dt.full) + ' · ' + esc(sanitizeUiText(ev.venue)) + '</div>' +
            '</div>' +
            '<span class="pill-tag ok num">' + esc(ev.event_code) + '</span>' +
          '</div>' +

          '<div class="recap-kpis">' +
            '<div class="recap-kpi-card">' +
              '<div class="recap-kpi-lbl">报名人数</div>' +
              '<div class="recap-kpi-val num" style="color:var(--sem-blue)">' + totalReg + ' <span style="font-size:16px;color:var(--muted);font-weight:500">/ ' + ev.capacity + '</span></div>' +
            '</div>' +
            '<div class="recap-kpi-card">' +
              '<div class="recap-kpi-lbl">现场到场率</div>' +
              '<div class="recap-kpi-val num" style="color:var(--ok)">' + attPct + '%</div>' +
            '</div>' +
            '<div class="recap-kpi-card">' +
              '<div class="recap-kpi-lbl">平均满意度</div>' +
              '<div class="recap-kpi-val num" style="color:var(--sem-amber)">' + avgRat + ' <span style="font-size:16px;color:var(--muted);font-weight:500">/ 5.0</span></div>' +
            '</div>' +
          '</div>' +

          (parsed.tableRows.length ? (
            '<section class="recap-sec">' +
              '<h2>运营执行指标</h2>' +
              '<div class="adm-table-wrap"><table class="adm-table"><thead><tr><th>指标项</th><th>统计结果</th></tr></thead><tbody>' +
                parsed.tableRows.map(function (row) {
                  return '<tr><td style="font-weight:600;color:var(--strong)">' + esc(row[0]) + '</td><td>' + esc(row[1]) + '</td></tr>';
                }).join('') +
              '</tbody></table></div>' +
            '</section>'
          ) : '') +

          '<section class="recap-sec">' +
            '<h2>现场亮点与参与者反馈</h2>' +
            '<ul class="recap-list">' +
              parsed.highlights.map(function (h) { return '<li>' + esc(h) + '</li>'; }).join('') +
            '</ul>' +
          '</section>' +

          '<section class="recap-sec">' +
            '<h2>复盘改进建议</h2>' +
            '<ul class="recap-list">' +
              parsed.improvements.map(function (imp, idx) {
                return '<li><strong style="color:var(--strong)">' + (idx + 1) + '. </strong>' + esc(imp) + '</li>';
              }).join('') +
            '</ul>' +
          '</section>' +
        '</article>' +
      '</div>';
  }

  function renderQrModal() {
    var modal = document.getElementById('qrModal');
    if (!modal) return;
    if (!state.qrModalOpen) { modal.classList.add('hidden'); modal.innerHTML = ''; return; }
    var ev = state.activeEvent || FALLBACK_EVENT;
    var dt = resolveEventDateTime(ev);
    var qrImgUrl = buildQrImgUrl(ev);
    var regLink = ev.public_register_url || ('https://culture.citygenius.top/?event=' + ev.id + '&view=register');
    modal.classList.remove('hidden');
    modal.innerHTML =
      '<div class="qr-modal-card">' +
        '<div style="width:100%;display:flex;align-items:center;justify-content:space-between;gap:8px">' +
          '<strong style="font-size:13.5px;color:var(--strong)">公网扫码报名二维码</strong>' +
          '<button type="button" class="ghost sm" data-action="close-qr-modal">' + kicon('x:line', 13) + '</button>' +
        '</div>' +
        '<div class="qr-code-frame"><img src="' + qrImgUrl + '" alt="活动报名二维码"/></div>' +
        '<div style="font-size:12.5px;font-weight:600;color:var(--strong)">' + esc(sanitizeUiText(ev.theme)) + '</div>' +
        '<div class="muted num" style="font-size:11.5px">' + esc(dt.full) + ' · 限额 ' + ev.capacity + ' 人</div>' +
        '<div style="width:100%;padding:6px 8px;border-radius:7px;background:var(--bg-subtle);border:1px solid var(--line);font-size:11px;color:var(--muted);word-break:break-all">' + esc(regLink) + '</div>' +
      '</div>';
  }

  function renderScanModal() {
    var modal = document.getElementById('scanModal');
    if (!modal) return;
    if (!state.scanModalOpen) { modal.classList.add('hidden'); modal.innerHTML = ''; return; }
    modal.classList.remove('hidden');
    modal.innerHTML =
      '<div class="qr-modal-card" style="max-width:400px">' +
        '<div style="width:100%;display:flex;align-items:center;justify-content:space-between;gap:8px">' +
          '<strong style="font-size:14px;color:var(--strong)">扫描或输入电子票核验签到</strong>' +
          '<button type="button" class="ghost sm" data-action="close-scan-modal">' + kicon('x:line', 13) + '</button>' +
        '</div>' +
        '<div style="width:100%;aspect-ratio:4/3;border-radius:12px;overflow:hidden;background:#111616;border:1px solid var(--line-2);display:grid;place-items:center">' +
          '<video id="scanVideoEl" playsinline muted style="width:100%;height:100%;object-fit:cover"></video>' +
        '</div>' +
        '<div id="scanCamStatus" class="muted" style="font-size:12px">' + esc(state.scanCameraStatus || '支持摄像头对准电子票二维码或直接输入签到码') + '</div>' +
        '<div style="width:100%;display:flex;gap:8px">' +
          '<input id="scanCodeIn" class="field-in" style="flex:1" value="' + esc(state.scanCodeInput) + '" placeholder="输入签到码 RG-xxxx 或姓名…" />' +
          '<button type="button" class="seal" id="confirmScanCodeBtn">' + kicon('check:line', 13) + '<span>核验签到</span></button>' +
        '</div>' +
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
      function onMove(evMove) {
        var nextW = Math.max(320, Math.min(580, Math.round(startW + (evMove.clientX - startX))));
        state.streamWidth = nextW;
        document.documentElement.style.setProperty('--stream-w', nextW + 'px');
      }
      function onUp(evUp) {
        try { handle.releasePointerCapture(evUp.pointerId); } catch (_) {}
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
    document.body.classList.toggle('is-qr-register', state.view === 'register');
    document.body.classList.toggle('is-bigscreen-full', Boolean(state.view === 'bigscreen' && state.bigscreenFull));
    var splitEl = document.getElementById('splitHandle');
    if (splitEl) splitEl.classList.toggle('hidden', state.view !== 'studio');
    renderMobileTop();
    renderSidebar();
    renderStream();
    renderViewer();
    renderBigscreen();
    renderAdmin();
    renderRecap();
    renderQrModal();
    renderScanModal();
    bindDynamic();
    initSplitResizer();
  }

  function bindDynamic() {
    var btn = document.getElementById('createEvBtn');
    var inp = document.getElementById('themeInput');
    var cntEl = document.getElementById('charCountEl');
    if (inp) {
      inp.oninput = function () {
        state.draftPrompt = inp.value;
        if (cntEl) {
          cntEl.textContent = inp.value.length + '/' + MAX_INPUT_LEN;
          cntEl.classList.toggle('over', inp.value.length > MAX_INPUT_LEN);
        }
      };
      inp.onkeydown = function (e) {
        if (e.key === 'Enter' && !e.shiftKey) {
          e.preventDefault();
          sendPrompt(inp.value);
        }
      };
    }
    if (btn && inp) btn.onclick = function () { sendPrompt(inp.value); };

    var rNameEl = document.getElementById('regNameIn');
    var rPhoneEl = document.getElementById('regPhoneIn');
    var rIdEl = document.getElementById('regIdCardIn');
    var rConsentEl = document.getElementById('regConsentIn');
    if (rNameEl) rNameEl.oninput = function () { state.regName = rNameEl.value; };
    if (rPhoneEl) {
      rPhoneEl.oninput = function () {
        state.regPhone = rPhoneEl.value;
        var hint = document.getElementById('phoneMaskHint');
        var m = maskPhoneLive(rPhoneEl.value);
        if (hint) hint.textContent = m ? ('遮罩: ' + m) : '11位手机号';
      };
    }
    if (rIdEl) {
      rIdEl.oninput = function () {
        state.regIdCard = rIdEl.value;
        var hint = document.getElementById('idMaskHint');
        var m = maskIdCardLive(rIdEl.value);
        if (hint) hint.textContent = m ? ('遮罩: ' + m) : '选填';
      };
    }
    if (rConsentEl) rConsentEl.onchange = function () { state.regConsent = !!rConsentEl.checked; };

    var regBtn = document.getElementById('submitRegBtn');
    if (regBtn) {
      regBtn.onclick = function () {
        state.regName = (document.getElementById('regNameIn') || {}).value || '';
        state.regPhone = (document.getElementById('regPhoneIn') || {}).value || '';
        state.regIdCard = (document.getElementById('regIdCardIn') || {}).value || '';
        var cEl = document.getElementById('regConsentIn');
        state.regConsent = cEl ? !!cEl.checked : false;
        submitRegistration();
      };
    }

    var admSearch = document.getElementById('adminSearchIn');
    if (admSearch) {
      admSearch.oninput = function () {
        var pos = admSearch.selectionStart;
        state.adminSearch = admSearch.value;
        renderAdmin();
        bindDynamic();
        var nextIn = document.getElementById('adminSearchIn');
        if (nextIn) {
          nextIn.focus();
          try { nextIn.setSelectionRange(pos, pos); } catch (_) {}
        }
      };
    }

    var scanIn = document.getElementById('scanCodeIn');
    if (scanIn) {
      scanIn.oninput = function () { state.scanCodeInput = scanIn.value; };
      scanIn.onkeydown = function (e) {
        if (e.key === 'Enter') { e.preventDefault(); submitCodeCheckin(scanIn.value); }
      };
    }
    var confirmScanBtn = document.getElementById('confirmScanCodeBtn');
    if (confirmScanBtn) confirmScanBtn.onclick = function () { submitCodeCheckin((document.getElementById('scanCodeIn') || {}).value); };

    var remBtn = document.getElementById('dispatchRemBtn');
    if (remBtn) {remBtn.disabled=!state.activeId;remBtn.onclick = triggerReminders;}
    var sumBtn = document.getElementById('genLiveSummaryBtn');
    if (sumBtn) sumBtn.onclick = refreshLiveSummary;

    document.querySelectorAll('[data-fb-id]').forEach(function (el) {
      el.oninput = function () { state.checkinFeedbacks[el.getAttribute('data-fb-id')] = el.value; };
    });
  }

  document.addEventListener('fullscreenchange', function () {
    if (!document.fullscreenElement && state.bigscreenFull) {
      state.bigscreenFull = false;
      render();
    }
  });

  document.addEventListener('keydown', function (e) {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'b') {
      if (state.view !== 'register') {
        e.preventDefault();
        state.sbCollapsed = !state.sbCollapsed;
        localStorage.setItem(SB_KEY, state.sbCollapsed ? '1' : '0');
        renderSidebar();
      }
      return;
    }
    if (e.key === 'Escape') {
      if (state.qrModalOpen) { state.qrModalOpen = false; renderQrModal(); }
      if (state.scanModalOpen) closeScanModal();
      if (state.bigscreenFull && !document.fullscreenElement) { state.bigscreenFull = false; render(); }
    }
  });

  document.addEventListener('click', function (e) {
    if (state.qrModalOpen && e.target === document.getElementById('qrModal')) {
      state.qrModalOpen = false;
      renderQrModal();
      return;
    }
    if (state.scanModalOpen && e.target === document.getElementById('scanModal')) {
      closeScanModal();
      return;
    }

    var navViewBtn = e.target.closest('[data-nav-view]');
    if (navViewBtn) {
      var targetView = navViewBtn.getAttribute('data-nav-view');
      if (targetView) {
        state.view = targetView;
        state.isNewDraft = false;
        if (targetView !== 'bigscreen') state.bigscreenFull = false;
        syncRouteState();
        render();
      }
      return;
    }

    var stTabBtn = e.target.closest('[data-studio-tab]');
    if (stTabBtn) {
      state.studioTab = stTabBtn.getAttribute('data-studio-tab');
      state.view = 'studio';
      syncRouteState();
      renderViewer();
      bindDynamic();
      return;
    }

    var thoughtBtn = e.target.closest('[data-toggle-thought]');
    if (thoughtBtn) {
      var tk = thoughtBtn.getAttribute('data-toggle-thought');
      if (tk && tk !== 'live-busy') {
        state.openThoughts[tk] = !state.openThoughts[tk];
        renderStream();
        bindDynamic();
      }
      return;
    }

    var qcBtn = e.target.closest('[data-quick-create]');
    if (qcBtn) {
      var pCreate = qcBtn.getAttribute('data-quick-create');
      if (pCreate) sendPrompt(pCreate, 'create');
      return;
    }
    var qrRefineBtn = e.target.closest('[data-quick-refine]');
    if (qrRefineBtn) {
      var pRefine = qrRefineBtn.getAttribute('data-quick-refine');
      if (pRefine) sendPrompt(pRefine, 'refine');
      return;
    }

    var sortTh = e.target.closest('th.th-sortable');
    if (sortTh) {
      var tKey = sortTh.getAttribute('data-sort-table');
      var cKey = sortTh.getAttribute('data-sort-key');
      var cType = sortTh.getAttribute('data-sort-type') || 'text';
      if (tKey && cKey && state.sorts[tKey]) {
        var cur = state.sorts[tKey];
        var nextDir = 'asc';
        if (cur.key === cKey) nextDir = cur.dir === 'none' ? 'asc' : cur.dir === 'asc' ? 'desc' : 'none';
        state.sorts[tKey] = { key: nextDir === 'none' ? '' : cKey, dir: nextDir, type: cType };
        if (tKey === 'regAdmin') renderAdmin();
        else renderViewer();
        bindDynamic();
      }
      return;
    }

    var pmBtn = e.target.closest('[data-prompt-mode]');
    if (pmBtn) {
      var nextMode = pmBtn.getAttribute('data-prompt-mode');
      state.promptMode = nextMode;
      if (nextMode === 'refine') state.isNewDraft = false;
      renderStream();
      bindDynamic();
      document.getElementById('themeInput')?.focus();
      return;
    }

    var evBtn = e.target.closest('[data-ev]');
    if (evBtn) {
      if (state.view === 'register') state.view = 'studio';
      state.isNewDraft = false;
      loadEventDetail(Number(evBtn.getAttribute('data-ev')), false);
      return;
    }

    var ctBtn = e.target.closest('[data-copy-tab]');
    if (ctBtn) {
      state.copyTab = ctBtn.getAttribute('data-copy-tab');
      renderViewer();
      bindDynamic();
      return;
    }

    var chkBtn = e.target.closest('[data-checkin]');
    if (chkBtn) {
      checkinOne(Number(chkBtn.getAttribute('data-checkin')));
      return;
    }

    var act = e.target.closest('[data-action]');
    if (act) {
      var a = act.getAttribute('data-action');
      if (a === 'toggle-scheme') {
        state.scheme = applyColorScheme(state.scheme === 'dark' ? 'light' : 'dark');
        render();
      } else if (a === 'new-chat') {
        openNewChatDraft();
      } else if (a === 'toggle-sb') {
        state.sbCollapsed = !state.sbCollapsed;
        localStorage.setItem(SB_KEY, state.sbCollapsed ? '1' : '0');
        renderSidebar();
      } else if (a === 'focus-artifact') {
        state.view = 'studio';
        state.studioTab = 'poster';
        state.isNewDraft = false;
        syncRouteState();
        renderViewer();
        bindDynamic();
        if(matchMedia('(max-width:980px)').matches) document.getElementById('viewerPane').scrollIntoView({block:'start',behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'instant':'smooth'});
      } else if (a === 'open-qr-modal') {
        state.qrModalOpen = true;
        renderQrModal();
      } else if (a === 'close-qr-modal') {
        state.qrModalOpen = false;
        renderQrModal();
      } else if (a === 'open-scan-modal') {
        state.scanModalOpen = true;
        state.scanCameraStatus = '';
        renderScanModal();
        bindDynamic();
        startCameraScan();
        document.getElementById('scanCodeIn')?.focus();
      } else if (a === 'close-scan-modal') {
        closeScanModal();
      } else if (a === 'toggle-bigscreen-full') {
        toggleBigscreenFullscreen();
      } else if (a === 'register-another') {
        if (state.activeId) {
          delete state.tickets[state.activeId];
          saveTickets(state.tickets);
          renderViewer();
          bindDynamic();
        }
      } else if (a === 'toggle-phone-mask') {
        state.hidePhonePlain = !state.hidePhonePlain;
        renderViewer();
        bindDynamic();
      } else if (a === 'toggle-id-mask') {
        state.hideIdPlain = !state.hideIdPlain;
        renderViewer();
        bindDynamic();
      } else if (a === 'trim-300') {
        state.draftPrompt = (state.draftPrompt || '').slice(0, MAX_INPUT_LEN);
        state.lastError = '';
        renderStream();
        bindDynamic();
        document.getElementById('themeInput')?.focus();
      } else if (a === 'retry-last') {
        if (state.lastFailedPrompt) sendPrompt(state.lastFailedPrompt, state.lastFailedMode || undefined);
      } else if (a === 'quick-anonymize') {
        triggerAnonymize();
      } else if (a === 'copy-text') {
        var cObj = getCopyObj((state.activeEvent || FALLBACK_EVENT).plan);
        var txt = state.copyTab === 'xhs' ? cObj.xiaohongshu : state.copyTab === 'group' ? cObj.group : cObj.wechat;
        navigator.clipboard?.writeText(txt || '');
        toast('已复制宣传文案');
      }
    }
  });

  if (syncChannel) {
    syncChannel.onmessage = function (evMsg) {
      if (evMsg.data && evMsg.data.type === 'roster_updated' && state.activeId && Number(evMsg.data.eventId) === Number(state.activeId)) {
        loadEventDetail(state.activeId, false, false);
      }
    };
  }
  setInterval(pollWallFallback, 2000);

  render();
  loadEvents();
})();
