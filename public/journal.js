// Sign in, sign up and the private trade journal.
// The database rules decide who can read what; this file only draws the screens.
(() => {
  if (!window.supabase) { document.getElementById('account').hidden = true; return; }
  const MONTHS = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];

  let user = null, me = null, members = [], entries = [], holidays = {}, limits = {};
  const REASONS = ['Breakout', 'Pullback', 'Reversal', 'Screener signal', 'News', 'Tip', 'FOMO', 'Revenge trade', 'No plan'];
  let who = '', mode = 'month', cursor = null, loadedFor = '';

  const store = {
    get: k => { try { return localStorage.getItem(k); } catch (e) { return null; } },
    set: (k, v) => { try { localStorage.setItem(k, v); } catch (e) {} },
  };
  const h = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
  // Forget the sign-in after 30 days without opening the site (before the client reads it)
  const seen = Number(store.get('lastSeen'));
  if (seen && Date.now() - seen > 30 * 864e5) { try { localStorage.removeItem('sb-pzdgakmefqhglggofzrj-auth-token'); } catch (e) {} }
  const sb = window.supabase.createClient('https://pzdgakmefqhglggofzrj.supabase.co', KEY);

  const button = (text, cls, fn) => { const b = h('button', cls, text); b.type = 'button'; b.onclick = fn; return b; };

  // India date and time, whatever the phone is set to
  function india(){
    const p = Object.fromEntries(new Intl.DateTimeFormat('en-CA', {timeZone:'Asia/Kolkata', year:'numeric', month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit', hourCycle:'h23'})
      .formatToParts(new Date()).map(x => [x.type, x.value]));
    return {date: `${p.year}-${p.month}-${p.day}`, mins: Number(p.hour) * 60 + Number(p.minute)};
  }
  const weekday = d => new Date(d + 'T00:00:00Z').getUTCDay();   // 0 Sunday, 6 Saturday
  const net = e => Number(e.pnl) - Number(e.charges);
  const rupees = n => (n < 0 ? '−₹' : '₹') + Math.abs(n).toLocaleString('en-IN', {maximumFractionDigits: 2});
  const short = n => { const a = Math.abs(n), s = a >= 1e5 ? (a / 1e5).toFixed(1) + 'L' : a >= 1e3 ? (a / 1e3).toFixed(1) + 'k' : Math.round(a); return (n < 0 ? '−' : n > 0 ? '+' : '') + s; };
  const cls = n => n > 0 ? 'up' : n < 0 ? 'down' : '';
  const nice = d => `${Number(d.slice(8))} ${MONTHS[Number(d.slice(5,7)) - 1]} ${d.slice(0,4)}`;

  const dlg = $('dlg');
  function open(title, ...content){
    dlg.textContent = '';
    const head = h('div', 'row');
    head.append(h('h2', 'grow', title), button('✕', '', () => dlg.close()));
    head.firstChild.style.margin = '0';
    head.lastChild.setAttribute('aria-label', 'Close');
    dlg.append(head, ...content);
    if (!dlg.open) dlg.showModal();
  }
  function field(label, type, extra = {}){
    const wrap = h('label', '', label), input = h(type === 'textarea' || type === 'select' ? type : 'input');
    if (input.tagName === 'INPUT') input.type = type;
    Object.assign(input, extra);
    wrap.appendChild(input);
    return [wrap, input];
  }
  function form(submitText, onSubmit, ...children){
    const f = h('form', 'form'), msg = h('div', 'msg'), go = h('button', 'main', submitText);
    msg.setAttribute('aria-live', 'polite');
    f.append(...children, msg, go);
    f.onsubmit = async ev => {
      ev.preventDefault(); go.disabled = true; msg.textContent = '';
      try { await onSubmit(msg); } catch (e) { msg.textContent = e.message || 'Something went wrong. Try again.'; }
      go.disabled = false;
    };
    return f;
  }
  const check = ({data, error}) => { if (error) throw error; return data; };

  // ---------------------------------------------------------------- account
  function signDialog(signup){
    const [eWrap, email] = field('Email', 'email', {required: true, autocomplete: 'email'});
    const [pWrap, pass] = field('Password', 'password', {required: true, minLength: 8, autocomplete: signup ? 'new-password' : 'current-password'});
    const pick = h('div', 'row');
    pick.append(button('Sign in', signup ? '' : 'on', () => signDialog(false)), button('Sign up', signup ? 'on' : '', () => signDialog(true)));
    const extra = signup ? [h('div', 'dim', 'The journal opens after the admin approves you. The admin can see your journal entries.')] : [];
    open(signup ? 'Create account' : 'Sign in', pick, form(signup ? 'Sign up' : 'Sign in', async msg => {
      const args = {email: email.value.trim(), password: pass.value};
      const data = check(signup ? await sb.auth.signUp(args) : await sb.auth.signInWithPassword(args));
      if (signup && !data.session) { msg.textContent = 'Account created, but email confirmation is still on. Ask the admin.'; return; }
      dlg.close();
    }, eWrap, pWrap, ...extra));
  }

  function accountDialog(){
    const [wrap, pass] = field('New password', 'password', {required: true, minLength: 8, autocomplete: 'new-password'});
    const state = !me ? 'Loading' : me.is_admin ? 'Admin' : me.approved ? 'Journal access' : 'Waiting for admin approval';
    open('Account', h('p', '', user.email), h('p', 'dim', state),
      form('Change password', async msg => {
        check(await sb.auth.updateUser({password: pass.value}));
        pass.value = ''; msg.textContent = 'Password changed.';
      }, wrap),
      ...(canUse() && window.alertsUI ? [window.alertsUI.panel()] : []),
      button('Sign out', 'note-line', async () => {
        // stop this device getting the signed-out user's notifications
        try { if (window.alertsUI) await window.alertsUI.turnOff(); } catch (e) {}
        await sb.auth.signOut({scope: 'local'}); dlg.close();
      }));
  }
  $('account').onclick = () => user ? accountDialog() : signDialog(false);

  // ---------------------------------------------------------------- data
  const canUse = () => !!me && (me.approved || me.is_admin);
  // what alerts.js needs, only while an approved user is signed in
  function share(){ window.member = user && canUse() ? {sb, id: () => user.id} : null; }

  async function loadMember(){
    const list = check(await sb.from('members').select('*').order('created_at'));
    me = list.find(m => m.user_id === user.id) || null;
    members = me && me.is_admin ? list : [];
  }
  async function loadEntries(){
    // read in pages: the API returns at most 1000 rows at a time
    const all = [];
    for (let from = 0; ; from += 1000) {
      const page = check(await sb.from('journal').select('*').eq('user_id', who).order('trade_date').range(from, from + 999));
      all.push(...page);
      if (page.length < 1000) break;
    }
    entries = all;
  }

  async function refresh(){
    if (!user) return;
    try {
      await loadMember();
      if (canUse()) {
        if (!who) who = user.id;
        const days = check(await sb.from('nse_holidays').select('day,name'));
        holidays = Object.fromEntries(days.map(d => [d.day, d.name]));
        const mineOnly = check(await sb.from('journal_limits').select('daily,weekly').eq('user_id', user.id));
        limits = mineOnly[0] || {};
        await loadEntries();
      }
      render();
      remind();
    } catch (e) {
      $('status').textContent = 'Journal could not load. Check your connection.';
    }
  }

  function render(){
    const approved = canUse();
    share();
    $('account').textContent = user ? 'Account' : 'Sign in';
    $('navJournal').hidden = !user;
    const box = $('journal'); box.textContent = '';
    if (!user) {
      if (!box.hidden) document.querySelector('#nav button').click();
      return;
    }
    if (!approved) {
      const wait = h('div', 'panel');
      wait.style.marginTop = '20px';
      wait.append(h('h2', '', 'Waiting for approval'), h('p', 'dim', 'Ask the admin to approve ' + user.email + '.'), button('Check again', '', refresh));
      box.appendChild(wait);
      return;
    }
    const mine = who === user.id;
    const bar = h('div', 'row tabs');
    if (me.is_admin && members.length > 1) {
      const sel = h('select'); sel.id = 'who'; sel.setAttribute('aria-label', 'Whose journal');
      members.filter(m => m.approved || m.is_admin).forEach(m => sel.add(new Option(m.user_id === user.id ? 'My journal' : m.email, m.user_id, false, m.user_id === who)));
      sel.style.width = 'auto';
      sel.onchange = async () => { who = sel.value; try { await loadEntries(); render(); } catch (e) { $('status').textContent = 'Journal could not load.'; } };
      bar.appendChild(sel);
    }
    bar.append(button('Month', mode === 'month' ? 'on' : '', () => { mode = 'month'; render(); }),
      button('Year', mode === 'year' ? 'on' : '', () => { mode = 'year'; render(); }), h('span', 'grow'));
    if (mine) bar.append(button('Loss limits', '', limitsDialog), button('+ Add entry', 'main', () => entryDialog(india().date)));
    box.appendChild(bar);
    if (!mine) box.appendChild(h('div', 'dim', 'Viewing another user’s journal (read only).'));
    if (mine) limitCards(box);
    (mode === 'month' ? monthView : yearView)(box, mine);
    if (me.is_admin) adminView(box);
  }

  function summary(box, list, extra){
    const nets = list.map(net), wins = nets.filter(n => n > 0).length, losses = nets.filter(n => n < 0).length;
    const total = nets.reduce((a, n) => a + n, 0), charges = list.reduce((a, e) => a + Number(e.charges), 0);
    const cards = h('div', 'cards');
    [['Net after charges', rupees(total), cls(total)], ['Winning / losing days', `${wins} / ${losses}`, ''],
     ['Best day', nets.length ? rupees(Math.max(...nets)) : '–', cls(Math.max(0, ...nets))],
     ['Worst day', nets.length ? rupees(Math.min(...nets)) : '–', cls(Math.min(0, ...nets))],
     ['Charges', rupees(charges), ''], ...extra].forEach(([label, value, c]) => {
      const card = h('div', 'card'), b = h('b', c, value);
      b.style.fontSize = '19px';
      card.append(h('span', 'dim', label), b); cards.appendChild(card);
    });
    box.appendChild(cards);
  }

  function pager(box, title, back, next){
    const row = h('div', 'row'), t = h('h2', 'grow', title);
    t.style.textAlign = 'center'; t.style.margin = '0';
    const a = button('‹', '', back), b = button('›', '', next);
    a.setAttribute('aria-label', 'Previous'); b.setAttribute('aria-label', 'Next');
    row.append(a, t, b); box.appendChild(row);
  }

  function monthView(box, mine){
    const [y, m] = cursor, key = `${y}-${String(m + 1).padStart(2, '0')}`;
    const move = d => () => { const x = new Date(Date.UTC(y, m + d, 1)); cursor = [x.getUTCFullYear(), x.getUTCMonth()]; render(); };
    pager(box, `${MONTHS[m]} ${y}`, move(-1), move(1));
    const list = entries.filter(e => e.trade_date.startsWith(key));
    const byDay = Object.fromEntries(list.map(e => [e.trade_date, e]));
    const invested = list.filter(e => Number(e.invested) > 0);
    summary(box, list, [['Average money put in', invested.length ? rupees(Math.round(invested.reduce((a, e) => a + Number(e.invested), 0) / invested.length)) : '–', '']]);

    const cal = h('div', 'cal'), today = india().date;
    ['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].forEach(d => cal.appendChild(h('small', '', d)));
    for (let i = (weekday(key + '-01') + 6) % 7; i > 0; i--) cal.appendChild(h('span'));
    const last = new Date(Date.UTC(y, m + 1, 0)).getUTCDate();
    for (let d = 1; d <= last; d++) {
      const date = `${key}-${String(d).padStart(2, '0')}`, e = byDay[date], holiday = holidays[date];
      const off = holiday || [0, 6].includes(weekday(date));
      const cell = button('', [e ? (net(e) >= 0 ? 'win' : 'loss') : off ? 'off' : '', date === today ? 'today' : ''].join(' '),
        () => { if (mine && date <= today) entryDialog(date); else if (e) viewDialog(e); });
      cell.append(h('span', '', d), h('i', e ? cls(net(e)) : 'na', e ? short(net(e)) : holiday ? 'Holiday' : ''));
      cell.title = holiday || '';
      cal.appendChild(cell);
    }
    box.appendChild(cal);
    reasonTable(box, list);

    const closed = Object.entries(holidays).filter(([d]) => d.startsWith(key)).map(([d, n]) => `${Number(d.slice(8))}: ${n}`);
    if (closed.length) box.appendChild(h('p', 'dim', 'Market holidays · ' + closed.join(', ')));

    box.appendChild(h('h2', '', 'Day by day'));
    const panel = h('div', 'panel');
    [...list].reverse().forEach(e => {
      const line = h('div', 'item'), info = h('span', '', nice(e.trade_date));
      info.style.flex = '1';
      const detail = [e.trade_type, (e.reasons || []).join(', '), Number(e.invested) ? 'put in ' + rupees(Number(e.invested)) : '', e.note].filter(Boolean).join(' · ');
      if (detail) info.append(h('div', 'dim', detail));
      line.append(info, h('b', cls(net(e)), rupees(net(e))));
      line.lastChild.style.flex = 'none';
      line.style.cursor = 'pointer';
      line.onclick = () => mine ? entryDialog(e.trade_date) : viewDialog(e);
      panel.appendChild(line);
    });
    if (!list.length) panel.appendChild(h('div', 'item dim', 'No entries this month.'));
    box.appendChild(panel);
  }

  function yearView(box){
    const y = cursor[0];
    pager(box, String(y), () => { cursor = [y - 1, cursor[1]]; render(); }, () => { cursor = [y + 1, cursor[1]]; render(); });
    const list = entries.filter(e => e.trade_date.startsWith(y + '-'));
    // largest fall of the running total from its highest point
    let run = 0, peak = 0, drop = 0;
    list.forEach(e => { run += net(e); peak = Math.max(peak, run); drop = Math.max(drop, peak - run); });
    const decided = list.filter(e => net(e) !== 0).length;
    summary(box, list, [['Largest fall from a peak', drop ? rupees(-drop) : '₹0', drop ? 'down' : ''],
      ['Winning days share', decided ? Math.round(list.filter(e => net(e) > 0).length / decided * 100) + '%' : '–', '']]);

    const months = MONTHS.map((name, i) => {
      const l = list.filter(e => Number(e.trade_date.slice(5,7)) === i + 1);
      return {name, days: l.length, total: l.reduce((a, e) => a + net(e), 0)};
    });
    const max = Math.max(1, ...months.map(x => Math.abs(x.total))), chart = h('div', 'months');
    months.forEach(x => {
      const col = h('div'), up = h('span'), down = h('span');
      const bar = h('i');
      bar.style.height = Math.abs(x.total) / max * 100 + '%';
      bar.style.background = x.total >= 0 ? 'var(--up)' : 'var(--down)';
      (x.total >= 0 ? up : down).appendChild(bar);
      col.append(up, down, h('small', '', x.name[0]));
      col.title = `${x.name}: ${rupees(x.total)}`;
      chart.appendChild(col);
    });
    box.appendChild(chart);

    const wrap = h('div', 'wrap'), table = h('table');
    const head = table.insertRow();
    ['Month', 'Days', 'Net', 'Running total'].forEach(t => head.appendChild(h('th', '', t)));
    let total = 0;
    months.forEach((x, i) => {
      if (!x.days) return;
      total += x.total;
      const tr = table.insertRow();
      tr.style.cursor = 'pointer';
      tr.onclick = () => { cursor = [y, i]; mode = 'month'; render(); };
      tr.insertCell().textContent = x.name;
      tr.insertCell().textContent = x.days;
      tr.insertCell().appendChild(h('span', cls(x.total), rupees(x.total)));
      tr.insertCell().appendChild(h('span', cls(total), rupees(total)));
    });
    if (list.length) { wrap.appendChild(table); box.appendChild(wrap); }
    else box.appendChild(h('p', 'dim', 'No entries this year.'));
    reasonTable(box, list);
  }

  // ---------------------------------------------------------------- loss limits
  const addDays = (date, n) => new Date(Date.parse(date + 'T00:00:00Z') + n * 864e5).toISOString().slice(0, 10);
  // money lost (after charges) between two dates; 0 when the total is a gain
  const lost = (from, to) => Math.max(0, -entries.filter(e => e.trade_date >= from && e.trade_date <= to).reduce((a, e) => a + net(e), 0));

  function limitCards(box){
    const today = india().date, monday = addDays(today, -((weekday(today) + 6) % 7));
    const items = [['Today', Number(limits.daily), lost(today, today)], ['This week', Number(limits.weekly), lost(monday, today)]]
      .filter(([, limit]) => limit > 0);
    if (!items.length) return;
    const cards = h('div', 'cards');
    items.forEach(([label, limit, used]) => {
      const over = used >= limit, card = h('div', 'card');
      const b = h('b', over ? 'down' : '', over ? 'Limit reached' : rupees(Math.round(limit - used)) + ' left');
      b.style.fontSize = '19px';
      const track = h('div', 'bar'), fill = h('i', 'g');
      fill.style.width = Math.min(100, used / limit * 100) + '%';
      fill.style.background = over ? 'var(--down)' : used >= limit * 0.75 ? '#fbbf24' : 'var(--accent)';
      track.appendChild(fill);
      card.append(h('span', 'dim', `${label}: lost ${rupees(used)} of ${rupees(limit)}`), b, track);
      cards.appendChild(card);
    });
    box.appendChild(cards);
    if (items.some(([, limit, used]) => used >= limit)) box.appendChild(h('p', 'msg', 'You have reached your loss limit. Consider not trading until it resets.'));
  }

  function limitsDialog(){
    const [dw, daily] = field('Most you are willing to lose in a day (₹)', 'number', {min: 1, step: '0.01', inputMode: 'decimal', value: limits.daily || ''});
    const [ww, weekly] = field('Most you are willing to lose in a week (₹)', 'number', {min: 1, step: '0.01', inputMode: 'decimal', value: limits.weekly || ''});
    open('Loss limits', h('p', 'dim', 'Leave a box empty for no limit. With notifications on, you get a warning the next trading morning if you reached one.'),
      form('Save limits', async () => {
        const next = {daily: Number(daily.value) || null, weekly: Number(weekly.value) || null};
        check(await sb.from('journal_limits').upsert({user_id: user.id, ...next}, {onConflict: 'user_id'}));
        limits = next;
        dlg.close(); render();
      }, dw, ww));
  }

  // ---------------------------------------------------------------- reasons
  function reasonTable(box, list){
    const rows = REASONS.map(name => {
      const days = list.filter(e => (e.reasons || []).includes(name));
      return {name, days: days.length, wins: days.filter(e => net(e) > 0).length, total: days.reduce((a, e) => a + net(e), 0)};
    }).filter(r => r.days).sort((a, b) => b.total - a.total);
    if (!rows.length) return;
    box.appendChild(h('h2', '', 'Results by reason'));
    const wrap = h('div', 'wrap'), table = h('table');
    const head = table.insertRow();
    ['Reason', 'Days', 'Won', 'Net'].forEach(t => head.appendChild(h('th', '', t)));
    rows.forEach(r => {
      const tr = table.insertRow();
      tr.insertCell().textContent = r.name;
      tr.insertCell().textContent = r.days;
      tr.insertCell().textContent = `${r.wins} of ${r.days}`;
      tr.insertCell().appendChild(h('span', cls(r.total), rupees(r.total)));
    });
    wrap.appendChild(table);
    box.append(wrap, h('p', 'dim', 'A day with two reasons counts under both.'));
  }

  function adminView(box){
    const others = members.filter(m => !m.is_admin);
    box.appendChild(h('h2', '', `Users (${others.length})`));
    const panel = h('div', 'panel');
    others.forEach(m => {
      const line = h('div', 'item'), name = h('span', '', m.email);
      name.style.cssText = 'flex:1;min-width:0;overflow-wrap:anywhere';
      line.append(name, button(m.approved ? 'Remove access' : 'Approve', m.approved ? '' : 'main', async () => {
        if (!confirm(`${m.approved ? 'Remove journal access for' : 'Approve'} ${m.email}?`)) return;
        const {error} = await sb.from('members').update({approved: !m.approved}).eq('user_id', m.user_id);
        if (error) { alert(error.message); return; }
        if (who === m.user_id) who = user.id;
        refresh();
      }));
      panel.appendChild(line);
    });
    if (!others.length) panel.appendChild(h('div', 'item dim', 'Nobody has signed up yet.'));
    box.appendChild(panel);
  }

  // ---------------------------------------------------------------- entries
  function viewDialog(e){
    open(nice(e.trade_date), h('p', cls(net(e)), 'Net ' + rupees(net(e))),
      h('p', 'dim', `Put in ${rupees(Number(e.invested))} · charges ${rupees(Number(e.charges))}`),
      h('p', 'dim', [e.trade_type, (e.reasons || []).join(', '), e.note].filter(Boolean).join(' · ')));
  }

  function entryDialog(date){
    const [dw, day] = field('Date', 'date', {required: true, max: india().date, value: date});
    const [iw, invested] = field('Money put in (₹)', 'number', {min: 0, step: '0.01', inputMode: 'decimal'});
    const [rw, result] = field('Result', 'select');
    result.add(new Option('Profit', '1')); result.add(new Option('Loss', '-1'));
    const [aw, amount] = field('Profit or loss amount, before charges (₹)', 'number', {min: 0, step: '0.01', required: true, inputMode: 'decimal'});
    const [cw, charges] = field('Charges and brokerage (₹)', 'number', {min: 0, step: '0.01', inputMode: 'decimal'});
    const [tw, type] = field('Type', 'select');
    ['', 'Intraday', 'Option buying', 'Swing', 'Other'].forEach(t => type.add(new Option(t || 'Not set', t)));
    const [nw, note] = field('Note', 'textarea', {maxLength: 500, rows: 2});
    const why = h('div', 'why'), chosen = new Set();
    const chips = REASONS.map(name => {
      const chip = button(name, '', () => { chosen.has(name) ? chosen.delete(name) : chosen.add(name); paint(); });
      why.appendChild(chip);
      return chip;
    });
    const paint = () => chips.forEach((chip, i) => {
      chip.className = chosen.has(REASONS[i]) ? 'on' : '';
      chip.setAttribute('aria-pressed', chosen.has(REASONS[i]));
    });
    const rsw = h('div');
    rsw.append(h('div', 'dim', 'Why did you take the trades? (tap all that apply)'), why);
    const remove = button('Delete this entry', '', async () => {
      if (!confirm(`Delete the entry for ${nice(day.value)}? This cannot be undone.`)) return;
      const {error} = await sb.from('journal').delete().eq('user_id', user.id).eq('trade_date', day.value);
      if (error) { alert(error.message); return; }
      dlg.close(); refresh();
    });
    let own = [];
    // one entry per day: picking a day that has one opens it for correction
    const fill = () => {
      const e = own.find(x => x.trade_date === day.value);
      invested.value = e ? Number(e.invested) || '' : '';
      result.value = e && Number(e.pnl) < 0 ? '-1' : '1';
      amount.value = e ? Math.abs(Number(e.pnl)) : '';
      charges.value = e ? Number(e.charges) || '' : '';
      type.value = e ? e.trade_type || '' : '';
      note.value = e ? e.note || '' : '';
      chosen.clear(); (e && e.reasons || []).forEach(r => chosen.add(r)); paint();
      remove.hidden = !e;
    };
    own = who === user.id ? entries : [];
    day.onchange = fill; fill();
    open('Trade entry', form('Save', async () => {
      check(await sb.from('journal').upsert({
        user_id: user.id, trade_date: day.value, invested: Number(invested.value || 0),
        pnl: Number(result.value) * Number(amount.value), charges: Number(charges.value || 0),
        trade_type: type.value || null, note: note.value.trim() || null, reasons: REASONS.filter(r => chosen.has(r)), updated_at: new Date().toISOString(),
      }, {onConflict: 'user_id,trade_date'}));
      dlg.close();
      who = user.id;
      cursor = [Number(day.value.slice(0,4)), Number(day.value.slice(5,7)) - 1];
      refresh();
    }, dw, iw, rw, aw, cw, tw, rsw, nw), remove);
  }

  // ---------------------------------------------------------------- reminder
  // After 3:30 PM India time on a trading day, if today has no entry.
  async function remind(){
    if (!user || !canUse() || dlg.open || document.hidden) return;
    const now = india(), key = `remind:${user.id}`;
    if (now.mins < 15 * 60 + 30 || [0, 6].includes(weekday(now.date)) || holidays[now.date] || store.get(key) === now.date) return;
    const {data, error} = await sb.from('journal').select('trade_date').eq('user_id', user.id).eq('trade_date', now.date);
    if (error || data.length || dlg.open) return;
    open('Market closed', h('p', 'dim', 'Add today’s profit or loss.'),
      button('Add entry', 'main', async () => { who = user.id; await loadEntries(); entryDialog(now.date); }),
      button('Not today', 'note-line', () => { store.set(key, now.date); dlg.close(); }));
  }

  // ---------------------------------------------------------------- session
  function touch(){ store.set('lastSeen', String(Date.now())); }

  sb.auth.onAuthStateChange((event, session) => {
    // run outside the callback so later Supabase calls do not block it
    setTimeout(() => {
      const next = session ? session.user : null;
      if (next) touch();
      user = next;
      if ((next ? next.id : '') === loadedFor) return;
      loadedFor = next ? next.id : '';
      me = null; members = []; entries = []; limits = {}; who = loadedFor;
      const t = india().date;
      cursor = [Number(t.slice(0,4)), Number(t.slice(5,7)) - 1];
      if (user) { render(); refresh(); } else { if (dlg.open) dlg.close(); render(); }
    }, 0);
  });
  setInterval(remind, 60000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden && user) { touch(); refresh(); } });
})();
