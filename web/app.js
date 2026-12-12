/* ============================================================
   TriCore · AI 金融教練前端互動層（LAYER 01）
   - 內建與 tricore/engine.py、risk.py、loan.py、savings.py 對齊的 JS 規則引擎，
     因此本頁可直接部署到 GitHub Pages（純靜態、無後端）完整演示。
   - 若同源後端 API 可用（python -m tricore.server），則優先呼叫後端，
     並在右上角顯示「已連接後端 API」；否則自動使用內建引擎。
   ============================================================ */
'use strict';

/* ---------------- 工具 ---------------- */
const $ = (id) => document.getElementById(id);
const fmtMoney = (n) => Number(n || 0).toLocaleString('zh-TW', { maximumFractionDigits: 2 });
const fmtInt = (n) => Number(n || 0).toLocaleString('zh-TW');
const nowTime = () => new Date().toLocaleTimeString('zh-TW', { hour12: false });
function escapeHtml(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, (c) => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
  ));
}

/* ============================================================
   內建規則引擎（與 Python 後端逐條對齊，修改規則時兩邊同步）
   ============================================================ */
const TH = {
  LARGE_AMOUNT: 30000,
  EDITS: 3,
  SCAM_PROB: 0.75,
  LOAN_DWELL: 25,
  HELP_PROB: 0.70,
  LOCK_SENIOR: 5,
  LOCK_YOUTH: 3,
};

function normalizeSignal(input) {
  const d = input || {};
  const num = (v, def = 0) => {
    if (v === null || v === undefined || v === '') return def;
    const n = Number(v);
    return Number.isFinite(n) ? n : def;
  };
  const sig = {
    screen: String(d.screen || 'OTHER').toUpperCase(),
    user_segment: String(d.user_segment || 'YOUTH').toUpperCase(),
    is_new_payee: !!d.is_new_payee,
    transfer_amount: num(d.transfer_amount),
    amount_edits: Math.max(0, Math.trunc(num(d.amount_edits))),
    dwell_seconds: Math.max(0, num(d.dwell_seconds)),
    gru_scam_prob: Math.min(1, Math.max(0, num(d.gru_scam_prob))),
    gru_help_prob: Math.min(1, Math.max(0, num(d.gru_help_prob))),
    session_id: d.session_id || '',
  };
  if (sig.transfer_amount < 0) throw new Error('transfer_amount 不可為負數');
  return sig;
}

function lockSecondsFor(seg) {
  return seg === 'SENIOR' ? TH.LOCK_SENIOR : TH.LOCK_YOUTH;
}

function scamReason(sig, highRisk) {
  const parts = [];
  if (highRisk) {
    if (sig.transfer_amount >= TH.LARGE_AMOUNT)
      parts.push(`新收款人且金額 ${fmtInt(sig.transfer_amount)} 元達 ${fmtInt(TH.LARGE_AMOUNT)} 元門檻`);
    if (sig.amount_edits >= TH.EDITS)
      parts.push(`金額已修改 ${sig.amount_edits} 次（≥${TH.EDITS}）`);
  }
  if (sig.gru_scam_prob >= TH.SCAM_PROB)
    parts.push(`輕量 GRU 詐騙機率 ${sig.gru_scam_prob.toFixed(2)} ≥ ${TH.SCAM_PROB.toFixed(2)}`);
  return parts.join('；') || '命中高風險防詐規則';
}

function decide(sig) {
  const highRisk =
    sig.screen === 'TRANSFER' && sig.is_new_payee &&
    (sig.transfer_amount >= TH.LARGE_AMOUNT || sig.amount_edits >= TH.EDITS);

  const matched = [];
  if (sig.screen === 'TRANSFER' && sig.is_new_payee && sig.transfer_amount >= TH.LARGE_AMOUNT)
    matched.push('R1_NEW_PAYEE_LARGE_AMOUNT');
  if (sig.screen === 'TRANSFER' && sig.is_new_payee && sig.amount_edits >= TH.EDITS)
    matched.push('R2_NEW_PAYEE_REPEATED_EDITS');
  if (sig.gru_scam_prob >= TH.SCAM_PROB) matched.push('R3_GRU_SCAM_PROB_HIGH');

  if (highRisk || sig.gru_scam_prob >= TH.SCAM_PROB) {
    return {
      action: 'SCAM_GUARD_INTERVENE',
      lock_submit_seconds: lockSecondsFor(sig.user_segment),
      allow_llm_explanation: true,
      matched_rules: matched,
      reason: scamReason(sig, highRisk),
      user_segment: sig.user_segment,
    };
  }

  const loanHesitation =
    sig.screen === 'LOAN_CALC' &&
    (sig.dwell_seconds >= TH.LOAN_DWELL || sig.gru_help_prob >= TH.HELP_PROB);
  if (loanHesitation) {
    const rules = [];
    if (sig.dwell_seconds >= TH.LOAN_DWELL) rules.push('R4_LOAN_LONG_DWELL');
    if (sig.gru_help_prob >= TH.HELP_PROB) rules.push('R5_GRU_HELP_PROB_HIGH');
    return {
      action: 'LOAN_COACH',
      lock_submit_seconds: 0,
      allow_llm_explanation: true,
      matched_rules: rules,
      reason: '貸款試算頁偵測到長時間停留或高求助機率，主動提供白話教練引導',
      user_segment: sig.user_segment,
    };
  }

  return {
    action: 'NONE',
    lock_submit_seconds: 0,
    allow_llm_explanation: false,
    matched_rules: [],
    reason: '未命中任何介入規則，維持一般操作',
    user_segment: sig.user_segment,
  };
}

