// Custom filter, position size calculator and past signal results.
// Loaded before the main script; its functions use the main script's helpers
// (at, num, el, sheet, draw) when they are called.

// ---- Custom filter -------------------------------------------------------
// [key, label, column, test]
const FILTER_NUMBERS = [
  ['scoreMin', 'Score at least', 'CONFLUENCE', (v, x) => v >= x],
  ['scoreMax', 'Score at most', 'CONFLUENCE', (v, x) => v <= x],
  ['rsiMin', 'RSI from', 'RSI14', (v, x) => v >= x],
  ['rsiMax', 'RSI to', 'RSI14', (v, x) => v <= x],
  ['dayMin', 'Day % from', 'DAY_CHG_PCT', (v, x) => v >= x],
  ['dayMax', 'Day % to', 'DAY_CHG_PCT', (v, x) => v <= x],
  ['priceMin', 'Price from', 'CMP', (v, x) => v >= x],
  ['priceMax', 'Price to', 'CMP', (v, x) => v <= x],
  ['rvolMin', 'Volume at least (x)', 'RVOL_SLOT_30M', (v, x) => v >= x],
  ['niftyMin', 'vs Nifty % at least', 'VS_NIFTY_PCT', (v, x) => v >= x],
];
const FILTER_CHOICES = [
  ['trend', 'Daily trend', 'EMA9_28_CROSS_D', [['BULL', 'Bullish'], ['BEAR', 'Bearish']]],
  ['orb', 'Opening range', 'ORB', [['ABOVE', 'Above'], ['BELOW', 'Below']]],
  ['prev', 'Previous day range', 'DRB', [['ABOVE', 'Above'], ['BELOW', 'Below']]],
];
const FILTER_TICKS = [
  ['dma200', 'Above 200 DMA', r => num(r, 'PCT_DIFF_200DMA') > 0],
  ['high52', 'Within 5% of 52W high', r => Math.abs(num(r, 'PCT_FROM_52W_HIGH')) <= 5],
  ['breakout', '20-day breakout', r => at(r, 'BRK20') === 'ABOVE'],
  ['inside', 'Inside day', r => num(r, 'INSIDE_DAY') === 1],
  ['nr7', 'NR7', r => num(r, 'NR7') === 1],
  ['squeeze', 'Squeeze', r => num(r, 'SQUEEZE') === 1],
];

const stored = (key, fallback) => { try { return JSON.parse(localStorage.getItem(key)) || fallback; } catch (e) { return fallback; } };
const store = (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); } catch (e) {} };
let filter = stored('filter', {});
const filterCount = () => Object.entries(filter).filter(([k, v]) => k !== 'rules' && k !== 'hide' && v !== '' && v !== false).length
  + (filter.rules || []).length + Object.keys(filter.hide || {}).length;
// unticked values of a text column; new values show up by default
const cellText = (r, c) => String(at(r, c) ?? '');

