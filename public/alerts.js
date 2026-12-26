// Phone notifications and price alerts, for signed-in approved users.
// journal.js provides window.member: {sb, id()} when such a user is signed in.
(() => {
  const supported = 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
  const iPhone = /iPhone|iPad|iPod/.test(navigator.userAgent);
  const installed = matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  if (supported) navigator.serviceWorker.register('sw.js').catch(() => {});

  const btn = (text, cls, fn) => { const b = el('button', cls, text); b.type = 'button'; b.onclick = fn; return b; };
  const bytes = key => Uint8Array.from(atob(key.replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0));
  const current = async () => supported ? (await navigator.serviceWorker.ready).pushManager.getSubscription() : null;

  async function turnOn(){
    // the permission prompt must be the first thing after the tap
    if (await Notification.requestPermission() !== 'granted') throw new Error('Notifications are blocked. Allow them in your phone settings.');
    const sb = window.member.sb;
    const {data} = await sb.from('push_public').select('public_key').eq('id', 1);
    if (!data || !data.length) throw new Error('Not ready yet. Try again after the next screener run.');
    const reg = await navigator.serviceWorker.ready;
    const sub = await reg.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: bytes(data[0].public_key)});
    const json = sub.toJSON();
    const {error} = await sb.from('push_subscriptions').upsert(
      {endpoint: json.endpoint, p256dh: json.keys.p256dh, auth: json.keys.auth}, {onConflict: 'endpoint', ignoreDuplicates: true});
    if (error) { await sub.unsubscribe(); throw new Error('Could not turn on. Try again.'); }
  }

  async function turnOff(){
    const sub = await current();
    if (!sub) return;
    if (window.member) await window.member.sb.from('push_subscriptions').delete().eq('endpoint', sub.endpoint);
    await sub.unsubscribe();
  }

  // The on/off block used in the Account and stock sheets
  function panel(onlyIfOff){
    const box = el('div', 'notify');
    const paint = async () => {
      box.textContent = '';
      if (iPhone && !installed) {
        box.appendChild(el('p', 'dim', 'For notifications on iPhone: open this site in Safari, tap Share, then Add to Home Screen. Open it from that icon and sign in.'));
        return;
      }
      if (!supported) { box.appendChild(el('p', 'dim', 'This browser cannot show notifications.')); return; }
      const on = !!(await current()) && Notification.permission === 'granted';
      if (on && onlyIfOff) return;
      const msg = el('div', 'msg');
      const b = btn(on ? 'Turn off notifications on this device' : 'Turn on notifications', on ? '' : 'main', async () => {
        b.disabled = true; msg.textContent = '';
        try { await (on ? turnOff() : turnOn()); await paint(); }
        catch (e) { msg.textContent = e.message || 'Something went wrong. Try again.'; b.disabled = false; }
      });
      b.style.width = '100%';
      box.append(el('p', 'dim', on ? 'Notifications are on: your price alerts and a 4 PM reminder to add the day’s earnings.'
        : 'Get your price alerts and a 4 PM reminder to add the day’s earnings.'), b, msg);
    };
    paint();
    return box;
  }

  // Price alert form inside a stock's detail sheet
  function forStock(symbol, price){
    const box = el('div');
    box.appendChild(el('h3', '', 'Price alert'));
    if (!window.member) { box.appendChild(el('p', 'dim', 'Sign in with an approved account to set price alerts.')); return box; }
    const sb = window.member.sb;
    const form = el('form', 'form'), grid = el('div', 'two'), msg = el('div', 'msg');
    const [above, below] = ['Alert when it rises to', 'Alert when it falls to'].map(label => {
      const l = el('label', '', label), i = el('input');
      i.type = 'number'; i.step = 'any'; i.min = '0'; i.inputMode = 'decimal';
      l.appendChild(i); grid.appendChild(l);
      return i;
    });
    const save = el('button', 'main', 'Save alert');
    form.append(grid, msg, save);
    sb.from('price_alerts').select('above,below').eq('symbol', symbol).eq('user_id', window.member.id()).then(({data}) => {
      if (data && data[0]) { above.value = data[0].above ?? ''; below.value = data[0].below ?? ''; }
    });
    form.onsubmit = async e => {
      e.preventDefault();
      msg.style.color = '';
      const up = above.value === '' ? null : Number(above.value), down = below.value === '' ? null : Number(below.value);
      if (up !== null && up <= price) { msg.textContent = `Enter more than the current price, ₹${price}.`; return; }
      if (down !== null && down >= price) { msg.textContent = `Enter less than the current price, ₹${price}.`; return; }
      save.disabled = true;
      const table = sb.from('price_alerts');
      const {error} = up === null && down === null
        ? await table.delete().eq('symbol', symbol).eq('user_id', window.member.id())
        : await table.upsert({user_id: window.member.id(), symbol, above: up, below: down}, {onConflict: 'user_id,symbol'});
      save.disabled = false;
      if (error) { msg.textContent = 'Could not save. Try again.'; return; }
      // a stock with an alert also goes on the watchlist
      if ((up !== null || down !== null) && !watch.has(symbol)) {
        watch.add(symbol);
        try { localStorage.setItem('watch', JSON.stringify([...watch])); } catch (err) {}
        draw();
      }
      msg.style.color = 'var(--up)';
      msg.textContent = up === null && down === null ? 'Alert removed.' : 'Saved. It alerts once.';
    };
    box.append(form, panel(true));
    return box;
  }

  // Tapping the 4 PM reminder opens the journal
  function openFrom(url){
    if (new URL(url, location.href).searchParams.get('open') !== 'journal') return;
    let tries = 0;
    const timer = setInterval(() => {
      if (window.member) { clearInterval(timer); document.querySelector('#stockDlg').close(); $('navJournal').click(); }
      else if (++tries > 40) clearInterval(timer);
    }, 250);
  }
  if (supported) navigator.serviceWorker.addEventListener('message', e => e.data && openFrom(e.data.page));
  openFrom(location.href);

  window.alertsUI = {panel, forStock, turnOff};
})();