function scoreTransfer(sig) {
  const items = [];
  let score = 0;
  const add = (code, label, points, detail) => { items.push({ code, label, points, detail }); score += points; };

  if (sig.is_new_payee) add('S1_NEW_PAYEE', '新收款人', 30, '首次轉帳給此收款人');
  const amt = sig.transfer_amount;
  if (amt >= TH.LARGE_AMOUNT) add('S2_LARGE_AMOUNT', '大額轉帳', 30, `金額 ${fmtInt(amt)} 元 ≥ ${fmtInt(TH.LARGE_AMOUNT)} 元`);
  else if (amt >= 10000) add('S2_MID_AMOUNT', '中額轉帳', 15, `金額 ${fmtInt(amt)} 元介於 10,000–29,999 元`);
  else if (amt >= 5000) add('S2_SMALL_AMOUNT', '較大金額', 8, `金額 ${fmtInt(amt)} 元介於 5,000–9,999 元`);

  if (sig.amount_edits >= TH.EDITS) add('S3_REPEATED_EDITS', '金額反覆修改', 20, `已修改 ${sig.amount_edits} 次（≥${TH.EDITS}）`);
  else if (sig.amount_edits >= 1) add('S3_EDITS', '金額曾修改', 8, `已修改 ${sig.amount_edits} 次`);

  if (sig.dwell_seconds >= 25) add('S4_LONG_DWELL', '停留猶豫', 10, `轉帳頁停留 ${sig.dwell_seconds} 秒`);
  if (sig.gru_scam_prob >= TH.SCAM_PROB) add('S5_GRU_HIGH', '模型高風險', 25, `GRU 詐騙機率 ${sig.gru_scam_prob.toFixed(2)}`);
  else if (sig.gru_scam_prob >= 0.5) add('S5_GRU_MID', '模型中風險', 10, `GRU 詐騙機率 ${sig.gru_scam_prob.toFixed(2)}`);

  let level, levelLabel;
  if (score >= 70) { level = 'CRITICAL'; levelLabel = '極高風險'; }
  else if (score >= 50) { level = 'HIGH'; levelLabel = '高風險'; }
  else if (score >= 25) { level = 'MEDIUM'; levelLabel = '中風險'; }
  else { level = 'LOW'; levelLabel = '低風險'; }

  const decision = decide(sig);
  const blocked = decision.action === 'SCAM_GUARD_INTERVENE';
  const recommendation = blocked
    ? '觸發強制閘門：請完成冷卻等待、交易目的釐清與二次確認後再送出。'
    : level === 'LOW'
      ? '風險較低，仍建議核對收款人姓名、帳號與金額後再確認。'
      : '建議暫停轉帳，先以官方管道核實交易目的與收款人身份。';

  return { score, level, level_label: levelLabel, items, blocked_by_hard_rule: blocked, decision, recommendation };
}

/* ---------- 貸款試算（鏡像 loan.py） ---------- */
function validateLoan(principal, rate, months) {
  const p = Number(principal);
  const r = Number(rate);
  const n = Number(months);
  if (!(p > 0)) throw new Error('貸款本金必須大於 0');
  if (!(r >= 0)) throw new Error('年利率不可為負數');
  if (!Number.isInteger(n) || n <= 0) throw new Error('期數必須為正整數');
  return [p, r, n];
}
function equalInstallment(principal, rate, months) {
  const [p, rateYear, n] = validateLoan(principal, rate, months);
  const r = rateYear / 100 / 12;
  let payment, totalInterest;
  if (r === 0) { payment = p / n; totalInterest = 0; }
  else {
    const f = Math.pow(1 + r, n);
    payment = p * r * f / (f - 1);
    totalInterest = payment * n - p;
  }
  const schedule = [];
  let remaining = p;
  for (let k = 1; k <= n; k++) {
    const interest = remaining * r;
    const principalPart = payment - interest;
    remaining = Math.max(0, remaining - principalPart);
    schedule.push({ month: k, principal: round2(principalPart), interest: round2(interest), payment: round2(payment), remaining: round2(remaining) });
  }
  return {
    method: 'EQUAL_INSTALLMENT', method_label: '等額本息',
    principal: round2(p), annual_rate: rateYear, months: n,
    monthly_payment: round2(payment), total_payment: round2(payment * n),
    total_interest: round2(totalInterest), schedule_preview: schedule.slice(0, 3),
    last_payment: schedule[schedule.length - 1].payment,
    note: '每月還款金額固定，前期利息占比高；實際利率與費用以銀行核定為準。',
  };
}
function equalPrincipal(principal, rate, months) {
  const [p, rateYear, n] = validateLoan(principal, rate, months);
  const r = rateYear / 100 / 12;
  const monthlyPrincipal = p / n;
  const schedule = [];
  let remaining = p;
  let totalInterest = 0;
  for (let k = 1; k <= n; k++) {
    const interest = remaining * r;
    const payment = monthlyPrincipal + interest;
    totalInterest += interest;
    remaining = Math.max(0, remaining - monthlyPrincipal);
    schedule.push({ month: k, principal: round2(monthlyPrincipal), interest: round2(interest), payment: round2(payment), remaining: round2(remaining) });
  }
  return {
    method: 'EQUAL_PRINCIPAL', method_label: '等額本金',
    principal: round2(p), annual_rate: rateYear, months: n,
    monthly_principal: round2(monthlyPrincipal),
    first_month_payment: schedule[0].payment,
    last_month_payment: schedule[schedule.length - 1].payment,
    total_payment: round2(p + totalInterest), total_interest: round2(totalInterest),
    schedule_preview: schedule.slice(0, 3),
    note: '每月本金固定、利息遞減，首月還款最高、之後逐月降低，總利息通常較少。',
  };
}
function calcLoan(principal, rate, months, method) {
  return method === 'EQUAL_PRINCIPAL'
    ? equalPrincipal(principal, rate, months)
    : equalInstallment(principal, rate, months);
}
function round2(x) { return Math.round((x + Number.EPSILON) * 100) / 100; }
function templateExplain(calc) {
  if (calc.method === 'EQUAL_INSTALLMENT') {
    return `以本金 ${fmtMoney(calc.principal)} 元、年利率 ${calc.annual_rate.toFixed(2)}%、${calc.months} 期試算，等額本息每月固定還 ${fmtMoney(calc.monthly_payment)} 元，總利息 ${fmtMoney(calc.total_interest)} 元、總還款 ${fmtMoney(calc.total_payment)} 元。實際利率與費用以銀行核定為準。`;
  }
  return `以本金 ${fmtMoney(calc.principal)} 元、年利率 ${calc.annual_rate.toFixed(2)}%、${calc.months} 期試算，等額本金每月固定償還本金 ${fmtMoney(calc.monthly_principal)} 元，首月還 ${fmtMoney(calc.first_month_payment)} 元、之後逐月遞減，總利息 ${fmtMoney(calc.total_interest)} 元、總還款 ${fmtMoney(calc.total_payment)} 元。實際利率與費用以銀行核定為準。`;
}