// "Any column" rules: [{col, op, value}]. Two rules on one column make a range.
const OPERATORS = [
  ['gt', '> more than', (v, x) => v > x],
  ['ge', '≥ at least', (v, x) => v >= x],
  ['eq', '= equal to', (v, x) => v === x],
  ['le', '≤ at most', (v, x) => v <= x],
  ['lt', '< less than', (v, x) => v < x],
];
const ruleTest = (v, {op, value}) => !isNaN(v) && OPERATORS.find(o => o[0] === op)[2](v, value);
function numberColumns(){
  return cols.filter(c => {
    if (c === 'S_NO') return false;
    const values = rows.map(r => at(r, c)).filter(v => v !== '' && v !== 'NA' && v !== undefined && v !== null);
    return values.length > 0 && values.every(v => !isNaN(Number(v)));
  });
}
const COLUMN_NAMES = {
  EMA9_15M: 'EMA 9 (15 min)', PCT_DIFF_EMA9_15M: 'vs EMA 9, 15 min %', BARS_SINCE_CROSS_75M: 'Bars since 75-min cross',
  BARS_SINCE_CROSS_D: 'Days since daily cross', ORB_HIGH: 'Opening range high', ORB_LOW: 'Opening range low',
  PDH: 'Previous day high', PDL: 'Previous day low', DMA200: '200-day average', DMA50: '50-day average', DMA20: '20-day average',
  PCT_DIFF_50DMA: 'vs 50DMA %', PCT_DIFF_20DMA: 'vs 20DMA %', RVOL_SLOT_15M: 'Volume vs usual, 15 min (x)',
  RVOL_SLOT_30M: 'Volume vs usual, 30 min (x)', VDU_FLAG: 'Volume dry-up (1 = yes)', RSI_SLOPE_3: 'RSI change, 3 days',
  WK52_HIGH: '52-week high', WK52_LOW: '52-week low', PCT_FROM_52W_LOW: 'From 52W low %', ATR_PCT: 'Average daily range %',
  AVG_TURNOVER_CR: 'Average turnover (₹ Cr)', GAP_PCT: 'Opening gap %', CHECKS_ALIGNED: 'Checks used in score',
  INSIDE_DAY: 'Inside day (1 = yes)', NR7: 'NR7 (1 = yes)', STREAK: 'Up or down days in a row', SQUEEZE: 'Squeeze (1 = yes)',
  PIVOT: 'Pivot', CPR_TOP: 'CPR top', CPR_BOT: 'CPR bottom',
};
const columnName = c => COLUMN_NAMES[c] || ([...FOCUS, ...MORE].find(f => f[0] === c) || [])[1] || nice(c);
function numberColumns(){
  return cols.filter(c => {
    if (c === 'S_NO') return false;
    const values = rows.map(r => at(r, c)).filter(v => v !== '' && v !== 'NA' && v !== undefined && v !== null);
    return values.length > 0 && values.every(v => !isNaN(Number(v)));
  });
}

// Conditions on one column must all be true, unless "or" was chosen for them.
// Different columns must each be true.
function rulesPass(r){
  const groups = {};
  (filter.rules || []).forEach(x => (groups[x.col] = groups[x.col] || []).push(x));
  return Object.entries(groups).every(([col, list]) =>
    list[list.some(x => x.or) ? 'some' : 'every'](x => ruleTest(num(r, col), x)));
}

// A stock with no value for a chosen condition does not pass it
function passes(r){
  return FILTER_NUMBERS.every(([key, , col, test]) => filter[key] === undefined || test(num(r, col), Number(filter[key])))
    && FILTER_CHOICES.every(([key, , col]) => !filter[key] || String(at(r, col) || '').includes(filter[key]))
    && FILTER_TICKS.every(([key, , test]) => !filter[key] || test(r))
    && rulesPass(r)
    && Object.entries(filter.hide || {}).every(([col, values]) => !values.includes(cellText(r, col)))
    && (!filter.sector || sectorOf[at(r, 'STOCK')] === filter.sector);
}

function filterLine(matches){
  const n = filterCount(), line = $('filterLine');
  $('filterBtn').textContent = n ? `Filter (${n})` : 'Filter';
  $('filterBtn').classList.toggle('on', n > 0);
  line.hidden = !n; line.textContent = '';
  if (!n) return;
  const clear = el('button', '', 'Clear');
  clear.type = 'button';
  clear.onclick = () => { filter = {}; store('filter', filter); draw(); };
  line.append(`Your filter: ${matches} of ${rows.length} stocks`, clear);
}

function field(label, input){ const l = el('label', '', label); l.appendChild(input); return l; }
function numberInput(value){
  const i = el('input'); i.type = 'number'; i.step = 'any'; i.inputMode = 'decimal';
  i.value = value === undefined ? '' : value;
  return i;
}
function choice(value, options){
  const s = el('select');
  [['', 'Any'], ...options].forEach(([v, text]) => { const o = el('option', '', text); o.value = v; s.appendChild(o); });
  s.value = value || '';
  return s;
}

