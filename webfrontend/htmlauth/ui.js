// Abfallkalender web UI
(function () {
  'use strict';
  const $ = (id) => document.getElementById(id);

  function toast(msg, err) {
    const t = $('ak-toast');
    t.textContent = msg;
    t.className = 'show' + (err ? ' err' : '');
    clearTimeout(toast.tm);
    toast.tm = setTimeout(() => { t.className = ''; }, err ? 7000 : 3500);
  }

  async function post(action, data, btn) {
    const fd = new FormData();
    fd.append('action', action);
    for (const [k, v] of Object.entries(data || {})) {
      if (Array.isArray(v)) v.forEach((x) => fd.append(k + '[]', x));
      else fd.append(k, v);
    }
    if (btn) { btn.disabled = true; btn.dataset.label = btn.textContent; btn.textContent = 'Bitte warten …'; }
    try {
      const r = await fetch('ajax.php', { method: 'POST', body: fd, credentials: 'same-origin' });
      const j = await r.json();
      if (!j.ok) toast(j.error || 'Fehler', true);
      return j;
    } catch (e) {
      toast('Keine Antwort vom LoxBerry: ' + e, true);
      return { ok: false };
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = btn.dataset.label; }
    }
  }

  const reload = () => setTimeout(() => location.reload(), 700);

  // ---- share view link (LoxBerry runs on http: navigator.clipboard is only available on https/localhost)
  function copyText(input) {
    const text = input.value;
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text).then(() => true, () => legacyCopy(input));
    }
    return Promise.resolve(legacyCopy(input));
  }
  function legacyCopy(input) {
    input.focus();
    input.select();
    input.setSelectionRange(0, input.value.length);
    let ok = false;
    try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
    return ok;
  }
  const cc = $('ak-compact-copy');
  if (cc) cc.addEventListener('click', async () => { if (await copyText($('ak-compact-url'))) toast('Adresse kopiert'); });
  const cp = $('ak-copy');
  if (cp) cp.addEventListener('click', async () => {
    const ok = await copyText($('ak-view-url'));
    if (ok) {
      toast('Link in die Zwischenablage kopiert');
      cp.textContent = 'Kopiert ✓';
      setTimeout(() => { cp.textContent = 'Link kopieren'; }, 2000);
    } else {
      toast('Kopieren nicht möglich – Link ist markiert, bitte mit Strg+C kopieren', true);
    }
  });
  const nk = $('ak-newkey');
  if (nk) nk.addEventListener('click', async () => {
    if (!confirm('Neuen Link erzeugen? Der bisherige Link funktioniert danach nicht mehr.')) return;
    const j = await post('view_key', {}, nk);
    if (j.ok) { toast('Neuer Link erzeugt'); reload(); }
  });
  [['ak-viewoff', '0'], ['ak-viewon', '1']].forEach(([id, on]) => {
    const b = $(id);
    if (b) b.addEventListener('click', async () => {
      if (on === '0' && !confirm('Geteilte Ansicht deaktivieren? Der Link zeigt dann nichts mehr an.')) return;
      const j = await post('view_enable', { on }, b);
      if (j.ok) reload();
    });
  });

  // ---- opening hours update interval
  const hu = $('ak-save-hu');
  if (hu) hu.addEventListener('click', async () => {
    const j = await post('save_hours_update', { hours_update: $('ak-hours-update').hours_update.value }, hu);
    if (j.ok) { toast('Gespeichert'); reload(); }
  });
  const rh = $('ak-refresh-hours');
  if (rh) rh.addEventListener('click', async () => {
    const j = await post('refresh_hours', {}, rh);
    if (j.ok) { toast('Suche und Aktualisierung laufen im Hintergrund'); pollSearch(true); }
  });

  // ---- overview
  const rb = $('ak-refresh');
  if (rb) rb.addEventListener('click', async () => {
    const j = await post('refresh', {}, rb);
    if (j.ok) { toast(j.count + ' Termine geladen'); reload(); }
  });


  // ---- place & source (whole Austria)
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const el = (html) => { const t = document.createElement('template'); t.innerHTML = html.trim(); return t.content.firstChild; };

  // where: id of the location, or { loc, gkz } from the address panel (gkz: municipality that is saved together with the source)
  const locId = (where) => (where && where.loc) || (typeof where === 'string' && where) || 'zuhause';
  const savedSource = (where) => AK_SRCS[locId(where)] || {};
  async function useSource(src, btn, where) {
    const j = await post('set_source', { source: JSON.stringify(src), loc: locId(where), gkz: (where && where.gkz) || '' }, btn);
    if (j.ok) { toast('Gespeichert – ' + j.count + ' Termine (' + (j.types || []).join(', ') + ')'); reload(); }
  }

  // text field with suggestions; items: [{ name, ... }], onPick(item or null) when the choice changes
  let comboNo = 0;
  function combo(label, onPick) {
    const id = 'ak-dl-' + (++comboNo);
    const node = el('<label>' + esc(label) + ' <input type="text" data-role="none" autocomplete="off" list="' + id + '" disabled><datalist id="' + id + '"></datalist></label>');
    const inp = node.querySelector('input'), dl = node.querySelector('datalist');
    const key = (x) => x.trim().replace(/\s+/g, ' ').toLowerCase();
    let items = [], cur = null, tm = null;
    const check = (final) => {
      clearTimeout(tm);
      const it = items.find((x) => key(x.name) === key(inp.value)) || null;
      inp.classList.toggle('ak-bad', !!final && !it && inp.value.trim() !== '');
      if (final && !it && inp.value.trim()) toast('„' + inp.value.trim() + '“ gibt es hier nicht – bitte einen Vorschlag wählen', true);
      if (it !== cur) { cur = it; onPick(it); }
    };
    inp.addEventListener('focus', () => inp.select());
    inp.addEventListener('input', () => { clearTimeout(tm); tm = setTimeout(() => check(false), 500); });
    inp.addEventListener('change', () => check(true));
    return {
      node,
      get item() { check(false); return cur; },
      wait(text) { clearTimeout(tm); items = []; cur = null; inp.value = ''; inp.disabled = true; inp.placeholder = text || ''; inp.classList.remove('ak-bad'); dl.innerHTML = ''; },
      set(list, name) {
        items = list;
        cur = null;
        inp.disabled = !list.length;
        inp.placeholder = list.length ? 'eintippen oder auswählen' : 'keine Einträge';
        dl.innerHTML = '';
        list.forEach((x) => dl.appendChild(new Option(x.name, x.name)));
        const it = list.find((x) => x.name === name) || (list.length === 1 ? list[0] : null);
        inp.value = it ? it.name : '';
        if (it) { cur = it; onPick(it); }
      },
    };
  }
  // frame of an address form: fields, extra area, save button
  function addressForm(c, sub, fields) {
    const box = el('<div class="ak-cand"><div class="ak-cand-h"><strong>' + esc(c.label) + '</strong> <span class="ak-sub">' + esc(sub) + '</span></div>'
      + '<div class="ak-row fields"></div><div class="extra"></div><div><button type="button" data-role="none" class="ak-btn ak-primary" disabled>Speichern &amp; Termine laden</button></div></div>');
    fields.forEach((f) => box.querySelector('.fields').appendChild(f.node));
    return { box, extra: box.querySelector('.extra'), btn: box.querySelector('button') };
  }

  // municipality search
  const gq = $('ak-gem-q');
  if (gq) {
    let tm = null, seq = 0;
    gq.addEventListener('input', () => {
      clearTimeout(tm);
      tm = setTimeout(async () => {
        const q = gq.value.trim();
        const out = $('ak-gem-results');
        if (q.length < 2) { out.innerHTML = ''; return; }
        const my = ++seq;
        const j = await post('gemeinde_search', { q });
        if (my !== seq || !j.ok) return;
        out.innerHTML = j.results.length ? '' : '<p class="ak-sub">Keine Gemeinde gefunden.</p>';
        j.results.forEach((g) => {
          const b = el('<button type="button" class="ak-result" data-role="none"><strong>' + esc(g.name) + '</strong> <span class="ak-sub">' + esc(g.status) + ', '
            + esc(g.state) + ' · PLZ ' + esc(g.plz.slice(0, 3).join(', ')) + (g.plz.length > 3 ? ' …' : '') + '</span></button>');
          b.addEventListener('click', async () => {
            const r = await post('set_place', { gkz: g.gkz }, b);
            if (r.ok) { toast(g.name + ' gewählt – jetzt die Quelle suchen'); reload(); }
          });
          out.appendChild(b);
        });
      }, 300);
    });
  }

  // GEM2GO Müllabfrage: street + house number
  function muellabfrageForm(c, where) {
    const cur = savedSource(where);
    const hn = combo('Hausnummer', (x) => { f.btn.disabled = !x; });
    const st = combo('Ortschaft / Straße', (x) => {
      f.btn.disabled = true;
      if (!x) { hn.wait('zuerst die Straße'); return; }
      const nums = x.numbers.map((k) => ({ id: k.id, name: k.label, typids: k.typids }));
      hn.set(nums, x.id === cur.street_id ? (nums.find((k) => k.id === cur.hnr_id) || {}).name : '');
    });
    const f = addressForm(c, c.page_url, [st, hn]);
    hn.wait('zuerst die Straße');
    st.set(c.streets, (c.streets.find((x) => x.id === cur.street_id) || {}).name);
    f.btn.addEventListener('click', () => {
      const s = st.item, n = hn.item;
      if (!s || !n) { toast('Bitte Straße und Hausnummer wählen', true); return; }
      useSource({ type: 'gem2go', kind: 'muellabfrage', page_url: c.page_url, menuonr: c.menuonr, typids: n.typids,
                  street_id: s.id, hnr_id: n.id, label: s.name + ' ' + n.name }, f.btn, where);
    });
    return f.box;
  }

  // zerowaste.io: street (+ house number)
  function zerowasteForm(c, where) {
    let seq = 0;
    const hn = combo('Hausnummer', (x) => { f.btn.disabled = !x; });
    const st = combo('Straße', async (x) => {
      const my = ++seq;
      f.btn.disabled = !x || !!x.parent;
      hn.node.hidden = !(x && x.parent);
      if (!x || !x.parent) return;
      hn.wait('wird geladen …');
      const j = await post('zw_addresses', { base: c.base, gkz: c.gkz, parent: x.id });
      if (my === seq) hn.set(j.ok ? j.items : []);
    });
    const f = addressForm(c, c.base, [st, hn]);
    hn.node.hidden = true;
    st.wait('wird geladen …');
    post('zw_addresses', { base: c.base, gkz: c.gkz }).then((j) => st.set(j.ok ? j.items : []));
    f.btn.addEventListener('click', () => {
      const s = st.item, n = s && s.parent ? hn.item : null;
      if (!s || (s.parent && !n)) { toast('Bitte Straße und Hausnummer wählen', true); return; }
      useSource({ type: 'zerowaste', base: c.base, address_id: (n || s).id, gkz: c.gkz, label: s.name + (n ? ' ' + n.name : '') }, f.btn, where);
    });
    return f.box;
  }

  // waste types of an address, one select each (rhythm or zone, "nicht anzeigen"); chosen: saved { slug: title }
  function showTypes(out, types, chosen) {
    const day = (d) => (d ? 'ab ' + d.split('-').reverse().join('.') : 'keine Termine');
    if (types.some((t) => t.options.length > 1)) out.appendChild(el('<div class="ak-msg ak-warn">Hier gibt es mehrere Abholrhythmen oder Zonen. Bitte die eigene Auswahl treffen, im Zweifel bei der Gemeinde nachfragen.</div>'));
    if (types.length > 4) out.appendChild(el('<p class="ak-sub">Was für den eigenen Haushalt nicht zutrifft, auf „nicht anzeigen“ stellen.</p>'));
    const row = el('<div class="ak-row"></div>');
    types.forEach((t) => {
      const l = el('<label>' + esc(t.name) + ' <select data-role="none"></select></label>'), x = l.querySelector('select');
      x.dataset.slug = t.slug;
      t.options.forEach((o) => x.add(new Option(o.title + ' (' + day(o.next) + ')', o.title)));
      x.add(new Option('nicht anzeigen', 'none'));
      x.value = (chosen || {})[t.slug] || t.default;
      if (x.selectedIndex < 0) x.value = t.default;
      row.appendChild(l);
    });
    out.appendChild(row);
  }
  function chosenTypes(out) {
    const r = {};
    out.querySelectorAll('select').forEach((x) => { r[x.dataset.slug] = x.value; });
    return r;
  }

  // other waste associations: the server says which field comes next
  function verbandForm(c, where) {
    const saved = savedSource(where);
    const cur = saved.type === 'verband' && saved.provider === c.provider && saved.gkz === c.gkz ? saved : {};
    const f = addressForm(c, 'Abfallverband', []);
    const fields = f.box.querySelector('.fields');
    const chain = [];                                   // [{ label, value, node }]
    let seq = 0;
    const source = () => ({ type: 'verband', provider: c.provider, gkz: c.gkz, path: Object.fromEntries(chain.filter((x) => x.value).map((x) => [x.label, x.value])) });
    const next = async () => {
      const my = ++seq;
      f.btn.disabled = true;
      f.extra.innerHTML = '<p class="ak-sub">wird geladen …</p>';
      const j = await post('vb_step', { source: JSON.stringify(source()) });
      if (my !== seq) return;
      f.extra.innerHTML = '';
      if (!j.ok) { f.extra.appendChild(el('<div class="ak-msg ak-err">' + esc(j.error || 'Keine Antwort') + '</div>')); return; }
      if (j.types) {
        showTypes(f.extra, j.types, chain.every((x) => (cur.path || {})[x.label] === x.value) ? cur.intervals : null);
        f.btn.disabled = false;
        return;
      }
      const pos = chain.length, item = { label: j.field.label, value: '' };
      const field = combo(j.field.label, (x) => {
        chain.splice(pos + 1).forEach((y) => y.node.remove());      // later answers belong to the old choice
        item.value = x ? x.name : '';
        if (x) next(); else { seq++; f.btn.disabled = true; f.extra.innerHTML = ''; }
      });
      item.node = field.node;
      chain.push(item);
      fields.appendChild(field.node);
      field.set(j.field.names.map((n) => ({ name: n })), (cur.path || {})[j.field.label] || j.field.suggest);
    };
    f.btn.addEventListener('click', () => useSource(Object.assign(source(), { intervals: chosenTypes(f.extra) }), f.btn, where));
    next();
    return f.box;
  }

  // OÖ Umweltverbände: street -> house number -> rhythm per waste type
  function ooeuvForm(c, where) {
    const saved = savedSource(where);
    const cur = saved.type === 'ooeuv' && saved.gkz === c.gkz ? saved : {};
    let seq = 0;
    const clear = () => { f.btn.disabled = true; f.extra.innerHTML = ''; };
    const source = (s, n) => ({ type: 'ooeuv', gkz: c.gkz, street: s.name, street_id: s.id, house: n.name, house_id: n.id });
    const hn = combo('Hausnummer', async (n) => {
      const my = ++seq, s = st.item;
      clear();
      if (!s || !n) return;
      f.extra.innerHTML = '<p class="ak-sub">Termine werden geladen …</p>';
      const j = await post('uv_calendar', { source: JSON.stringify(source(s, n)) });
      if (my !== seq) return;
      f.extra.innerHTML = '';
      if (!j.ok) { f.extra.appendChild(el('<div class="ak-msg ak-err">' + esc(j.error || 'Keine Antwort') + '</div>')); return; }
      showTypes(f.extra, j.types, cur.street === s.name && cur.house === n.name ? cur.intervals : null);
      f.btn.disabled = false;
    });
    const st = combo('Straße / Ortschaft', async (s) => {
      const my = ++seq;
      clear();
      hn.wait(s ? 'wird geladen …' : 'zuerst die Straße');
      if (!s) return;
      const j = await post('uv_addresses', { gkz: c.gkz, street: s.id });
      if (my === seq) hn.set(j.ok ? j.items : [], cur.street === s.name ? cur.house : '');
    });
    const f = addressForm(c, 'ooe-umweltverbaende.at', [st, hn]);
    hn.wait('zuerst die Straße');
    st.wait('wird geladen …');
    post('uv_addresses', { gkz: c.gkz }).then((j) => st.set(j.ok ? j.items : [], cur.street));
    f.btn.addEventListener('click', () => {
      const s = st.item, n = hn.item, intervals = chosenTypes(f.extra);
      if (!s || !n) return;
      useSource(Object.assign(source(s, n), { intervals, label: s.name + ' ' + n.name }), f.btn, where);
    });
    return f.box;
  }

  function simpleCand(title, sub, src, loc) {
    const box = el('<div class="ak-cand"><div class="ak-row" style="align-items:center"><div style="flex:1"><strong>' + esc(title) + '</strong> <span class="ak-sub">' + esc(sub) + '</span></div>'
      + '<button type="button" data-role="none" class="ak-btn ak-primary">Übernehmen</button></div></div>');
    box.querySelector('button').addEventListener('click', (ev) => useSource(src, ev.target, loc));
    return box;
  }

  // all sources of a search result: [{ title, type, node() }]
  function sourceList(j, where) {
    const list = (j.candidates || []).map((c) => {
      if (c.kind === 'muellabfrage') return { title: c.label, type: 'gem2go', node: () => muellabfrageForm(c, where) };
      if (c.kind === 'ooeuv') return { title: c.label, type: 'ooeuv', node: () => ooeuvForm(c, where) };
      if (c.kind === 'verband') return { title: c.label, type: 'verband', node: () => verbandForm(c, where) };
      if (c.kind === 'zerowaste') return { title: c.label, type: 'zerowaste', node: () => zerowasteForm(c, where) };
      if (c.kind === 'terminliste') return { title: c.label, type: 'gem2go', node: () => simpleCand(c.label, c.page_url, { type: 'gem2go', kind: 'terminliste', page_url: c.page_url, menuonr: c.menuonr, typids: c.typids, label: 'Abfuhrtermine der Gemeinde' }, where) };
      if (c.kind === 'ical') return { title: 'iCal-Kalender', type: 'ical', node: () => simpleCand('iCal-Kalender (' + c.count + ' Termine)', c.url, { type: 'ical', url: c.url, label: 'iCal-Kalender' }, where) };
      return null;
    }).filter(Boolean);
    (j.ical || []).forEach((i) => list.push({ title: 'Kalender-Link: ' + (i.label || 'iCal'), type: 'ical',
      node: () => simpleCand('Kalender-Link: ' + (i.label || 'iCal'), i.url, { type: 'ical', url: i.url, label: i.label || 'iCal-Kalender' }, where) }));
    return list;
  }

  function renderCandidates(out, j, where, pickOne) {
    out.innerHTML = '';
    if (j.hint) out.appendChild(el('<div class="ak-msg">' + esc(j.hint) + '</div>'));
    const list = sourceList(j, where);
    if (pickOne && list.length > 1) {                 // address panel: one source at a time
      const l = el('<label>Quelle <select data-role="none"></select></label>'), sel = l.querySelector('select'), slot = el('<div></div>');
      list.forEach((x, i) => sel.add(new Option(x.title, i)));
      const was = list.findIndex((x) => x.type === savedSource(where).type);
      sel.value = String(was < 0 ? 0 : was);
      const show = () => { slot.innerHTML = ''; slot.appendChild(list[+sel.value].node()); };
      sel.addEventListener('change', show);
      out.appendChild(l);
      out.appendChild(slot);
      show();
    } else list.forEach((x) => out.appendChild(x.node()));
    (j.errors || []).filter((x) => /verb[aä]nd|umwelt|^GV|^GAU|Salzburg|Innsbruck/i.test(x)).forEach((x) => out.appendChild(el('<div class="ak-msg ak-err">' + esc(x) + '</div>')));
    if (!(j.candidates || []).length && !(j.ical || []).length) {
      let html = '<div class="ak-msg">Auf der Website der Gemeinde' + (j.website ? ' (<a href="' + esc(j.website) + '" target="_blank" rel="noopener">' + esc(j.website) + '</a>)' : '')
        + ' wurde keine automatisch lesbare Terminliste gefunden. Bitte dort nach einem Kalender zum Abonnieren („iCal“, „webcal“, „Kalender-Abo“) suchen und die Adresse unter „Ort &amp; Quelle“ bei „Adresse selbst eingeben“ einfügen.';
      if ((j.pages || []).length) html += '<br>Abfallseiten der Gemeinde: ' + j.pages.map((p) => '<a href="' + esc(p.url) + '" target="_blank" rel="noopener">' + esc(p.label || p.url) + '</a>').join(' · ');
      out.appendChild(el(html + '</div>'));
    }
  }

  // overview: address panel per place
  document.querySelectorAll('.ak-addr').forEach((box) => {
    const loc = box.dataset.loc, form = box.querySelector('.ak-addr-form'), out = box.querySelector('.ak-addr-src');
    const g = box.querySelector('.g'), res = box.querySelector('.ak-results'), open = box.querySelector('[data-act=open]');
    let seq = 0, tm = null;
    const load = async (gkz) => {
      const my = ++seq;
      out.innerHTML = '<p class="ak-sub">Quellen werden gesucht …</p>';
      const j = await post('detect', loc === 'zuhause' ? { gkz } : { loc });
      if (my !== seq) return;
      out.innerHTML = '';
      if (j.ok) renderCandidates(out, j, { loc, gkz: loc === 'zuhause' ? gkz : '' }, true);
    };
    if (open) open.addEventListener('click', () => {
      form.hidden = false;
      open.hidden = true;
      if (box.dataset.gkz) load(box.dataset.gkz);
    });
    else if (box.dataset.gkz) load(box.dataset.gkz);
    if (g) g.addEventListener('focus', () => g.select());
    if (g) g.addEventListener('input', () => {
      clearTimeout(tm);
      seq++;                                           // a running search belongs to the old place
      out.innerHTML = '';
      tm = setTimeout(async () => {
        const q = g.value.trim(), my = ++seq;
        res.innerHTML = '';
        if (q.length < 2) return;
        const j = await post('gemeinde_search', { q });
        if (my !== seq || !j.ok) return;
        if (!j.results.length) res.innerHTML = '<p class="ak-sub">Keine Gemeinde gefunden.</p>';
        j.results.slice(0, 8).forEach((x) => {
          const b = el('<button type="button" class="ak-result" data-role="none"><strong>' + esc(x.name) + '</strong> <span class="ak-sub">' + esc(x.plz.slice(0, 3).join(', ')) + ' · ' + esc(x.state) + '</span></button>');
          b.addEventListener('click', () => { g.value = x.name; res.innerHTML = ''; load(x.gkz); });
          res.appendChild(b);
        });
      }, 300);
    });
  });

  const dt = $('ak-detect');
  if (dt) dt.addEventListener('click', async () => {
    const out = $('ak-detect-out');
    out.innerHTML = '<p class="ak-sub">Suche auf der Website der Gemeinde und beim Umweltverband … (bis zu einer halben Minute)</p>';
    const j = await post('detect', {}, dt);
    if (!j.ok) { out.innerHTML = ''; return; }
    renderCandidates(out, j);
  });
  const pr = $('ak-probe');
  if (pr) pr.addEventListener('click', async () => {
    const out = $('ak-probe-out');
    const j = await post('probe_url', { url: $('ak-probe-url').value.trim() }, pr);
    if (!j.ok) { out.innerHTML = ''; return; }
    if (j.kind === 'links') renderCandidates(out, { candidates: [], ical: j.ical });
    else renderCandidates(out, { candidates: [j], ical: [] });
  });

  // centre of the radius search
  const cg = $('ak-center-gem');
  if (cg) cg.addEventListener('click', async () => {
    const j = await post('set_center', { mode: 'gemeinde' }, cg);
    if (j.ok) { toast('Mittelpunkt: ' + j.center.label + ' – Suche läuft im Hintergrund'); reload(); }
  });
  const gb = $('ak-geo');
  if (gb) gb.addEventListener('click', async () => {
    const out = $('ak-geo-out');
    const j = await post('geocode', { q: $('ak-geo-q').value.trim() }, gb);
    if (!j.ok) return;
    out.innerHTML = j.results.length ? '' : '<p class="ak-sub">Nichts gefunden.</p>';
    j.results.forEach((r) => {
      const b = el('<button type="button" class="ak-result" data-role="none">' + esc(r.label) + (r.warn ? ' <span class="ak-warn">⚠ ' + esc(r.warn) + '</span>' : '') + (r.gemeinde && r.match !== 'centre' ? ' <span class="ak-sub">Gemeinde ' + esc(r.gemeinde) + '</span>' : '') + '</button>');
      b.addEventListener('click', async () => {
        const k = await post('set_center', { mode: 'address', lat: r.lat, lon: r.lon, label: r.label }, b);
        if (k.ok) { toast('Mittelpunkt gesetzt – Suche läuft im Hintergrund'); reload(); }
      });
      out.appendChild(b);
    });
  });
  const cm = $('ak-center-manual');
  if (cm) cm.addEventListener('click', async () => {
    const lat = $('ak-lat').value.trim().replace(',', '.'), lon = $('ak-lon').value.trim().replace(',', '.');
    const j = await post('set_center', { mode: 'manual', lat, lon, label: 'Koordinaten ' + lat + ', ' + lon }, cm);
    if (j.ok) { toast('Mittelpunkt gesetzt'); reload(); }
  });

  // ?tab=place&loc=<id>: scroll to that location (no #anchor: jQuery Mobile would intercept it)
  const wantLoc = new URLSearchParams(location.search).get('loc');
  if (wantLoc && /^[a-z0-9_]{1,30}$/.test(wantLoc)) {
    const lb = $('loc-' + wantLoc) || (wantLoc === 'zuhause' ? $('ak-home') : null);
    if (lb) setTimeout(() => { lb.scrollIntoView({ behavior: 'smooth', block: 'start' }); lb.classList.add('ak-flash'); }, 300);
  }

  // home name/radius
  const hs = $('ak-home-save');
  if (hs) hs.addEventListener('click', async () => {
    const box = $('ak-home');
    const j = await post('set_location', { id: 'zuhause', name: box.querySelector('[name=name]').value.trim(), km: box.querySelector('[name=km]').value }, hs);
    if (j.ok) { toast('Gespeichert – Suche läuft im Hintergrund'); reload(); }
  });

  // further locations (work, school ...): add, change, delete
  document.querySelectorAll('.ak-loc-item').forEach((box) => {
    const q = (n) => box.querySelector('[name=' + n + ']');
    // postcode or place -> municipality centre (bundled list, no internet request)
    const plz = q('plz');
    if (plz) {
      let tm = null, seq = 0;
      plz.addEventListener('input', () => {
        clearTimeout(tm);
        tm = setTimeout(async () => {
          const text = plz.value.trim();
          const out = box.querySelector('.plz-out');
          if (text.length < 2) { out.innerHTML = ''; return; }
          const my = ++seq;
          const j = await post('gemeinde_search', { q: text });
          if (my !== seq || !j.ok) return;
          const hits = j.results.filter((g) => g.lat !== null && g.lon !== null);
          out.innerHTML = hits.length ? '' : '<p class="ak-sub">Keine Gemeinde gefunden.</p>';
          hits.slice(0, 8).forEach((g) => {
            const code = /^\d{4}$/.test(text) && g.plz.includes(text) ? text : g.plz[0];
            const b = el('<button type="button" class="ak-result" data-role="none"><strong>' + esc(code + ' ' + g.name) + '</strong> <span class="ak-sub">'
              + esc(g.state) + (g.magistrat ? ', Magistrat' : '') + '</span></button>');
            b.addEventListener('click', () => {
              q('lat').value = g.lat;
              q('lon').value = g.lon;
              box.dataset.label = code + ' ' + g.name;
              box.dataset.gkz = g.gkz;
              out.innerHTML = '';
              plz.value = code + ' ' + g.name;
              const sel = box.querySelector('.sel') || box.querySelector('.lbl');
              if (sel) sel.textContent = (box.classList.contains('ak-loc-new') ? 'Gewählt: ' : '') + box.dataset.label + ' (Ortsmitte)';
              if (!q('name').value.trim()) q('name').focus();
            });
            out.appendChild(b);
          });
        }, 300);
      });
    }
    const geo = box.querySelector('[data-act=geo]');
    if (geo) geo.addEventListener('click', async () => {
      const out = box.querySelector('.geo-out');
      const j = await post('geocode', { q: q('q').value.trim() }, geo);
      if (!j.ok) return;
      out.innerHTML = j.results.length ? '' : '<p class="ak-sub">Nichts gefunden.</p>';
      j.results.forEach((r) => {
        const b = el('<button type="button" class="ak-result" data-role="none">' + esc(r.label) + (r.warn ? ' <span class="ak-warn">⚠ ' + esc(r.warn) + '</span>' : '') + (r.gemeinde && r.match !== 'centre' ? ' <span class="ak-sub">Gemeinde ' + esc(r.gemeinde) + '</span>' : '') + '</button>');
        b.addEventListener('click', () => {
          q('lat').value = r.lat;
          q('lon').value = r.lon;
          box.dataset.label = r.label;
          box.dataset.gkz = r.gkz || '';
          out.innerHTML = '';
          const sel = box.querySelector('.sel') || box.querySelector('.lbl');
          if (sel) sel.textContent = (box.classList.contains('ak-loc-new') ? 'Gewählt: ' : '') + box.dataset.label;
          if (!q('name').value.trim()) q('name').focus();
        });
        out.appendChild(b);
      });
    });
    box.querySelector('[data-act=save]').addEventListener('click', async (ev) => {
      const lat = q('lat').value.trim(), lon = q('lon').value.trim();
      if (!lat || !lon) { toast('Bitte zuerst den Ort über die Adresssuche oder mit Koordinaten festlegen', true); return; }
      const j = await post('set_location', { id: box.dataset.id || '', name: q('name').value.trim(), km: q('km').value, lat, lon, gkz: box.dataset.gkz || '',
                                             label: box.dataset.label || ('Koordinaten ' + lat + ', ' + lon) }, ev.target);
      if (j.ok) { toast('Standort gespeichert – Suche läuft im Hintergrund'); reload(); }
    });
    // pickup source of this location
    const det = box.querySelector('[data-act=detect]');
    if (det) det.addEventListener('click', async () => {
      const out = box.querySelector('.detect-out');
      out.innerHTML = '<p class="ak-sub">Suche auf der Website der Gemeinde und beim Umweltverband … (bis zu einer halben Minute)</p>';
      const j = await post('detect', { loc: box.dataset.id }, det);
      if (!j.ok) { out.innerHTML = ''; return; }
      renderCandidates(out, j, box.dataset.id);
    });
    const prb = box.querySelector('[data-act=probe]');
    if (prb) prb.addEventListener('click', async () => {
      const out = box.querySelector('.detect-out');
      const j = await post('probe_url', { url: q('probe').value.trim() }, prb);
      if (!j.ok) { out.innerHTML = ''; return; }
      renderCandidates(out, j.kind === 'links' ? { candidates: [], ical: j.ical } : { candidates: [j], ical: [] }, box.dataset.id);
    });
    const del = box.querySelector('[data-act=delete]');
    if (del) del.addEventListener('click', async () => {
      if (!confirm('Standort „' + q('name').value + '“ löschen?')) return;
      const j = await post('delete_location', { id: box.dataset.id }, del);
      if (j.ok) { toast('Standort gelöscht'); reload(); }
    });
  });

  // ---- calendar by e-mail
  const ms = $('ak-mail-send');
  if (ms) ms.addEventListener('click', async () => {
    const to = $('ak-mail-to').value.trim();
    if (!to) { toast('Bitte einen Empfänger eingeben', true); return; }
    const j = await post('mail_send', { to }, ms);
    if (j.ok) toast('Kalender ' + j.info);
  });
  const mf = $('ak-mail');
  if (mf) {
    const data = () => ({ to: mf.to.value.trim(), auto: mf.auto.value, reminder: mf.reminder.checked ? '1' : '0' });
    $('ak-mail-save').addEventListener('click', async (ev) => {
      const j = await post('mail_settings', data(), ev.target);
      if (j.ok) toast('Gespeichert');
    });
    $('ak-mail-now').addEventListener('click', async (ev) => {
      const s = await post('mail_settings', data());
      if (!s.ok) return;
      const j = await post('mail_send', { to: mf.to.value.trim() }, ev.target);
      if (j.ok) { toast('Kalender ' + j.info); reload(); }
    });
  }

  // radius + background search status
  const rs = $('ak-radius-save');
  if (rs) rs.addEventListener('click', async () => {
    const f = $('ak-radius');
    const j = await post('set_radius', { km: f.km.value, osm: f.osm.checked ? '1' : '0' }, rs);
    if (j.ok) { toast('Gespeichert – Suche läuft'); pollSearch(true); }
  });
  function pollSearch(started) {
    const st = $('ak-search-state');
    if (!st) return;
    let n = 0;
    const tick = async () => {
      const j = await post('search_status', {});
      if (!j.ok) return;
      if (j.running || (started && n < 2)) {
        st.textContent = 'Suche läuft … (OpenStreetMap ist manchmal langsam, das kann einige Minuten dauern)';
        n++;
        setTimeout(tick, 4000);
      } else {
        st.textContent = 'Suche fertig: ' + j.count + ' Anlagen' + (j.errors.length ? ' – unvollständig: ' + j.errors.join('; ') : '');
        reload();
      }
    };
    tick();
  }
  const ss0 = $('ak-search-state');
  if (ss0 && ss0.dataset.running === '1') pollSearch(false);

  // ---- Outlook / calendar export
  const ol = $('ak-outlook');
  if (ol) {
    const form = ol.querySelector('form');
    const base = $('ak-ics-url').value.split('?')[0] + '?format=ics';
    const update = () => {
      const all = [...form.querySelectorAll('[name=art]')];
      const sel = all.filter((c) => c.checked).map((c) => c.value);
      let q = '';
      if (form.ort && form.ort.value !== 'zuhause') q += '&ort=' + encodeURIComponent(form.ort.value);
      if (sel.length && sel.length < all.length) q += '&arten=' + encodeURIComponent(sel.join(','));
      const er = form.erinnerung.value;
      if (er !== String(form.erinnerung.dataset.def)) q += '&erinnerung=' + er;
      $('ak-ics-url').value = base + q;
      $('ak-ics-download').href = base + q + '&download=1';
      $('ak-ics-webcal').href = (base + q).replace(/^https?:\/\//, 'webcal://');
    };
    form.erinnerung.dataset.def = form.erinnerung.value;
    form.addEventListener('change', update);
    update();
    $('ak-ics-copy').addEventListener('click', async () => {
      if (await copyText($('ak-ics-url'))) toast('Kalenderadresse kopiert');
      else toast('Kopieren nicht möglich – Adresse ist markiert, bitte mit Strg+C kopieren', true);
    });
  }

  // ---- opening hours
  document.querySelectorAll('.ak-facform').forEach((f) => {
    const auto = f.querySelector('[name=auto]');
    if (auto) auto.addEventListener('change', () => { f.querySelector('[name=hours]').disabled = auto.checked; });
    f.querySelectorAll('[data-act]').forEach((b) => b.addEventListener('click', async () => {
      const act = b.dataset.act;
      if (act === 'reset_facility' && !confirm('Eigene Änderungen verwerfen und Standardwerte verwenden?')) return;
      const j = await post(act, {
        id: f.dataset.id,
        enabled: f.querySelector('[name=enabled]').checked ? '1' : '0',
        auto: auto && auto.checked ? '1' : '0',
        hours: f.querySelector('[name=hours]').value,
        info: f.querySelector('[name=info]').value,
        url: act === 'save_facility' ? f.querySelector('[name=url]').value.trim() : '',
      }, b);
      if (j.ok) { toast('Gespeichert'); reload(); }
    }));
  });

  // ---- UDP: port check while typing, warning on duplicate ports
  const uf = $('ak-udp');
  if (uf) {
    const data = () => ({
      udp_enabled: uf.udp_enabled.checked ? '1' : '0', udp_ms: uf.udp_ms.value, udp_ip: uf.udp_ip.value.trim(),
      udp_port: uf.udp_port.value.trim(), udp_prefix: uf.udp_prefix.value.trim(),
    });
    let last = null;
    let seq = 0;
    function render(j) {
      const box = $('ak-udp-check');
      if (!j || !j.ok) { box.innerHTML = ''; return; }
      let html = '';
      if (!j.port) html = '<div class="ak-msg">Noch kein Port gewählt – Vorschlag: <b>' + esc(j.suggest) + '</b></div>';
      else if (j.conflicts.length) {
        html = '<div class="ak-msg ak-err"><b>⚠ Port ' + esc(j.port) + ' wird bereits verwendet</b>' + (j.ip ? ' (Miniserver ' + esc(j.ip) + ')' : '') + ':<ul>'
          + j.conflicts.map((c) => '<li>' + esc(c.source) + ': ' + esc(c.what) + (c.ms ? ' → ' + esc(c.ms) : '') + '</li>').join('')
          + '</ul>Zwei Absender auf demselben Port eines Miniservers vermischen ihre Werte. Freier Port: <b>' + esc(j.suggest) + '</b></div>';
      } else {
        html = '<div class="ak-msg ak-ok">✓ Port ' + esc(j.port) + ' ist nach allem, was auf diesem LoxBerry bekannt ist, frei'
          + (j.ip ? ' (Ziel ' + esc(j.ip) + ')' : (j.host ? ' – Adresse „' + esc(j.host) + '“ nicht auflösbar' : '')) + '.'
          + (j.loxone_input.length ? ' Im Loxone-Projekt gibt es dafür bereits: ' + esc(j.loxone_input.map((k) => k.what).join(', ')) + '.' : '')
          + '</div>';
      }
      box.innerHTML = html;
      $('ak-udp-known').innerHTML = j.known.length ? '<table class="ak-table"><tr><th>Port</th><th>Von</th><th>Wofür</th><th>Ziel</th></tr>'
        + j.known.map((k) => '<tr' + (j.port && k.port === j.port ? ' class="ak-hit"' : '') + '><td>' + esc(k.port) + '</td><td>' + esc(k.source) + '</td><td>' + esc(k.what)
          + '</td><td>' + (k.side === 'loxberry' ? 'LoxBerry' : k.side === 'ref' ? 'nur Verweis' : esc(k.ms || 'Miniserver')) + '</td></tr>').join('') + '</table>'
        + '<p>Quellen: Loxone-Standardports, MQTT-Gateway, Shelly Manager (inkl. eingelesenem Loxone-Projekt), Stellantis und die Config-Dateien aller anderen Plugins (Schlüssel mit „udp“ und „port“). '
        + 'Was ein Plugin nicht in seiner Config speichert oder direkt in Loxone eingestellt ist, kann hier nicht erkannt werden. „nur Verweis“: das Plugin nennt nur den Port des MQTT-Gateways (z. B. für eine Loxone-Vorlage) und sendet nicht selbst.</p>' : 'keine';
    }
    async function check() {
      const my = ++seq;
      const j = await post('udp_check', data());
      if (my !== seq) return;          // a newer check is running
      last = j;
      render(j);
    }
    let tm = null;
    const later = () => { clearTimeout(tm); tm = setTimeout(check, 400); };
    ['udp_port', 'udp_ip'].forEach((n) => uf[n].addEventListener('input', later));
    uf.udp_ms.addEventListener('change', () => { $('ak-udp-ip-wrap').hidden = uf.udp_ms.value !== '__ip'; check(); });
    check();

    $('ak-udp-suggest').addEventListener('click', () => {
      if (last && last.suggest) { uf.udp_port.value = last.suggest; check(); }
    });
    $('ak-udp-save').addEventListener('click', async () => {
      const b = $('ak-udp-save');
      await check();
      if (uf.udp_enabled.checked && last && last.conflicts && last.conflicts.length
          && !confirm('Port ' + last.port + ' wird bereits verwendet von:\n- ' + last.conflicts.map((c) => c.source + ': ' + c.what).join('\n- ')
                      + '\n\nTrotzdem speichern?')) return;
      const j = await post('save_udp', data(), b);
      if (j.ok) toast(uf.udp_enabled.checked ? 'Gespeichert – ' + j.info + ' an ' + j.target : 'Gespeichert (UDP aus)');
    });
    $('ak-udp-test').addEventListener('click', async () => {
      const b = $('ak-udp-test');
      const j = await post('udp_test', {}, b);
      if (j.ok) toast(j.info + ' an ' + j.target + (j.conflicts && j.conflicts.length ? ' – Achtung: Port doppelt belegt!' : ''), j.conflicts && j.conflicts.length);
    });
  }

  // ---- loxone / mqtt
  const mt = $('ak-mqtt-test');
  if (mt) mt.addEventListener('click', async () => {
    const j = await post('mqtt_test', {}, mt);
    if (j.ok) toast('MQTT ok (' + j.broker + ')');
  });

  // ---- MQTT gateway: way into the Miniserver, what is subscribed (synced with the gateway in both directions), Loxone names
  function copyStr(s) {
    const ta = document.createElement('textarea');
    ta.value = s;
    ta.setAttribute('readonly', '');
    ta.style.position = 'fixed'; ta.style.left = '-9999px';
    document.body.appendChild(ta);
    return copyText(ta).then((ok) => { ta.remove(); return ok; });
  }
  const mqBox = $('ak-mq-body');
  if (mqBox) {
    const store = (k, v) => { try { if (v === undefined) return localStorage.getItem(k) || ''; localStorage.setItem(k, v); } catch (e) { /* private mode */ } return ''; };
    let ST = null, SEL = null, OPEN = {}, STAMP = '', FULL = 0, busy = false;
    const found = () => (ST && store('ak_mqwayman') !== '1' && (ST.gateway.use === 'udp' || ST.gateway.use === 'http') ? ST.gateway.use : '');
    const way = () => found() || (store('ak_mqway') === 'http' ? 'http' : 'udp');
    const card = (on, act, val, title, text) => '<button type="button" data-role="none" class="ak-mqo' + (on ? ' on' : '') + '" aria-pressed="' + on + '" data-act="' + act + '" data-v="' + val + '"><b>' + (on ? '● ' : '○ ') + title + '</b><small>' + text + '</small></button>';
    const isSub = (r) => SEL.mode === 'all' || SEL.keys.has(r.k);
    const fmt = (v) => (v === null || v === undefined || v === '' ? '–' : String(v));
    function fresh() {
      SEL = { mode: ST.subs.mode === 'pick' ? 'pick' : 'all', keys: new Set(ST.subs.keys || []), dirty: !ST.subs.mode };
      if (!ST.subs.mode && ST.topics.length) {         // entered in the gateway by hand before: start from that
        const all = ST.topics.includes(ST.base + '/#');
        SEL.mode = all ? 'all' : 'pick';
        if (!all) ST.rows.forEach((r) => { if (ST.topics.includes(r.topic)) SEL.keys.add(r.k); });
      }
    }
    function target(r) { return way() === 'http' ? r.http : r.udp; }
    function rowHtml(r) {
      const t = target(r), on = isSub(r);
      return '<div class="ak-mqv"><label class="ak-check"><input type="checkbox" data-role="none" data-act="val" data-k="' + esc(r.k) + '"' + (on ? ' checked' : '') + (SEL.mode === 'all' ? ' disabled' : '') + '> '
        + esc(r.label) + ' <small class="ak-sub">' + esc(fmt(r.v)) + '</small></label>'
        + (r.text && way() === 'udp' ? '<span class="ak-chip-s">Text – nur über HTTP</span>' : '')
        + (t ? '<button type="button" data-role="none" class="ak-btn ak-mqcp" data-act="copy" data-s="' + esc(t) + '" title="' + esc((way() === 'http' ? 'Name des virtuellen Eingangs kopieren: ' : 'Befehlserkennung kopieren: ') + t) + '">📋</button>' : '')
        + '</div>';
    }
    function listHtml() {
      return ST.groups.map((g) => {
        const rows = ST.rows.filter((r) => r.grp === g.id);
        if (!rows.length) return '';
        const have = rows.filter(isSub).length, open = OPEN[g.id];
        const parts = [['abfuhr', 'Abfuhrtermine'], ['anlagen', 'ASZ und Kompostieranlagen']].map((p) => {
          const l = rows.filter((r) => r.part === p[0]);
          if (!l.length) return '';
          const h = l.filter(isSub).length;
          return '<div class="ak-mqpart"><label class="ak-check"><input type="checkbox" data-role="none" data-act="part" data-g="' + esc(g.id) + '" data-p="' + p[0] + '"'
            + (h === l.length ? ' checked' : '') + (h > 0 && h < l.length ? ' data-ind="1"' : '') + (SEL.mode === 'all' ? ' disabled' : '') + '> <b>' + p[1] + '</b> <small class="ak-sub">' + h + ' von ' + l.length + '</small></label>'
            + l.map(rowHtml).join('') + '</div>';
        }).join('');
        return '<div class="ak-mqgrp"><div class="ak-row" style="align-items:center"><label class="ak-check" style="flex:1 1 auto"><input type="checkbox" data-role="none" data-act="grp" data-g="' + esc(g.id) + '"'
          + (have === rows.length ? ' checked' : '') + (have > 0 && have < rows.length ? ' data-ind="1"' : '') + (SEL.mode === 'all' ? ' disabled' : '') + '> <b>' + esc(g.name) + '</b> <small class="ak-sub">' + have + ' von ' + rows.length + ' Werten</small></label>'
          + '<button type="button" data-role="none" class="ak-btn" style="padding:3px 10px" data-act="open" data-g="' + esc(g.id) + '">' + (open ? 'Schließen' : (SEL.mode === 'all' ? 'Werte zeigen' : 'Einzeln wählen')) + '</button></div>'
          + (open ? parts : '') + '</div>';
      }).join('');
    }
    function count() { return SEL.mode === 'all' ? ST.rows.length : ST.rows.filter((r) => SEL.keys.has(r.k)).length; }
    function render() {
      if (!ST) return;
      const w = way(), f = found(), n = count(), gw = ST.gateway, link = '<a class="ak-btn" data-role="none" data-ajax="false" href="/admin/system/mqtt-gateway.cgi?form=subscriptions" target="_blank" style="padding:3px 10px">Abonnements im Gateway öffnen</a>';
      let h = '<h3>A. Wie kommen die Werte in den Miniserver?</h3>';
      h += f ? '<p><span class="ak-chip-ok">✓ ' + f.toUpperCase() + '</span> <span class="ak-sub">so ist dein MQTT-Gateway eingestellt.</span> <button type="button" data-role="none" class="ak-btn" style="padding:3px 10px" data-act="wayman">Selbst wählen</button></p>'
        : '<div class="ak-mqos">' + card(w === 'http', 'way', 'http', 'HTTP', 'Für jeden Wert ein virtueller Eingang mit festem Namen. Auch Texte (virtueller Texteingang).')
          + card(w === 'udp', 'way', 'udp', 'UDP', 'Alle Zahlenwerte über einen virtuellen UDP-Eingang (Port ' + gw.udpport + '). Mit Vorlage zum Importieren.') + '</div>'
          + '<p class="ak-sub">Nimm das, was im MQTT-Gateway des LoxBerry eingestellt ist.' + (gw.use === 'both' ? ' Bei dir ist beides eingeschaltet.' : '')
          + (store('ak_mqwayman') === '1' && /^(udp|http)$/.test(gw.use) ? ' <button type="button" data-role="none" class="ak-btn" style="padding:3px 10px" data-act="wayauto">Automatisch erkennen</button>' : '') + '</p>';
      h += '<h3>B. Was soll abonniert werden?</h3><p class="ak-sub">Nur abonnierte Werte kommen im Miniserver an.</p><div class="ak-mqos">'
        + card(SEL.mode === 'all', 'mode', 'all', 'Alles', 'Alle Werte aller Orte, auch später hinzugekommene (neue Orte, neue Abfallarten).')
        + card(SEL.mode === 'pick', 'mode', 'pick', 'Auswahl', 'Nur angehakte Orte und Werte. Entlastet den Miniserver.') + '</div>';
      if (SEL.mode === 'pick') {
        h += '<div class="ak-row" style="margin:8px 0;align-items:center"><span class="ak-sub">Schnellwahl:</span>'
          + '<button type="button" data-role="none" class="ak-btn" style="padding:3px 10px" data-act="quick" data-v="days">☑ Tage bis zur Abfuhr</button>'
          + '<button type="button" data-role="none" class="ak-btn" style="padding:3px 10px" data-act="quick" data-v="flags">☑ heute/morgen/Erinnerung</button>'
          + '<button type="button" data-role="none" class="ak-btn" style="padding:3px 10px" data-act="quick" data-v="open">☑ Anlagen geöffnet</button>'
          + '<button type="button" data-role="none" class="ak-btn" style="padding:3px 10px" data-act="quick" data-v="none">Nichts</button></div>';
      }
      h += '<p class="ak-sub" style="margin:4px 0">' + (w === 'http' ? 'Blau 📋 kopiert den Namen des virtuellen Eingangs.' : 'Blau 📋 kopiert die Befehlserkennung für den virtuellen UDP-Eingang.') + '</p>';
      h += '<div id="ak-mq-list">' + listHtml() + '</div>';
      const dirty = SEL.dirty;
      h += '<div class="ak-row" style="margin-top:12px;align-items:center"><button type="button" data-role="none" class="ak-btn' + (dirty ? ' ak-primary' : '') + '" data-act="save">'
        + (SEL.mode === 'pick' ? 'Abonnieren (' + n + ' Wert' + (n === 1 ? '' : 'e') + ')' : 'Alles abonnieren') + '</button>'
        + (dirty ? '<span class="ak-state err">Noch nicht übernommen</span>' : ST.active ? '<span class="ak-chip-ok">✓ Mit dem MQTT-Gateway V' + ST.ver + ' abgeglichen</span>' : '')
        + (ST.active ? '<button type="button" data-role="none" class="ak-btn" style="padding:3px 10px" data-act="sync">↻ Jetzt abgleichen</button>' : '') + '</div>';
      h += '<p class="ak-sub">' + (ST.error ? '<span class="ak-state err">' + esc(ST.error) + ' – bitte die Abonnements im Gateway von Hand eintragen.</span> '
        : 'Änderungen gelten in beide Richtungen: Was du hier abonnierst, steht auch im MQTT-Gateway. Was du dort hinzufügst oder löschst, wird hier übernommen. ')
        + (ST.ver === 2 ? 'Das Gateway V2 kennt keine Platzhalter, deshalb wird jeder Wert einzeln eingetragen. ' : '')
        + (SEL.mode === 'all' && w === 'http' ? 'Bei HTTP lieber „Auswahl“ nehmen: Werte ohne passenden virtuellen Eingang erzeugen Fehlermeldungen im Miniserver.' : '') + '</p>';
      if (ST.wide.length && SEL.mode === 'pick') h += '<div class="ak-msg ak-err">⚠ Im MQTT-Gateway ist von Hand <b>' + esc(ST.wide.join(', ')) + '</b> eingetragen. Dadurch kommt weiterhin alles an. Bitte dort löschen. ' + link + '</div>';
      if (ST.topics.length) {
        h += '<details><summary>Eingetragene Abonnements (' + ST.topics.length + ')</summary><div class="ak-row" style="margin:6px 0"><button type="button" data-role="none" class="ak-btn" style="padding:3px 10px" data-act="copyall" data-v="topics">Alle kopieren</button>' + link + '</div><pre class="ak-log" style="max-height:220px">' + esc(ST.topics.join('\n')) + '</pre></details>';
      }
      h += '<h3>C. In Loxone übernehmen</h3>';
      h += w === 'udp'
        ? '<p>Virtueller UDP-Eingang, Port <b>' + gw.udpport + '</b> (dorthin schickt das MQTT-Gateway). Die Vorlage enthält alle abonnierten Zahlenwerte, Befehlserkennung z. B. <code>' + esc((ST.rows.find((r) => !r.text) || { udp: 'MQTT:\\i' + ST.base + '/…=\\i\\v' }).udp) + '</code>.</p>'
          + '<div class="ak-row"><a class="ak-btn ak-primary" data-role="none" data-ajax="false" href="ajax.php?action=template_mqtt">⬇ Vorlage VIU_Abfallkalender_MQTT.xml</a></div>'
          + '<p class="ak-sub">Importieren: <b>Virtuelle Eingänge → Vordefinierte Geräte → Vorlage importieren</b>. Nach dem Abonnieren neuer Werte die Vorlage neu laden.</p>'
        : '<p>Für jeden abonnierten Wert einen <b>virtuellen Eingang</b> (Texte: <b>virtueller Texteingang</b>) mit genau diesem Namen anlegen. Dafür gibt es keine Vorlage.</p>'
          + '<div class="ak-row"><button type="button" data-role="none" class="ak-btn ak-primary" data-act="copyall" data-v="names">📋 Alle Namen kopieren (' + ST.rows.filter(isSub).length + ')</button></div>';
      mqBox.innerHTML = h;
      mqBox.querySelectorAll('[data-ind]').forEach((e) => { e.indeterminate = true; });
    }
    async function load(tell) {
      const j = await post('mqtt_subs', {});
      if (!j.ok) { if (!ST) mqBox.innerHTML = '<div class="ak-msg ak-err">' + esc(j.error || 'Fehler') + '</div>'; return; }
      const wasDirty = SEL && SEL.dirty;
      const keep = wasDirty ? { mode: SEL.mode, keys: new Set(SEL.keys) } : null;
      ST = j;
      fresh();
      if (keep) { SEL.mode = keep.mode; SEL.keys = keep.keys; SEL.dirty = true; }      // own unsaved changes stay
      FULL = Date.now();
      render();
      if (tell) toast(j.error || 'Abgeglichen', !!j.error);
    }
    function setKeys(list, on) {
      list.forEach((r) => { if (on) SEL.keys.add(r.k); else SEL.keys.delete(r.k); });
      SEL.dirty = true;
      render();
    }
    mqBox.addEventListener('click', async (e) => {
      const b = e.target.closest('button[data-act]');
      if (!b || busy) return;
      const a = b.dataset.act, v = b.dataset.v;
      if (a === 'way') { store('ak_mqway', v); render(); }
      else if (a === 'wayman') { store('ak_mqwayman', '1'); store('ak_mqway', found()); render(); }
      else if (a === 'wayauto') { store('ak_mqwayman', ''); render(); }
      else if (a === 'mode') {
        if (v === 'pick' && SEL.mode === 'all' && !SEL.keys.size) ST.rows.forEach((r) => SEL.keys.add(r.k));        // start from everything
        SEL.mode = v; SEL.dirty = true; render();
      } else if (a === 'open') { OPEN[b.dataset.g] = !OPEN[b.dataset.g]; render(); }
      else if (a === 'quick') {
        if (v === 'none') { SEL.keys.clear(); SEL.dirty = true; render(); return; }
        const re = { days: /(_tage|^naechste_tage)(_ort_[a-z0-9_]+)?$/, flags: /_(heute|morgen|erinnerung|erinnerung_gesamt)(_ort_[a-z0-9_]+)?$/, open: /_offen$/ }[v];
        setKeys(ST.rows.filter((r) => !r.text && re.test(r.k)), true);
      } else if (a === 'copy') {
        if (await copyStr(b.dataset.s)) { toast('Kopiert: ' + b.dataset.s); b.textContent = '✓'; setTimeout(() => { b.textContent = '📋'; }, 1500); }
        else toast('Kopieren nicht möglich: ' + b.dataset.s, true);
      } else if (a === 'copyall') {
        const s = v === 'topics' ? ST.topics.join('\n') : ST.rows.filter(isSub).map((r) => r.http).join('\n');
        if (await copyStr(s)) toast(v === 'topics' ? 'Abonnements kopiert' : 'Namen kopiert'); else toast('Kopieren nicht möglich', true);
      } else if (a === 'sync') { busy = true; await load(true); busy = false; }
      else if (a === 'save') {
        if (SEL.mode === 'pick' && !count()) { toast('Bitte mindestens einen Wert anhaken.', true); return; }
        busy = true;
        const j = await post('mqtt_subs_set', { mode: SEL.mode, keys: SEL.mode === 'pick' ? [...SEL.keys] : [] }, b);
        busy = false;
        if (!j.ok) return;
        ST = j; fresh(); SEL.dirty = false; render();
        toast(j.error ? j.error : j.topics.length + ' Abonnement' + (j.topics.length === 1 ? '' : 's') + ' im MQTT-Gateway V' + j.ver, !!j.error);
      }
    });
    mqBox.addEventListener('change', (e) => {
      const c = e.target;
      if (!c.dataset || !c.dataset.act || SEL.mode !== 'pick') return;
      if (c.dataset.act === 'val') setKeys(ST.rows.filter((r) => r.k === c.dataset.k), c.checked);
      else if (c.dataset.act === 'part') setKeys(ST.rows.filter((r) => r.grp === c.dataset.g && r.part === c.dataset.p), c.checked);
      else if (c.dataset.act === 'grp') setKeys(ST.rows.filter((r) => r.grp === c.dataset.g), c.checked);
    });
    load(false);
    setInterval(async () => {          // follow changes made in the gateway (cheap stamp, full compare at least every 5 minutes)
      if (document.hidden || busy || !ST || (SEL && SEL.dirty)) return;
      const s = await post('mqtt_stamp', {});
      if (!s.ok) return;
      const first = !STAMP, changed = s.stamp !== STAMP;
      STAMP = s.stamp;
      if (first || (!changed && Date.now() - FULL < 300000)) return;
      await load(false);
    }, 15000);
  }

  // ---- settings
  const ss = $('ak-save-settings');
  if (ss) ss.addEventListener('click', async () => {
    const f = $('ak-settings');
    const shown = [...f.querySelectorAll('[name=show]:checked')].map((c) => c.value);
    const j = await post('save_settings', {
      refresh_hours: f.refresh_hours.value, reminder_hour: f.reminder_hour.value, reminder_end_hour: f.reminder_end_hour.value,
      mqtt_enabled: f.mqtt_enabled.checked ? '1' : '0', topic: f.topic.value.trim(), loglevel: f.loglevel.value,
      hidden: AK_TYPES.filter((t) => !shown.includes(t)),
    }, ss);
    if (j.ok) toast('Gespeichert');
  });
  const lg = $('ak-log-btn');
  if (lg) lg.addEventListener('click', async () => {
    const j = await post('log', {}, lg);
    if (j.ok) { $('ak-log').textContent = j.log; $('ak-log').hidden = false; }
  });
})();