/* ---------- 防代辦話術（鏡像 loan.py；pattern 可為字串或正則） ---------- */
const AGENCY_RULES = [
  ['代辦', 'substr', '代辦', '合法貸款須由本人透過銀行官方管道申請，代辦可能涉及偽造文件或詐騙。', 'MEDIUM'],
  ['包過', 'substr', '包過', '「保證通過」「包過」是典型詐騙話術，任何銀行都不能保證核貸。', 'HIGH'],
  ['包下款', 'substr', '包下款', '「保證放款」常伴隨預繳手續費詐騙，請勿付款。', 'HIGH'],
  ['內部渠道', 'substr', '內部渠道', '所謂「內部渠道」「內部管道」多為詐騙，請透過官方客服查證。', 'HIGH'],
  ['代接電話', 'substr', '代接電話', '貸款審核電話應由本人親自接聽，代接可能涉及個資與詐騙風險。', 'HIGH'],
  ['代接驗證碼', 'substr', '代接驗證碼', '簡訊驗證碼等同身分憑證，絕不可交給他人或代接。', 'HIGH'],
  [/先繳.{0,8}?手續費/, 'regex', '先繳手續費', '放款前要求先繳手續費、保證金，是常見貸款詐騙特徵。', 'HIGH'],
  ['刷信用', 'substr', '刷信用', '「付費刷信用」「洗白徵信」為違法或詐騙行為，信用紀錄只能靠良好還款累積。', 'HIGH'],
  ['洗白', 'substr', '洗白', '「洗白信用」「洗白徵信」為違法或詐騙行為。', 'HIGH'],
  ['驗證碼', 'substr', '驗證碼', '請勿向任何人透露簡訊驗證碼或網銀密碼。', 'MEDIUM'],
];
function detectAgency(text) {
  const t = text || '';
  const hits = [];
  let isHigh = false;
  for (const [pattern, kind, label, advice, level] of AGENCY_RULES) {
    const matched = kind === 'regex' ? pattern.test(t) : t.includes(pattern);
    if (matched) {
      hits.push({ keyword: label, advice, level });
      if (level === 'HIGH') isHigh = true;
    }
  }
  if (!hits.length) return { is_suspicious: false, level: 'LOW', level_label: '未發現明顯風險話術', hits: [], correct_action: '仍請勿向他人透露驗證碼、帳密或簽署空白文件。' };
  return {
    is_suspicious: true, level: isHigh ? 'HIGH' : 'MEDIUM',
    level_label: isHigh ? '高風險代辦/詐騙話術' : '可疑代辦話術', hits,
    correct_action: '貸款應由本人透過銀行官方管道申請；若對方要求代辦、代接審核電話、提供簡訊驗證碼或預繳手續費，請立即停止操作，並撥打 165 反詐騙專線或聯繫銀行官方客服查證。',
  };
}

/* ---------- 資格盤點（鏡像 loan.py） ---------- */
function assessEligibility(input) {
  const income = input.income_monthly === '' || input.income_monthly == null ? null : Number(input.income_monthly);
  const score = input.credit_score === '' || input.credit_score == null ? null : Number(input.credit_score);
  const ratio = input.debt_ratio === '' || input.debt_ratio == null ? null : Number(input.debt_ratio);
  const overdue = parseInt(input.overdue_months || 0, 10) || 0;
  const reasons = [];
  if (!(income > 0)) reasons.push('未提供穩定月收入（模擬初審需有還款來源）');
  if (score == null || score < 700) reasons.push('信用分數未達 700（模擬門檻），建議先養成信用紀錄');
  if (ratio == null || ratio > 0.4) reasons.push('月負債比超過 40%，建議先降低負債');
  if (overdue > 0) reasons.push(`近 ${overdue} 個月有逾期紀錄，需先恢復正常還款`);
  if (!reasons.length) return { eligible: true, level: 'READY', level_label: '符合模擬初審條件', reasons: ['符合模擬初審條件，可進一步試算並透過官方管道申請'], coaching: [] };
  return {
    eligible: false, level: 'BUILD_CREDIT', level_label: '建議先進行信用養成', reasons,
    coaching: [
      { step: 1, title: '按時還款', detail: '設定自動扣款或繳款提醒，維持零逾期紀錄。' },
      { step: 2, title: '降低負債比', detail: '優先償還循環信用與高利率卡債，把月負債比壓到 40% 以下。' },
      { step: 3, title: '建立信用紀錄', detail: '若信用空白，可從一張信用卡或小額貸款開始，按時還款累積紀錄。' },
      { step: 4, title: '定期檢視信用報告', detail: '每年可免費查閱信用報告，確認資料正確、無異常帳戶。' },
    ],
  };
}

/* ---------- 儲蓄狀態機（鏡像 savings.py） ---------- */
const SAV = {
  profiles: {
    YOUTH: { label: '青年模式', font_scale: 1.0, cooldown_seconds: 3, feedback_style: 'badge', greeting: '挑戰任務已解鎖，存下第一筆就有徽章！' },
    SENIOR: { label: '熟齡模式', font_scale: 1.35, cooldown_seconds: 5, feedback_style: 'big_text_reminder', greeting: '字體已放大，扣款前會再提醒您一次，請安心操作。' },
  },
  badges: { FIRST_DEPOSIT: '首次儲蓄徽章', HALF_GOAL: '達成一半徽章', GOAL_REACHED: '目標達成徽章', STREAK_7: '連續 7 天徽章' },
  create(id, title, goal) {
    if (!(Number(goal) > 0)) throw new Error('目標金額必須大於 0');
    return { task_id: id, title, goal_amount: Number(goal), saved_amount: 0, state: 'LOCKED', deposits: [], badges: [], streak_days: 0 };
  },
  start(t) { if (t.state === 'LOCKED') t.state = 'ACTIVE'; return t; },
  feedback(t, segment) {
    const pct = Math.round(Math.min(1, t.saved_amount / t.goal_amount) * 100);
    if (t.state === 'COMPLETED' || t.state === 'BADGE_UNLOCKED' || t.saved_amount >= t.goal_amount) {
      if (segment === 'SENIOR') return { tone: 'big_text', title: '恭喜您，已達成儲蓄目標！', message: `您已累積 ${fmtMoney(t.saved_amount)} 元，目標 ${fmtMoney(t.goal_amount)} 元，做得很好。`, badge: null };
      return { tone: 'badge', title: '任務完成！', message: `進度 100%，解鎖「${this.badges.GOAL_REACHED}」`, badge: 'GOAL_REACHED' };
    }
    if (segment === 'SENIOR') return { tone: 'big_text', title: `目前進度 ${pct}%`, message: `已存 ${fmtMoney(t.saved_amount)} 元，距離目標還差 ${fmtMoney(Math.max(0, t.goal_amount - t.saved_amount))} 元。`, badge: null };
    return { tone: 'progress', title: `進度 ${pct}%`, message: `再存 ${fmtMoney(Math.max(0, t.goal_amount - t.saved_amount))} 元就達標，繼續加油！`, badge: t.badges[t.badges.length - 1] || null };
  },
  deposit(t, amount, segment) {
    if (!(Number(amount) > 0)) throw new Error('存入金額必須大於 0');
    if (t.state === 'LOCKED') t.state = 'ACTIVE';
    if (t.state === 'ACTIVE') t.state = 'IN_PROGRESS';
    if (t.state !== 'IN_PROGRESS') throw new Error(`任務目前為 ${t.state}，無法再存入款項`);
    t.saved_amount += Number(amount);
    t.deposits.push({ amount: Number(amount) });
    if (t.deposits.length === 1 && !t.badges.includes('FIRST_DEPOSIT')) t.badges.push('FIRST_DEPOSIT');
    if (t.saved_amount / t.goal_amount >= 0.5 && !t.badges.includes('HALF_GOAL')) t.badges.push('HALF_GOAL');
    if (t.saved_amount >= t.goal_amount) {
      t.state = 'COMPLETED';
      if (!t.badges.includes('GOAL_REACHED')) t.badges.push('GOAL_REACHED');
      if (segment === 'YOUTH') t.state = 'BADGE_UNLOCKED';
    }
    return { task: t, feedback: this.feedback(t, segment) };
  },
};