function filterDialog(){
  const form = el('form', 'form'), inputs = {};
  const grid = el('div', 'two');
  const sectors = [...new Set(Object.values(sectorOf))].sort().map(s => [s, s]);
  inputs.sector = choice(filter.sector, sectors);
  grid.appendChild(field('Sector', inputs.sector));
  FILTER_CHOICES.forEach(([key, label, , options]) => { inputs[key] = choice(filter[key], options); grid.appendChild(field(label, inputs[key])); });
  FILTER_NUMBERS.forEach(([key, label]) => {
    inputs[key] = numberInput(filter[key]);
    // phone number pads have no minus key
    if (/day|score|nifty/.test(key)) inputs[key].inputMode = 'text', inputs[key].type = 'text';
    grid.appendChild(field(label, inputs[key]));
  });
  // any number column, from / to, as many as wanted
  const custom = el('div', 'rules'), list = el('div', 'form'), rules = [];
  const available = numberColumns();
  function addRule(rule = {}){
    const box = el('div', 'rule'), pick = el('select'), op = el('select'), value = numberInput();
    const names = rule.col && !available.includes(rule.col) ? [rule.col, ...available] : available;
    [['', 'Choose column'], ...names.map(c => [c, columnName(c)])].forEach(([v, text]) => { const o = el('option', '', text); o.value = v; pick.appendChild(o); });
    pick.value = rule.col || '';
    pick.setAttribute('aria-label', 'Column');
    OPERATORS.forEach(([v, text]) => { const o = el('option', '', text); o.value = v; op.appendChild(o); });
    op.value = rule.op || 'gt';
    op.setAttribute('aria-label', 'Condition');
    // phone number pads have no minus key
    value.type = 'text'; value.inputMode = 'text'; value.placeholder = 'Number'; value.setAttribute('aria-label', 'Number');
    value.value = rule.value === undefined ? '' : rule.value;
    const remove = el('button', '', '✕'), entry = {pick, op, value, or: rule.or, col: rule.col};
    remove.type = 'button'; remove.setAttribute('aria-label', 'Remove this condition');
    remove.onclick = () => { rules.splice(rules.indexOf(entry), 1); box.remove(); };
    box.append(pick, op, value, remove);
    rules.push(entry); list.appendChild(box);
    return pick;
  }
  const add = el('button', '', '+ Add condition');
  add.type = 'button'; add.onclick = () => addRule().focus();
  (filter.rules && filter.rules.length ? filter.rules : [{}]).forEach(addRule);
  custom.append(el('b', '', 'Any column'), el('div', 'dim', 'Pick a column, a condition and a number.'), list, add);

  const ticks = el('div', 'checks');
  FILTER_TICKS.forEach(([key, label]) => {
    const l = el('label'), box = el('input');
    box.type = 'checkbox'; box.checked = !!filter[key]; inputs[key] = box;
    l.append(box, label); ticks.appendChild(l);
  });
  const apply = el('button', 'main', 'Show stocks'), clear = el('button', '', 'Clear all');
  clear.type = 'button';
  clear.onclick = () => { filter = {}; store('filter', filter); $('stockDlg').close(); draw(); };
  form.append(custom, grid, ticks, apply, clear);
  form.onsubmit = e => {
    e.preventDefault();
    filter = filter.hide ? {hide: filter.hide} : {};   // column ticks stay
    for (const [key, input] of Object.entries(inputs)) {
      let v = input.type === 'checkbox' ? input.checked : input.value.trim();
      if (FILTER_NUMBERS.some(f => f[0] === key) && isNaN(Number(v))) v = '';
      if (v !== '' && v !== false) filter[key] = v;
    }
    const limit = input => { const t = input.value.replace(/,/g, '').trim(); return t === '' || isNaN(Number(t)) ? undefined : Number(t); };
    const chosen = rules.map(({pick, op, value, or, col}) => ({col: pick.value, op: op.value, value: limit(value), ...(or && pick.value === col ? {or} : {})}))
      .filter(x => x.col && x.value !== undefined);
    if (chosen.length) filter.rules = chosen;
    store('filter', filter);
    $('stockDlg').close();
    draw();
  };
  sheet('Custom filter', form);
}

