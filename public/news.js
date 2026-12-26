// News tab: headlines from the latest screener run, with the named stocks'
// price change. Uses the main script's helpers (el, at, rows, cols, watch).
let newsItems = [], newsOnlyMine = false;

function newsWhen(iso){
  return new Intl.DateTimeFormat('en-IN', {timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit'}).format(new Date(iso));
}

function renderNews(){
  const box = $('news'); box.textContent = '';
  const bar = el('div', 'row newsbar');
  const mine = item => item.stocks.some(s => watch.has(s));
  [[false, 'All', newsItems.length], [true, '★ My stocks', newsItems.filter(mine).length]].forEach(([value, label, count]) => {
    const b = el('button', newsOnlyMine === value ? 'on' : '', `${label} ${count}`);
    b.type = 'button';
    b.onclick = () => { newsOnlyMine = value; renderNews(); };
    bar.appendChild(b);
  });
  box.appendChild(bar);

  const list = newsOnlyMine ? newsItems.filter(mine) : newsItems;
  const panel = el('div', 'panel');
  list.forEach(item => {
    if (!String(item.link).startsWith('https://')) return;
    const line = el('div', 'news-item'), link = el('a', '', item.title), meta = el('div', 'news-meta');
    link.href = item.link; link.target = '_blank'; link.rel = 'noopener noreferrer';
    meta.appendChild(el('span', 'dim', `Economic Times · ${newsWhen(item.time)}`));
    item.stocks.forEach(symbol => {
      const r = rows.find(x => at(x, 'STOCK') === symbol);
      if (!r) return;
      const change = Number(at(r, 'DAY_CHG_PCT'));
      const tag = el('span', 'chip', symbol + ' ');
      tag.dataset.stock = symbol;
      tag.appendChild(el('span', change > 0 ? 'up' : change < 0 ? 'down' : '', (change > 0 ? '+' : '') + change + '%'));
      meta.appendChild(tag);
    });
    line.append(link, meta);
    panel.appendChild(line);
  });
  if (!list.length) panel.appendChild(el('div', 'dim', !newsItems.length ? 'Headlines appear after the next screener run.'
    : 'No headlines name your starred stocks right now.'));
  box.appendChild(panel);
  box.appendChild(el('p', 'dim', 'Tap a headline to read it. Updated with each screener run. The price change is the stock’s latest day change, not proof the news caused it.'));
}