/* ============================================================
   API 層：後端優先，失敗回退內建引擎
   ============================================================ */
const API = {
  online: false,
  async health() {
    try {
      const r = await fetch('api/health', { cache: 'no-store' });
      this.online = r.ok;
    } catch (e) { this.online = false; }
    return this.online;
  },
  async post(path, body, localFn) {
    if (this.online) {
      try {
        const r = await fetch(path, {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
        });
        const data = await r.json().catch(() => ({}));
        return { status: r.status, data, online: true };
      } catch (e) { /* 網路層失敗 → 回退 */ }
    }
    return { status: 200, data: localFn(), online: false };
  },
  async get(path) {
    if (!this.online) return null;
    try {
      const r = await fetch(path, { cache: 'no-store' });
      if (!r.ok) return null;
      return await r.json();
    } catch (e) { return null; }
  },
};

/* ============================================================
   全域狀態
   ============================================================ */
const state = {
  segment: 'YOUTH',
  sessionId: 'sess-' + Math.random().toString(36).slice(2, 10),
  task: null,
  events: [],
  transferEnterAt: Date.now(),
  amountEdits: 0,
  lastAmount: '',
  pendingSignal: null,
  cooldownTimer: null,
};

function addEvent(event, action, rules, detail) {
  const entry = { seq: state.events.length + 1, ts: nowTime(), event, action: action || '', rules: rules || [], detail: detail || '' };
  state.events.push(entry);
  renderEventStream();
  return entry;
}

/* ============================================================
   分眾切換 / 分頁
   ============================================================ */
function initSegment() {
  document.querySelectorAll('.seg-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.segment = btn.dataset.seg;
      document.body.dataset.segment = state.segment;
      document.querySelectorAll('.seg-btn').forEach((b) => b.classList.toggle('active', b === btn));
      const banner = $('segmentBanner');
      if (state.segment === 'SENIOR') {
        banner.textContent = '熟齡模式：字級已放大、按鈕加大、扣款前提醒，高風險轉帳冷卻緩衝延長為 5 秒。';
      } else {
        banner.textContent = '青年模式：任務解鎖、徽章與進度即時回饋，高風險轉帳冷卻緩衝為 3 秒。';
      }
      if (state.task) renderSavings();
    });
  });
  $('segmentBanner').textContent = SAV.profiles.YOUTH.greeting;
}

function initTabs() {
  document.querySelectorAll('.tab').forEach((tab) => {
    tab.addEventListener('click', () => {
      document.querySelectorAll('.tab').forEach((t) => t.classList.toggle('active', t === tab));
      document.querySelectorAll('.tab-panel').forEach((p) => p.classList.toggle('active', p.id === 'tab-' + tab.dataset.tab));
      if (tab.dataset.tab === 'transfer') state.transferEnterAt = Date.now();
      if (tab.dataset.tab === 'audit') refreshAudit();
    });
  });
}

function renderBackendStatus() {
  const pill = $('backendStatus');
  const text = $('backendStatusText');
  pill.classList.remove('online', 'offline');
  if (API.online) { pill.classList.add('online'); text.textContent = '已連接後端 API'; }
  else { pill.classList.add('offline'); text.textContent = '純前端模式（內建規則引擎）'; }
}

/* ============================================================
   模組 1：儲蓄任務鏈
   ============================================================ */
function taskToView(t) {
  const progress = Math.min(1, t.saved_amount / t.goal_amount);
  return {
    ...t,
    progress,
    progress_percent: Math.round(progress * 100),
    remaining: Math.max(0, t.goal_amount - t.saved_amount),
    badge_names: t.badges.map((b) => SAV.badges[b] || b),
  };
}

function renderSavings(feedback) {
  const t = state.task;
  const stepperStates = ['LOCKED', 'ACTIVE', 'IN_PROGRESS', 'COMPLETED', 'BADGE_UNLOCKED'];
  const idx = t ? stepperStates.indexOf(t.state) : -1;
  document.querySelectorAll('#svStepper li').forEach((li, i) => {
    li.classList.toggle('done', t && i < idx);
    li.classList.toggle('current', t && i === idx);
  });
  if (!t) {
    $('svBar').style.width = '0%';
    $('svProgressText').textContent = '尚未建立任務，請先「建立任務」。';
    $('svBadges').innerHTML = '<span class="badge-empty">徽章牆：完成任務後解鎖</span>';
    return;
  }
  const v = taskToView(t);
  $('svBar').style.width = v.progress_percent + '%';
  $('svProgressText').innerHTML =
    `任務「${escapeHtml(v.title)}」｜已存 <b>${fmtMoney(v.saved_amount)}</b> / ${fmtMoney(v.goal_amount)} 元` +
    `（${v.progress_percent}%）｜尚差 ${fmtMoney(v.remaining)} 元｜狀態 <b>${v.state}</b>`;
  $('svBadges').innerHTML = v.badge_names.length
    ? v.badge_names.map((n) => `<span class="badge">🏅 ${escapeHtml(n)}</span>`).join('')
    : '<span class="badge-empty">徽章牆：存入第一筆後解鎖「首次儲蓄徽章」</span>';

  const fb = feedback || (t ? SAV.feedback(t, state.segment) : null);
  const box = $('svFeedback');
  if (fb) {
    box.classList.remove('hidden', 'badge', 'big_text', 'progress');
    box.classList.add(fb.tone);
    box.innerHTML = `<h3>${escapeHtml(fb.title)}</h3><div>${escapeHtml(fb.message)}</div>` +
      (fb.badge ? `<span class="fb-badge">🏅 ${escapeHtml(SAV.badges[fb.badge] || fb.badge)}</span>` : '');
  }
}