// ---- Filter on a column name, like Excel ----------------------------------
function closeColumnMenu(){
  const m = document.getElementById('colmenu');
  if (m) m.remove();
}
document.addEventListener('pointerdown', e => { if (!e.target.closest('#colmenu, .colbtn')) closeColumnMenu(); });
document.addEventListener('keydown', e => { if (e.key === 'Escape') closeColumnMenu(); });
addEventListener('resize', () => { const m = document.getElementById('colmenu'); if (m && !m.contains(document.activeElement)) closeColumnMenu(); });

const columnFiltered = c => (filter.rules || []).some(x => x.col === c) || !!(filter.hide || {})[c];

function columnMenu(anchor, col, label){
  const open = document.getElementById('colmenu');
  closeColumnMenu();
  if (open && open.dataset.col === col) return;
  const menu = el('form', 'form'); menu.id = 'colmenu'; menu.dataset.col = col;
  menu.setAttribute('aria-label', 'Filter ' + label);
  const numeric = numberColumns().includes(col);
  const plain = (text, fn) => { const b = el('button', '', text); b.type = 'button'; b.onclick = fn; return b; };
  // replace whatever this column had, then redraw
  const save = (rules, hidden) => {
    const others = (filter.rules || []).filter(x => x.col !== col).concat(rules);
    const hide = {...filter.hide};
    delete hide[col];
    if (hidden.length) hide[col] = hidden;
    filter = {...filter, rules: others, hide};
    if (!others.length) delete filter.rules;
    if (!Object.keys(hide).length) delete filter.hide;
    store('filter', filter);
    closeColumnMenu();
    draw();
  };
  const order = d => { $('sort').value = ''; sortCol = col; dir = d; closeColumnMenu(); draw(); };
  menu.append(el('b', '', label),
    plain(numeric ? '↑ Smallest first' : '↑ A to Z', () => order(1)),
    plain(numeric ? '↓ Largest first' : '↓ Z to A', () => order(-1)));

  let apply;
  if (numeric) {
    const mine = (filter.rules || []).filter(x => x.col === col);
    const lines = [0, 1].map(i => {
      const line = el('div', 'cond'), op = el('select'), value = numberInput();
      OPERATORS.forEach(([v, text]) => { const o = el('option', '', text); o.value = v; op.appendChild(o); });
      op.value = mine[i] ? mine[i].op : i ? 'lt' : 'gt';
      op.setAttribute('aria-label', i ? 'Second condition' : 'Condition');
      value.type = 'text'; value.inputMode = 'text'; value.placeholder = 'Number';
      value.setAttribute('aria-label', i ? 'Second number' : 'Number');
      value.value = mine[i] ? mine[i].value : '';
      line.append(op, value);
      return {line, op, value};
    });
    // how the second condition joins the first
    const join = el('div', 'join'), radios = {};
    [['and', 'And'], ['or', 'Or']].forEach(([v, text]) => {
      const l = el('label'), radio = el('input');
      radio.type = 'radio'; radio.name = 'join'; radio.value = v;
      radio.checked = (v === 'or') === mine.some(x => x.or);
      radios[v] = radio; l.append(radio, text); join.appendChild(l);
    });
    join.appendChild(el('span', 'dim', '(optional)'));
    menu.append(lines[0].line, join, lines[1].line);
    apply = () => save(lines.map(({op, value}) => {
      const t = value.value.replace(/,/g, '').trim();
      return t === '' || isNaN(Number(t)) ? null : {col, op: op.value, value: Number(t)};
    }).filter(Boolean).map((x, i, list) => list.length > 1 && radios.or.checked ? {...x, or: true} : x), []);
  } else {
    const hidden = new Set((filter.hide || {})[col]);
    const values = [...new Set(rows.map(r => cellText(r, col)))].sort();
    const find = el('input'); find.type = 'search'; find.placeholder = 'Search'; find.setAttribute('aria-label', 'Search values');
    const list = el('div', 'values');
    const boxes = values.map(v => {
      const l = el('label'), box = el('input');
      box.type = 'checkbox'; box.checked = !hidden.has(v);
      l.append(box, v === '' ? '(blank)' : nice(v)); list.appendChild(l);
      return {v, box, l};
    });
    const shownBoxes = () => boxes.filter(b => !b.l.hidden);
    find.oninput = () => boxes.forEach(b => b.l.hidden = !nice(b.v).toLowerCase().includes(find.value.trim().toLowerCase()));
    const all = el('div', 'cond');
    all.append(plain('Tick all', () => shownBoxes().forEach(b => b.box.checked = true)),
               plain('Untick all', () => shownBoxes().forEach(b => b.box.checked = false)));
    if (values.length > 8) menu.append(find);
    menu.append(all, list);
    // after a search, only the ticked matches are kept, as Excel does
    apply = () => save([], boxes.filter(b => !b.box.checked || b.l.hidden).map(b => b.v));
  }
  const ok = el('button', 'main', 'Apply');
  const bottom = el('div', 'cond');
  bottom.append(ok, plain('Clear', () => save([], [])));
  menu.appendChild(bottom);
  menu.onsubmit = e => { e.preventDefault(); apply(); };

  document.body.appendChild(menu);
  const at_ = anchor.getBoundingClientRect(), width = menu.offsetWidth;
  menu.style.left = Math.max(8, Math.min(at_.left, document.documentElement.clientWidth - width - 8)) + scrollX + 'px';
  menu.style.top = at_.bottom + 6 + scrollY + 'px';
  menu.scrollIntoView({block: 'nearest'});
}

