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
const filterCount = () => Object.values(filter).filter(v => v !== '' && v !== false).length;

// A stock with no value for a chosen condition does not pass it
function passes(r){
  return FILTER_NUMBERS.every(([key, , col, test]) => filter[key] === undefined || test(num(r, col), Number(filter[key])))
    && FILTER_CHOICES.every(([key, , col]) => !filter[key] || String(at(r, col) || '').includes(filter[key]))
    && FILTER_TICKS.every(([key, , test]) => !filter[key] || test(r))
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
  const ticks = el('div', 'checks');
  FILTER_TICKS.forEach(([key, label]) => {
    const l = el('label'), box = el('input');
    box.type = 'checkbox'; box.checked = !!filter[key]; inputs[key] = box;
    l.append(box, label); ticks.appendChild(l);
  });
  const apply = el('button', 'main', 'Show stocks'), clear = el('button', '', 'Clear all');
  clear.type = 'button';
  clear.onclick = () => { filter = {}; store('filter', filter); $('stockDlg').close(); draw(); };
  form.append(grid, ticks, apply, clear);
  form.onsubmit = e => {
    e.preventDefault();
    filter = {};
    for (const [key, input] of Object.entries(inputs)) {
      let v = input.type === 'checkbox' ? input.checked : input.value.trim();
      if (FILTER_NUMBERS.some(f => f[0] === key) && isNaN(Number(v))) v = '';
      if (v !== '' && v !== false) filter[key] = v;
    }
    store('filter', filter);
    $('stockDlg').close();
    draw();
  };
  sheet('Custom filter', form);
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