async function createSavings(silent) {
  const title = $('svTitle').value.trim() || '我的儲蓄任務';
  const goal = Number($('svGoal').value);
  if (!(goal > 0)) { if (!silent) alert('目標金額必須大於 0'); return; }
  const body = { task_id: 'T' + Date.now(), title, goal_amount: goal, segment: state.segment };
  const res = await API.post('api/savings/create', body, () => ({ task: SAV.create(body.task_id, title, goal), profile: SAV.profiles[state.segment] }));
  state.task = res.data.task;
  renderSavings();
  addEvent('SAVINGS_CREATE', '', [], `建立任務「${title}」目標 ${fmtMoney(goal)} 元（${res.online ? '後端' : '本地'}）`);
}

async function startSavings() {
  if (!state.task) { await createSavings(); }
  if (!state.task) return;
  const res = await API.post('api/savings/start', { task: state.task }, () => ({ task: SAV.start(state.task) }));
  state.task = res.data.task;
  renderSavings();
  addEvent('SAVINGS_START', '', [], `任務啟用，狀態 ${state.task.state}`);
}

async function depositSavings() {
  if (!state.task) { await createSavings(); }
  if (!state.task) return;
  const amount = Number($('svAmount').value);
  if (!(amount > 0)) { alert('存入金額必須大於 0（請勿輸入 0 或負數）'); return; }
  const body = { task: state.task, amount, segment: state.segment };
  const res = await API.post('api/savings/deposit', body, () => {
    const r = SAV.deposit(state.task, amount, state.segment);
    return { task: r.task, feedback: r.feedback, profile: SAV.profiles[state.segment] };
  });
  state.task = res.data.task;
  renderSavings(res.data.feedback);
  $('svAmount').value = '';
  addEvent('SAVINGS_DEPOSIT', '', [], `存入 ${fmtMoney(amount)} 元 → ${state.task.state}（${res.online ? '後端' : '本地'}）`);
}

function initSavings() {
  $('svCreateBtn').addEventListener('click', () => createSavings(false));
  $('svStartBtn').addEventListener('click', startSavings);
  $('svDepositBtn').addEventListener('click', depositSavings);
  document.querySelectorAll('.preset-row .chip[data-goal]').forEach((chip) => {
    chip.addEventListener('click', () => {
      $('svTitle').value = chip.dataset.title;
      $('svGoal').value = chip.dataset.goal;
      createSavings(false);
    });
  });
}

/* ============================================================
   模組 2：支付防詐
   ============================================================ */
function collectSignal() {
  return normalizeSignal({
    screen: 'TRANSFER',
    user_segment: state.segment,
    is_new_payee: $('tfNewPayee').checked,
    transfer_amount: $('tfAmount').value,
    amount_edits: $('tfEdits').value,
    dwell_seconds: Math.round((Date.now() - state.transferEnterAt) / 1000),
    gru_scam_prob: $('tfScamProb').value,
    gru_help_prob: $('tfHelpProb').value,
    session_id: state.sessionId,
  });
}

function renderRisk(data) {
  const d = data.decision;
  const levelClass = data.level;
  const rulesHtml = data.items.length
    ? `<ul class="rule-list">${data.items.map((i) =>
        `<li><span>${escapeHtml(i.label)}<br><small class="muted">${escapeHtml(i.detail)}</small></span><span class="pts">+${i.points}</span></li>`).join('')}</ul>`
    : '<p class="muted">未命中任何加權項目。</p>';
  const actionClass = d.action === 'SCAM_GUARD_INTERVENE' ? 'guard' : d.action === 'LOAN_COACH' ? 'coach' : 'none';
  const actionText = {
    SCAM_GUARD_INTERVENE: 'SCAM_GUARD_INTERVENE（防詐介入・強制冷卻）',
    LOAN_COACH: 'LOAN_COACH（貸款教練）',
    NONE: 'NONE（不介入）',
  }[d.action] || d.action;

  $('tfRisk').innerHTML = `
    <div class="risk-head">
      <div class="risk-score ${levelClass}">${data.score}</div>
      <div class="risk-meta">
        <h3>${escapeHtml(data.level_label)} <span class="level-tag ${levelClass}">${data.level}</span></h3>
        <div class="muted">硬規則閘門阻斷：<b>${data.blocked_by_hard_rule ? '是' : '否'}</b>｜分眾冷卻：<b>${d.lock_submit_seconds} 秒</b></div>
      </div>
    </div>
    ${rulesHtml}
    <div class="decision-box ${actionClass}">
      <div>觸發動作：<code>${escapeHtml(actionText)}</code></div>
      <div style="margin-top:4px">${escapeHtml(d.reason)}</div>
      <div style="margin-top:4px" class="muted">命中規則：${d.matched_rules.length ? d.matched_rules.map((r) => `<code>${r}</code>`).join(' ') : '（無）'}</div>
      <div style="margin-top:6px">建議：${escapeHtml(data.recommendation)}</div>
    </div>`;
}

async function detectTransfer() {
  const sig = collectSignal();
  const res = await API.post('api/transfer/score', sig, () => scoreTransfer(sig));
  renderRisk(res.data);
  const d = res.data.decision;
  addEvent('TRANSFER_DETECT', d.action, d.matched_rules,
    `金額 ${fmtMoney(sig.transfer_amount)}｜新收款人 ${sig.is_new_payee}｜修改 ${sig.amount_edits} 次｜停留 ${sig.dwell_seconds}s｜詐騙機率 ${sig.gru_scam_prob.toFixed(2)}｜評分 ${res.data.score}`);
  return res;
}