// ---- Position size calculator --------------------------------------------
const rupees = x => '₹' + Number(x).toLocaleString('en-IN', {maximumFractionDigits: 2});

// Returns null until the inputs make sense
function positionSize({capital, risk, entry, stop, target, lot}){
  if (!(capital > 0 && risk > 0 && entry > 0 && stop > 0) || entry === stop) return null;
  const perShare = Math.abs(entry - stop), budget = capital * risk / 100, buy = stop < entry;
  // small allowance so 2000 / 4.999999999 counts as 400
  let qty = Math.floor(budget / perShare + 1e-9), lots = null, capped = false;
  if (lot > 0) { lots = Math.floor(qty / lot); qty = lots * lot; }
  else if (qty * entry > capital) { qty = Math.floor(capital / entry); capped = true; }
  const reward = target > 0 && (buy ? target > entry : target < entry) ? Math.abs(target - entry) : null;
  return {buy, perShare, budget, qty, lots, capped, value: qty * entry, loss: qty * perShare,
    ratio: reward && reward / perShare, profit: reward && qty * reward};
}

function calculator(symbol){
  const r = symbol && rows.find(x => at(x, 'STOCK') === symbol), saved = stored('calc', {});
  const inputs = {
    capital: numberInput(saved.capital), risk: numberInput(saved.risk || 1),
    entry: numberInput(r ? num(r, 'CMP') : ''), stop: numberInput(''),
    target: numberInput(''), lot: numberInput(''),
  };
  const form = el('form', 'form'), grid = el('div', 'two'), result = el('div');
  [['capital', 'Your capital ₹'], ['risk', 'Risk per trade %'], ['entry', 'Entry price'], ['stop', 'Stop loss price'],
   ['target', 'Target (optional)'], ['lot', 'Lot size (F&O only)']].forEach(([key, label]) => grid.appendChild(field(label, inputs[key])));
  form.append(grid, result);
  form.onsubmit = e => e.preventDefault();
  const work = () => {
    const x = Object.fromEntries(Object.entries(inputs).map(([k, i]) => [k, Number(i.value)]));
    store('calc', {capital: inputs.capital.value, risk: inputs.risk.value});
    result.textContent = '';
    const out = positionSize(x);
    if (!out) { result.appendChild(el('p', 'dim', 'Enter capital, risk, entry and stop loss.')); return; }
    const big = out.lots === null ? `${out.qty.toLocaleString('en-IN')} shares` : `${out.lots} lot${out.lots === 1 ? '' : 's'} (${out.qty.toLocaleString('en-IN')} qty)`;
    const head = el('p', '', `${out.buy ? 'Buy' : 'Sell'} up to `);
    head.appendChild(el('b', '', big));
    result.appendChild(head);
    const list = [];
    pairs(list, 'Numbers', [['Risk allowed', rupees(out.budget)], ['Risk per share', rupees(out.perShare)],
      ['Loss if stop is hit', rupees(out.loss), 'down'], [out.lots === null ? 'Money needed' : 'Contract value', rupees(out.value)],
      ['Reward to risk', out.ratio && `${out.ratio.toFixed(2)} : 1`], ['Profit at target', out.profit ? rupees(out.profit) : '', 'up']]);
    result.append(...list);
    let warn = '';
    if (out.lots === 0) warn = `One lot would risk ${rupees(x.lot * out.perShare)} (${(x.lot * out.perShare / x.capital * 100).toFixed(1)}% of capital), more than you allow.`;
    else if (out.capped) warn = 'Limited by your capital, so the risk is below your limit.';
    if (warn) result.appendChild(el('p', 'msg', warn));
    result.appendChild(el('p', 'dim', 'Before brokerage, taxes and margin. A price gap can lose more than the stop.'));
  };
  form.oninput = work;
  work();
  sheet(symbol ? `Position size · ${symbol}` : 'Position size', form);
}