function renderEventStream() {
  const ul = $('eventStream');
  if (!state.events.length) {
    ul.innerHTML = '<li class="event-empty">尚未有事件，操作上方表單後將在此顯示。</li>';
    return;
  }
  ul.innerHTML = state.events.slice(-30).reverse().map((e) => {
    const cls = e.action === 'SCAM_GUARD_INTERVENE' ? 'evt-guard' : e.action === 'LOAN_COACH' ? 'evt-coach' : '';
    return `<li class="${cls}">
      <span class="evt-time">${e.ts}</span><span class="evt-action">${escapeHtml(e.event)}</span>
      ${e.action ? `→ <b>${escapeHtml(e.action)}</b>` : ''}
      ${e.rules && e.rules.length ? `<div class="muted">規則：${e.rules.map(escapeHtml).join(', ')}</div>` : ''}
      ${e.detail ? `<div class="muted">${escapeHtml(e.detail)}</div>` : ''}
    </li>`;
  }).join('');
}

/* ---------- 冷卻阻斷彈窗 ---------- */
function openGuard(scoreData, signal) {
  state.pendingSignal = signal;
  const d = scoreData.decision;
  const secs = d.lock_submit_seconds;
  $('guardRisk').innerHTML = `
    <div class="gr-line"><span>風險評分</span><b>${scoreData.score} 分 / ${escapeHtml(scoreData.level_label)}</b></div>
    <div class="gr-line"><span>命中規則</span><b>${d.matched_rules.map(escapeHtml).join('、') || '—'}</b></div>
    <div class="gr-line"><span>分眾冷卻緩衝</span><b>${secs} 秒（${signal.user_segment === 'SENIOR' ? '熟齡' : '青年'}模式）</b></div>
    <div class="gr-line"><span>說明</span><span style="text-align:right;max-width:70%">${escapeHtml(d.reason)}</span></div>`;
  $('guardPurpose').value = '';
  $('guardPurposeType').value = '';
  $('guardAck').checked = false;
  $('guardError').classList.add('hidden');
  $('guardOverlay').classList.remove('hidden');

  let remain = secs;
  const ring = $('cooldownRing');
  const secEl = $('cooldownSec');
  const text = $('cooldownText');
  const btn = $('guardConfirmBtn');
  ring.classList.add('running');
  secEl.textContent = remain;
  text.textContent = '冷卻緩衝中，請先完成下方目的釐清…';
  btn.disabled = true;
  btn.textContent = `確認送出（冷卻中 ${remain}s）`;
  clearInterval(state.cooldownTimer);
  state.cooldownTimer = setInterval(() => {
    remain -= 1;
    if (remain > 0) {
      secEl.textContent = remain;
      btn.textContent = `確認送出（冷卻中 ${remain}s）`;
    } else {
      clearInterval(state.cooldownTimer);
      ring.classList.remove('running');
      secEl.textContent = '✓';
      text.textContent = '冷卻完成，請完成交易目的釐清並勾選確認。';
      updateGuardConfirm();
    }
  }, 1000);
}

function updateGuardConfirm() {
  const secsLeft = parseInt($('cooldownSec').textContent, 10);
  const cooled = !(secsLeft > 0);
  const purposeType = $('guardPurposeType').value;
  const purpose = $('guardPurpose').value.trim();
  const ack = $('guardAck').checked;
  const ok = cooled && purposeType && purpose.length >= 4 && ack;
  const btn = $('guardConfirmBtn');
  btn.disabled = !ok;
  if (cooled) btn.textContent = ok ? '確認送出（二次確認）' : '請完成目的釐清與勾選';
}

function closeGuard() {
  clearInterval(state.cooldownTimer);
  $('guardOverlay').classList.add('hidden');
  state.pendingSignal = null;
}

async function confirmTransfer() {
  const purposeType = $('guardPurposeType').value;
  const purposeText = $('guardPurpose').value.trim();
  const body = {
    signal: state.pendingSignal,
    cooldown_elapsed: true,
    acknowledged: $('guardAck').checked,
    purpose_answer: `${purposeType}：${purposeText}`,
  };
  const res = await API.post('api/transfer/confirm', body, () => localConfirm(body));
  if (res.status === 409 || res.data.status === 'DENIED') {
    const err = $('guardError');
    err.classList.remove('hidden');
    err.innerHTML = '無法完成確認：<br>' + (res.data.errors || []).map(escapeHtml).join('<br>');
    addEvent('TRANSFER_CONFIRM_DENIED', 'SCAM_GUARD_INTERVENE', [], (res.data.errors || []).join('；'));
    return;
  }
  closeGuard();
  const d = res.data;
  $('tfRisk').insertAdjacentHTML('beforeend', `
    <div class="decision-box none" style="margin-top:12px">
      <div>✅ ${escapeHtml(d.message || '已完成二次確認（原型不實際扣款）。')}</div>
      <div class="muted" style="margin-top:4px">稽核編號：${escapeHtml(d.audit_id || '')}｜模式：${res.online ? '後端 API' : '本地引擎'}</div>
    </div>`);
  addEvent('TRANSFER_CONFIRM', d.blocked ? 'CONFIRMED_AFTER_GUARD' : 'ALLOWED_NO_GUARD', [],
    `稽核編號 ${d.audit_id || ''}（${res.online ? '後端' : '本地'}）`);
}

function localConfirm(body) {
  const sig = normalizeSignal(body.signal || body);
  const decision = decide(sig);
  const risk = scoreTransfer(sig);
  if (decision.action !== 'SCAM_GUARD_INTERVENE') {
    return { status: 200, data: { status: 'CONFIRMED', blocked: false, audit_id: 'local-' + Date.now(), decision } };
  }
  const errors = [];
  if (!body.cooldown_elapsed) errors.push('冷卻時間尚未結束，請等待倒數完成');
  if (!body.acknowledged) errors.push('請勾選「已核對收款人姓名、帳號與金額」');
  if ((body.purpose_answer || '').trim().length < 4) errors.push('請完成交易目的釐清（至少輸入 4 個字）');
  if (errors) return { status: 409, data: { status: 'DENIED', errors, decision, risk } };
  return {
    status: 200,
    data: {
      status: 'CONFIRMED', blocked: true, audit_id: 'local-' + Date.now(), decision, risk,
      message: '已完成冷卻、目的釐清與二次確認，交易由您顯式確認送出（原型不實際扣款）。',
    },
  };
}

async function submitTransfer() {
  const res = await detectTransfer();
  const d = res.data.decision;
  if (d.action === 'SCAM_GUARD_INTERVENE') {
    openGuard(res.data, state.pendingSignal || collectSignal());
  } else {
    // 一般交易：直接走確認閘門（後端對非高風險回 ALLOWED_NO_GUARD）
    const body = { signal: collectSignal(), cooldown_elapsed: true, acknowledged: true, purpose_answer: '一般轉帳：已核對' };
    const c = await API.post('api/transfer/confirm', body, () => localConfirm(body));
    if (c.status === 200) {
      $('tfRisk').insertAdjacentHTML('beforeend', `
        <div class="decision-box none" style="margin-top:12px">
          <div>✅ ${escapeHtml(c.data.message || '一般轉帳已完成確認（原型不實際扣款）。')}</div>
          <div class="muted" style="margin-top:4px">稽核編號：${escapeHtml(c.data.audit_id || '')}</div>
        </div>`);
      addEvent('TRANSFER_CONFIRM', 'ALLOWED_NO_GUARD', [], `稽核編號 ${c.data.audit_id || ''}`);
    }
  }
}

function fillScenario(name) {
  const set = (id, v) => { $(id).value = v; };
  if (name === 'youthHigh') {
    set('tfNewPayee', true); set('tfPayee', '王小明'); set('tfAmount', 30000);
    state.amountEdits = 3; $('tfEdits').value = 3; state.lastAmount = '30000';
    set('tfScamProb', 0.42); set('tfHelpProb', 0.10);
  } else if (name === 'seniorHigh') {
    state.segment = 'SENIOR';
    document.body.dataset.segment = 'SENIOR';
    document.querySelectorAll('.seg-btn').forEach((b) => b.classList.toggle('active', b.dataset.seg === 'SENIOR'));
    $('segmentBanner').textContent = '熟齡模式：字級已放大、按鈕加大、扣款前提醒，高風險轉帳冷卻緩衝延長為 5 秒。';
    set('tfNewPayee', true); set('tfPayee', '王小明'); set('tfAmount', 30000);
    state.amountEdits = 3; $('tfEdits').value = 3; state.lastAmount = '30000';
    set('tfScamProb', 0.42); set('tfHelpProb', 0.10);
  } else if (name === 'normal') {
    set('tfNewPayee', false); set('tfPayee', '便利店'); set('tfAmount', 1200);
    state.amountEdits = 0; $('tfEdits').value = 0; state.lastAmount = '1200';
    set('tfScamProb', 0.05); set('tfHelpProb', 0.05);
  } else if (name === 'modelOnly') {
    set('tfNewPayee', false); set('tfPayee', '未知帳戶'); set('tfAmount', 5000);
    state.amountEdits = 0; $('tfEdits').value = 0; state.lastAmount = '5000';
    set('tfScamProb', 0.78); set('tfHelpProb', 0.2);
  }
  $('tfScamProbVal').textContent = $('tfScamProb').value;
  $('tfHelpProbVal').textContent = $('tfHelpProb').value;
  state.transferEnterAt = Date.now();
  detectTransfer();
}

function initTransfer() {
  const amountInput = $('tfAmount');
  amountInput.addEventListener('input', () => {
    if (amountInput.value !== state.lastAmount) {
      state.amountEdits += 1;
      state.lastAmount = amountInput.value;
      $('tfEdits').value = state.amountEdits;
    }
  });
  $('tfScamProb').addEventListener('input', (e) => { $('tfScamProbVal').textContent = e.target.value; });
  $('tfHelpProb').addEventListener('input', (e) => { $('tfHelpProbVal').textContent = e.target.value; });
  $('tfDetectBtn').addEventListener('click', detectTransfer);
  $('tfSubmitBtn').addEventListener('click', submitTransfer);
  document.querySelectorAll('.preset-row .chip[data-scenario]').forEach((chip) => {
    chip.addEventListener('click', () => fillScenario(chip.dataset.scenario));
  });
  $('guardConfirmBtn').addEventListener('click', confirmTransfer);
  $('guardCancelBtn').addEventListener('click', () => { closeGuard(); addEvent('TRANSFER_CANCEL', '', [], '使用者取消轉帳'); });
  ['guardPurpose', 'guardPurposeType', 'guardAck'].forEach((id) => $(id).addEventListener('input', updateGuardConfirm));
  $('guardPurposeType').addEventListener('change', updateGuardConfirm);
}

/* ============================================================
   模組 3：貸款教練
   ============================================================ */
function renderLoanResult(calc, explain) {
  const isInst = calc.method === 'EQUAL_INSTALLMENT';
  const kpis = isInst
    ? [
        ['每月固定還款', fmtMoney(calc.monthly_payment) + ' 元'],
        ['總利息', fmtMoney(calc.total_interest) + ' 元'],
        ['總還款', fmtMoney(calc.total_payment) + ' 元'],
      ]
    : [
        ['首月還款', fmtMoney(calc.first_month_payment) + ' 元'],
        ['末月還款', fmtMoney(calc.last_month_payment) + ' 元'],
        ['總利息', fmtMoney(calc.total_interest) + ' 元'],
      ];
  const rows = calc.schedule_preview.map((s) => `
    <tr><td>第 ${s.month} 期</td><td>${fmtMoney(s.principal)}</td><td>${fmtMoney(s.interest)}</td><td>${fmtMoney(s.payment)}</td><td>${fmtMoney(s.remaining)}</td></tr>`).join('');
  $('lnResult').innerHTML = `
    <div class="loan-kpis">
      ${kpis.map(([l, v]) => `<div class="kpi"><div class="k-label">${l}</div><div class="k-value">${v}</div></div>`).join('')}
    </div>
    <table class="loan-table">
      <thead><tr><th>期別</th><th>本金</th><th>利息</th><th>當期還款</th><th>剩餘本金</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>
    <p class="muted">僅顯示前 3 期預覽；${escapeHtml(calc.note)}</p>
    <div class="explain-box">
      <span class="src">白話說明 · 來源：${escapeHtml(explain.source)}${explain.llm_used ? '（受控 LLM + RAG）' : '（離線模板 / RAG）'}</span>
      <div>${escapeHtml(explain.text)}</div>
    </div>`;
}