// ---- Past signal results -------------------------------------------------
function successRates(){
  if (!past) { sheet('Past success', el('p', 'dim', 'These numbers appear after the next screener run.')); return; }
  const day = s => new Date(s + 'T00:00:00').toLocaleDateString('en-IN', {day: 'numeric', month: 'short', year: 'numeric'});
  const body = el('div'), bar = el('div', 'row');
  let ahead = 5;
  const show = () => {
    body.textContent = ''; bar.textContent = '';
    [[1, 'Next day'], [5, 'After 5 days']].forEach(([n, label]) => {
      const b = el('button', n === ahead ? 'on' : '', label);
      b.type = 'button'; b.onclick = () => { ahead = n; show(); };
      bar.appendChild(b);
    });
    [['BULL', 'Bullish signals: closed higher'], ['BEAR', 'Bearish signals: closed lower']].forEach(([side, title]) => {
      body.appendChild(el('h3', '', title));
      const grid = el('div', 'rates');
      grid.append(el('span', 'name dim', 'Signal'), el('span', 'dim', 'Signal'), el('span', 'dim', 'Any stock'));
      past.rows.filter(x => x.side === side).forEach(x => {
        const hit = x['hit' + ahead], base = x['base' + ahead], count = x['n' + ahead];
        const name = el('span', 'name', x.name);
        name.appendChild(el('small', '', `${count.toLocaleString('en-IN')} times${count < 100 ? ' · too few to trust' : ''}`));
        // green or red only when it differs from the market by 3 points or more
        const cls = count >= 100 && hit - base >= 3 ? 'up' : count >= 100 && base - hit >= 3 ? 'down' : '';
        grid.append(name, el('span', cls, hit === null ? '–' : Math.round(hit) + '%'), el('span', 'dim', base === null ? '–' : Math.round(base) + '%'));
      });
      body.appendChild(grid);
    });
  };
  show();
  const about = el('p', 'dim', `${past.stocks} stocks, ${day(past.from)} to ${day(past.to)}. "Any stock" is how often all stocks moved that way on the same days. A signal helps only if it beats that. Costs are not counted, and the past does not predict the future.`);
  sheet('Past success', bar, body, about);
}