async function runLoanCalc() {
  const body = {
    principal: $('lnPrincipal').value,
    annual_rate: $('lnRate').value,
    months: $('lnMonths').value,
    method: $('lnMethod').value,
  };
  let calc;
  try {
    const res = await API.post('api/loan/calc', body, () => calcLoan(body.principal, body.annual_rate, body.months, body.method));
    calc = res.data;
  } catch (e) {
    $('lnResult').innerHTML = `<div class="form-error">試算輸入有誤：${escapeHtml(e.message)}</div>`;
    return;
  }
  const exRes = await API.post('api/loan/explain', { calc, query: '貸款 本息 試算 白話說明' },
    () => ({ source: 'template', llm_used: false, text: templateExplain(calc) }));
  renderLoanResult(calc, exRes.data);
  addEvent('LOAN_CALC', 'LOAN_COACH', [],
    `${calc.method_label}｜本金 ${fmtMoney(calc.principal)}｜年利率 ${calc.annual_rate}%｜${calc.months} 期｜月供/首月 ${fmtMoney(calc.monthly_payment || calc.first_month_payment)}`);
}

async function runAgencyCheck() {
  const text = $('lnScamText').value;
  const res = await API.post('api/loan/agency-check', { text }, () => detectAgency(text));
  const r = res.data;
  if (!r.is_suspicious) {
    $('lnScamResult').innerHTML = `<div class="scam-result"><div class="safe">✅ ${escapeHtml(r.level_label)}。${escapeHtml(r.correct_action)}</div></div>`;
  } else {
    $('lnScamResult').innerHTML = `<div class="scam-result"><div class="hit">
      <b>${escapeHtml(r.level_label)}</b>
      <ul>${r.hits.map((h) => `<li><b>「${escapeHtml(h.keyword)}」</b>：${escapeHtml(h.advice)}</li>`).join('')}</ul>
      <div style="margin-top:8px">${escapeHtml(r.correct_action)}</div></div></div>`;
  }
  addEvent('LOAN_AGENCY_CHECK', r.is_suspicious ? 'SCAM_GUARD_INTERVENE' : 'NONE', [], `等級 ${r.level}｜命中 ${r.hits.length} 個關鍵字`);
}

async function runEligibility() {
  const body = {
    income_monthly: $('elIncome').value,
    credit_score: $('elScore').value,
    debt_ratio: $('elRatio').value,
    overdue_months: $('elOverdue').value,
  };
  const res = await API.post('api/loan/eligibility', body, () => assessEligibility(body));
  const r = res.data;
  const badge = r.eligible
    ? '<span class="elig-badge ok">✅ ' + escapeHtml(r.level_label) + '</span>'
    : '<span class="elig-badge build">🛠 ' + escapeHtml(r.level_label) + '</span>';
  const reasons = `<ul>${r.reasons.map((x) => `<li>${escapeHtml(x)}</li>`).join('')}</ul>`;
  const coaching = r.coaching.length
    ? `<div class="coaching">${r.coaching.map((s) => `<div class="step"><b>${s.step}. ${escapeHtml(s.title)}</b><div class="muted">${escapeHtml(s.detail)}</div></div>`).join('')}</div>`
    : '';
  $('elResult').innerHTML = `<div class="elig-result">${badge}${reasons}${coaching}</div>`;
  addEvent('LOAN_ELIGIBILITY', r.eligible ? 'NONE' : 'LOAN_COACH', [], r.level_label);
}

function initLoan() {
  $('lnCalcBtn').addEventListener('click', runLoanCalc);
  $('lnScamBtn').addEventListener('click', runAgencyCheck);
  $('lnScamSampleBtn').addEventListener('click', () => {
    $('lnScamText').value = '我可以幫你代辦貸款，保證包過，只要先繳 3000 元手續費，再把驗證碼給我代接電話。';
  });
  $('elBtn').addEventListener('click', runEligibility);
}

/* ============================================================
   稽核日誌
   ============================================================ */
async function refreshAudit() {
  const mode = $('auditMode');
  const list = $('auditList');
  if (API.online) {
    const data = await API.get('api/audit?n=100');
    if (data && Array.isArray(data.entries)) {
      mode.textContent = '目前顯示後端 LAYER 04 稽核日誌（logs/audit.jsonl，含觸發訊號、命中規則與決策）。';
      list.innerHTML = data.entries.slice().reverse().map(renderAuditItem).join('') || '<p class="muted" style="padding:14px">尚無後端日誌。</p>';
      return;
    }
  }
  mode.textContent = '目前為純前端模式，顯示本機操作事件（啟動 python -m tricore.server 後可查看後端完整稽核日誌）。';
  list.innerHTML = state.events.slice().reverse().map((e) => `
    <div class="audit-item">
      <div class="a-head"><span class="a-seq">#${String(e.seq).padStart(3, '0')}</span><span class="a-event">${escapeHtml(e.event)}</span><span class="muted">${e.ts}</span>${e.action ? `<span class="level-tag ${e.action.includes('GUARD') ? 'CRITICAL' : e.action.includes('COACH') ? 'MEDIUM' : 'LOW'}">${escapeHtml(e.action)}</span>` : ''}</div>
      ${e.detail ? `<pre>${escapeHtml(e.detail)}</pre>` : ''}
    </div>`).join('') || '<p class="muted" style="padding:14px">尚無本機事件。</p>';
}
function renderAuditItem(e) {
  const payload = { ...e };
  delete payload.seq; delete payload.ts; delete payload.event;
  return `<div class="audit-item">
    <div class="a-head"><span class="a-seq">#${String(e.seq).padStart(3, '0')}</span><span class="a-event">${escapeHtml(e.event)}</span><span class="muted">${escapeHtml(e.ts || '')}</span></div>
    <pre>${escapeHtml(JSON.stringify(payload, null, 2))}</pre>
  </div>`;
}

function initAudit() {
  $('auditRefreshBtn').addEventListener('click', refreshAudit);
  $('auditClearBtn').addEventListener('click', () => { state.events = []; renderEventStream(); refreshAudit(); });
}

/* ============================================================
   啟動
   ============================================================ */
async function init() {
  initSegment();
  initTabs();
  initSavings();
  initTransfer();
  initLoan();
  initAudit();
  renderEventStream();

  await API.health();
  renderBackendStatus();

  // 首屏自動產生示範內容
  await createSavings(true);
  runLoanCalc();
  runEligibility();
  if (API.online) refreshAudit();
}

document.addEventListener('DOMContentLoaded', init);
