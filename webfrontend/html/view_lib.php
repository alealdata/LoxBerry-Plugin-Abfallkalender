<?php
// Shared rendering of the overview (plugin page + public view page). Only to be included.
if (basename($_SERVER['SCRIPT_FILENAME']) === basename(__FILE__)) { http_response_code(404); exit; }

function akv_h($s) {
    return htmlspecialchars((string)$s, ENT_QUOTES, 'UTF-8');
}
function akv_json($path) {
    for ($i = 0; $i < 5; $i++) {
        $raw = @file_get_contents($path);
        if ($raw === false) return array();
        $d = json_decode($raw, true);
        if (is_array($d)) return $d;
        usleep(100000);
    }
    return array();
}
function akv_slug($s) {
    $s = mb_strtolower(trim($s), 'UTF-8');
    $s = strtr($s, array('ä' => 'ae', 'ö' => 'oe', 'ü' => 'ue', 'ß' => 'ss'));
    return substr(trim(preg_replace('/[^a-z0-9]+/', '_', $s), '_'), 0, 30);
}
function akv_color($slug) {
    // colours of the usual bins; the names differ from source to source
    foreach (array('/(^|_)(rest|rm)/' => '#4b5563', '/(^|_)bio/' => '#8a5a2b', '/papier|^pap(_|$)/' => '#c0392b',
                   '/^gelb|leichtv|^leichtfraktion|^gt(_|$)/' => '#b98900') as $re => $c) if (preg_match($re, $slug)) return $c;
    return '#2e7d32';
}
function akv_days($n) {
    if ($n === 0) return 'heute';
    if ($n === 1) return 'morgen';
    return 'in ' . $n . ' Tagen';
}
function akv_month($ts) {
    $m = array('', 'Jänner', 'Februar', 'März', 'April', 'Mai', 'Juni', 'Juli', 'August', 'September', 'Oktober', 'November', 'Dezember');
    return $m[(int)date('n', $ts)] . ' ' . date('Y', $ts);
}

// locations in order: home first, then work, school ... -> array(id => name)
function akv_locations($cfg) {
    $out = array('zuhause' => !empty($cfg['home_name']) ? $cfg['home_name'] : 'Zuhause');
    foreach ((isset($cfg['locations']) && is_array($cfg['locations']) ? $cfg['locations'] : array()) as $l) {
        if (is_array($l) && !empty($l['id']) && isset($l['lat'])) $out[$l['id']] = !empty($l['name']) ? $l['name'] : $l['id'];
    }
    return $out;
}

// all data the overview needs: one entry per place (home, work, school ...) with its pickup dates
function akv_data() {
    $cfg = akv_json(LBPCONFIGDIR . '/abfall.json');
    $vf = akv_json(LBPLOGDIR . '/values.json');
    $locs = akv_locations($cfg);
    $info = array();
    foreach ((isset($vf['places']) ? $vf['places'] : array()) as $p) $info[$p['id']] = $p;
    $places = array();
    foreach ($locs as $lid => $lname) {
        $p = isset($info[$lid]) ? $info[$lid] : array('id' => $lid, 'source' => array(), 'gemeinde' => '', 'gkz' => '',
                                                      'suffix' => $lid === 'zuhause' ? '' : '_ort_' . $lid,
                                                      'events_file' => $lid === 'zuhause' ? 'events.json' : 'events_' . $lid . '.json');
        if ($lid === 'zuhause') {                  // home: the source of the main settings
            $p['source'] = !empty($cfg['source']) ? $cfg['source'] : (isset($p['source']) ? $p['source'] : array());
            if (!empty($cfg['gemeinde']) && !empty($cfg['gemeinde'])) $p['gemeinde'] = $cfg['gemeinde'];
            if (!empty($cfg['gkz'])) $p['gkz'] = $cfg['gkz'];
        }
        $p['name'] = $lname;
        $ev = !empty($p['source']) ? akv_json(LBPDATADIR . '/' . basename($p['events_file'])) : array();
        $p['events'] = isset($ev['events']) ? $ev['events'] : array();
        $p['error'] = isset($ev['error']) ? $ev['error'] : '';
        $types = array();
        foreach ($p['events'] as $e) $types[akv_slug($e['name'])] = $e['name'];
        ksort($types);
        $p['types'] = $types;
        $places[$lid] = $p;
    }
    return array('cfg' => $cfg, 'places' => $places, 'vals' => isset($vf['values']) ? $vf['values'] : array(),
                 'facs' => isset($vf['facilities']) ? $vf['facilities'] : array(),
                 'hidden' => isset($cfg['hidden']) ? $cfg['hidden'] : array(),
                 // compatibility (plugin page): types/events of home
                 'types' => isset($places['zuhause']) ? $places['zuhause']['types'] : array(),
                 'events' => isset($places['zuhause']) ? $places['zuhause']['events'] : array());
}

function akv_pickup_cards($p, $vals, $hidden) {
    $sfx = $p['suffix'];
    $order = array();                      // soonest pickup first (left), same day: alphabetical
    foreach ($p['types'] as $slug => $name) {
        if (in_array($slug, $hidden, true) || !isset($vals[$slug . '_tage' . $sfx]) || (int)$vals[$slug . '_tage' . $sfx] < 0) continue;
        $order[$slug] = sprintf('%05d|%s', (int)$vals[$slug . '_tage' . $sfx], $name);
    }
    asort($order, SORT_STRING);
    if (!$order) return false;
    echo '<div class="ak-cards">';
    foreach (array_keys($order) as $slug) {
        $n = (int)$vals[$slug . '_tage' . $sfx];
        echo '<div class="ak-card' . ($n <= 1 ? ' ak-soon' : '') . '" style="--c: ' . akv_h(akv_color($slug)) . '">'
           . '<div class="ak-card-name">' . akv_h($p['types'][$slug]) . '</div>'
           . '<div class="ak-card-date">' . akv_h($vals[$slug . '_wochentag' . $sfx] . ', ' . $vals[$slug . '_datum' . $sfx]) . '</div>'
           . '<div class="ak-card-days">' . akv_h(akv_days($n)) . '</div>'
           . (!empty($vals[$slug . '_danach' . $sfx]) ? '<div class="ak-card-next">danach ' . akv_h($vals[$slug . '_danach' . $sfx]) . '</div>' : '')
           . '</div>';
    }
    echo '</div>';
    return true;
}

// banner: title, state of the data; $button: html (plugin page)
function akv_hero($title, $sub, $d, $button = '') {
    $src = false; $err = false; $old = false;
    foreach ($d['places'] as $p) {
        if (empty($p['source'])) continue;
        $src = true;
        if ($p['error']) $err = true;
        if (!empty($d['vals']['veraltet' . $p['suffix']])) $old = true;
    }
    $state = !$src ? array('warn', 'Noch keine Adresse') : ($old ? array('bad', 'Daten veraltet') : ($err ? array('warn', 'Letzter Abruf fehlgeschlagen') : array('good', 'Daten aktuell')));
    echo '<header class="ak-hero"><div class="ak-hero-main"><div class="ak-hero-eye">Abfallkalender</div><h1>' . akv_h($title) . '</h1><p>' . akv_h($sub) . '</p></div>'
       . '<div class="ak-hero-side"><span class="ak-pill ' . $state[0] . '">' . $state[1] . '</span>'
       . '<div>Zuletzt aktualisiert: <strong>' . akv_h(!empty($d['vals']['stand']) ? $d['vals']['stand'] : 'noch nie') . '</strong></div>' . $button . '</div></header>';
}

// next pickups as a list with calendar sheets
function akv_next_list($p, $hidden, $max = 8) {
    $WD = array('Sonntag', 'Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag');
    $MO = array('', 'JÄN', 'FEB', 'MÄR', 'APR', 'MAI', 'JUN', 'JUL', 'AUG', 'SEP', 'OKT', 'NOV', 'DEZ');
    $today = strtotime(date('Y-m-d'));
    $list = array();
    foreach ($p['events'] as $e) {
        if ($e['date'] >= date('Y-m-d', $today) && !in_array(akv_slug($e['name']), $hidden, true)) $list[] = $e;
    }
    $n = count($list);
    echo '<div class="ak-panel-h"><h3>Nächste Abholungen</h3>'
       . ($n ? '<span class="ak-pill">' . $n . ' Termin' . ($n === 1 ? '' : 'e') . ' bis ' . akv_h(date('d.m.Y', strtotime($list[$n - 1]['date']))) . '</span>' : '') . '</div>';
    if (!$n) { echo '<p class="ak-sub">' . ($p['events'] ? 'Keine kommenden Termine.' : 'Noch keine Termine geladen.') . '</p>'; return; }
    echo '<ul class="ak-next">';
    foreach (array_slice($list, 0, $max) as $e) {
        $ts = strtotime($e['date']);
        $days = (int)round(($ts - $today) / 86400);          // round: daylight saving
        $first = $e['date'] === $list[0]['date'];
        echo '<li class="' . ($first ? 'first' : '') . '" style="--c: ' . akv_h(akv_color(akv_slug($e['name']))) . '">'
           . '<span class="ak-leaf" aria-hidden="true"><i>' . $MO[(int)date('n', $ts)] . '</i><b>' . date('d', $ts) . '</b></span>'
           . '<span><strong>' . akv_h($e['name']) . '</strong>' . ($first ? ' <span class="ak-pill">Nächster Termin</span>' : '')
           . '<br><span class="ak-sub">' . $WD[(int)date('w', $ts)] . ', ' . date('d.m.Y', $ts) . ' · <b>' . akv_h(akv_days($days)) . '</b></span></span></li>';
    }
    echo '</ul>';
}

// address panel of the plugin page (filled by ui.js); never on the shared view. $lid '' = new place
function akv_address_panel($lid, $p) {
    $names = array('gem2go' => 'GEM2GO (Gemeinde-Website)', 'zerowaste' => 'zerowaste.io', 'ooeuv' => 'ooe-umweltverbaende.at', 'ical' => 'iCal-Kalender');
    $s = !empty($p['source']) ? $p['source'] : array();
    $new = $lid === '';
    echo '<aside class="ak-panel ak-form ak-addr' . ($new ? ' ak-addr-new' : '') . '" data-loc="' . akv_h($lid) . '" data-gkz="' . akv_h($p['gkz']) . '">'
       . '<div class="ak-panel-h"><h3>' . ($new ? 'Ort hinzufügen' : 'Adresse') . '</h3>' . ($p['gemeinde'] !== '' ? '<span class="ak-pill">' . akv_h($p['gemeinde']) . '</span>' : '') . '</div>';
    if ($s) echo '<div class="ak-saved"><span class="ak-sub">Gespeichert</span><strong>' . akv_h((!empty($s['label']) ? $s['label'] : 'Abfuhrtermine') . ($p['gemeinde'] !== '' && (empty($s['label']) || $s['label'] !== $p['gemeinde']) ? ', ' . $p['gemeinde'] : '')) . '</strong>'
       . '<span class="ak-sub">Quelle: ' . akv_h(!empty($s['provider_name']) ? $s['provider_name'] : (isset($s['type'], $names[$s['type']]) ? $names[$s['type']] : '')) . '</span></div>';
    // other places: only on request, a place may well do without pickup dates
    $closed = $s || ($lid !== 'zuhause' && !$new && $p['gkz'] !== '');
    if ($closed) echo '<button type="button" data-role="none" class="ak-btn" data-act="open">' . ($s ? 'Adresse ändern' : 'Adresse eingeben') . '</button>';
    echo '<div class="ak-addr-form"' . ($closed ? ' hidden' : '') . '>';
    if ($new) echo '<label>Name <input type="text" data-role="none" class="n" maxlength="40" placeholder="z. B. Arbeit, Schule, Oma" autocomplete="off"></label>';
    echo '<label>Ort oder Postleitzahl <input type="text" data-role="none" class="g" autocomplete="off" placeholder="z. B. 4910 oder Ried im Innkreis" value="' . akv_h($p['gemeinde']) . '"></label><div class="ak-results"></div>'
       . '<div class="ak-addr-src"></div>'
       . '<details class="ak-own" hidden><summary>Eigener Kalender-Link (iCal) oder Abfallseite</summary><div class="ak-row"><label>Internetadresse <input type="url" data-role="none" class="u" placeholder="https://… oder webcal://…"></label>'
       . '<button type="button" data-role="none" class="ak-btn" data-act="probe">Prüfen</button></div><div class="ak-own-out"></div></details>';
    if ($new) echo '<button type="button" data-role="none" class="ak-btn" data-act="only" hidden>Nur ASZ und Kompostieranlagen, ohne Müllabfuhr</button>';
    echo '</div>';
    if ($new) echo '<p class="ak-sub">ASZ und Kompostieranlagen werden automatisch rund um diesen Ort gesucht.</p>';
    echo '</aside>';
}

// small page for the Loxone app (block "Webseite"): only the next pickups; $only: id of one place
function akv_render_compact($d, $only = '') {
    $places = array_filter($d['places'], function ($p) { return !empty($p['source']); });
    if ($only !== '') $places = array_intersect_key($places, array($only => 1));
    if (!$places) echo '<p class="ak-sub">Keine Abfuhrtermine für diesen Ort.</p>';
    foreach ($places as $p) {
        if (count($places) > 1) echo '<h2 class="ak-kh">' . akv_h($p['name']) . '</h2>';
        if (!empty($d['vals']['veraltet' . $p['suffix']])) echo '<div class="ak-msg ak-err">Termine seit mehr als 3 Tagen nicht aktualisiert</div>';
        if (!akv_pickup_cards($p, $d['vals'], $d['hidden'])) echo '<p class="ak-sub">Keine kommenden Termine.</p>';
    }
}

function akv_dates_table($events, $hidden, $months) {
    $WD = array('So', 'Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa');
    $today = date('Y-m-d');
    $limit = $months ? date('Y-m-d', strtotime('+' . (int)$months . ' months')) : '9999';
    $rows = '';
    $last = '';
    foreach ($events as $e) {
        if ($e['date'] < $today || $e['date'] > $limit || in_array(akv_slug($e['name']), $hidden, true)) continue;
        $ts = strtotime($e['date']);
        if (date('Y-m', $ts) !== $last) {
            $last = date('Y-m', $ts);
            $rows .= '<tr class="ak-month"><td colspan="3">' . akv_h(akv_month($ts)) . '</td></tr>';
        }
        $rows .= '<tr' . ($e['date'] === $today ? ' class="ak-today"' : '') . '><td>' . akv_h(date('d.m.Y', $ts)) . '</td><td>'
               . akv_h($WD[(int)date('w', $ts)]) . '</td><td><span class="ak-chip" style="--c: ' . akv_h(akv_color(akv_slug($e['name']))) . '">'
               . akv_h($e['name']) . '</span></td></tr>';
    }
    if ($rows === '') return false;
    echo '<table class="ak-table"><tr><th>Datum</th><th>Tag</th><th>Abfuhr</th></tr>' . $rows . '</table>';
    return true;
}

// $months: how many months of dates in the list (0 = all); $admin: plugin page (links to the settings)
function akv_render($d, $months = 0, $admin = false) {
    $vals = $d['vals']; $hidden = $d['hidden'];
    $places = $d['places'];
    $locs = array();
    foreach ($places as $lid => $p) $locs[$lid] = $p['name'];
    $multi = count($places) > 1;
    // facilities: each one under its nearest location
    $groups = array();
    foreach ($d['facs'] as $f) {
        if (empty($f['enabled'])) continue;
        $lid = isset($f['loc']) && isset($places[$f['loc']]) ? $f['loc'] : 'zuhause';
        $groups[$lid][] = $f;
    }
    $add = $admin && count($places) < 9;               // home + 8
    if ($multi || $add) {
        // tabs instead of #anchors: jQuery Mobile (LoxBerry) intercepts hash links, so they did nothing
        echo '<nav class="ak-toc" role="tablist">';
        if ($multi) foreach ($places as $lid => $p) {
            $nt = isset($vals['naechste_tage' . $p['suffix']]) && !empty($p['source']) ? (int)$vals['naechste_tage' . $p['suffix']] : -1;
            echo '<button type="button" data-role="none" class="ak-tab" role="tab" data-ort="' . akv_h($lid) . '">' . akv_h($p['name'])
               . ($nt >= 0 && $nt <= 1 ? ' <span class="ak-tab-badge">' . ($nt === 0 ? 'heute' : 'morgen') . '</span>' : '') . '</button>';
        }
        if ($multi) echo '<button type="button" data-role="none" class="ak-tab ak-tab-all" role="tab" data-ort="*">Alle Orte</button>';
        if ($add) echo '<button type="button" data-role="none" class="ak-tab-add" id="ak-add-place" aria-expanded="false">+ Ort hinzufügen</button>';
        echo '</nav>';
        if ($add) {
            echo '<div id="ak-new-place" hidden>';
            akv_address_panel('', array('gkz' => '', 'gemeinde' => '', 'source' => array()));
            echo '</div>';
        }
    }
    foreach ($places as $lid => $p) {
        $sfx = $p['suffix'];
        $hx = $multi ? 'h3' : 'h2';
        echo '<section class="ak-psec' . ($multi ? ' multi' : '') . '" id="ort-' . akv_h($lid) . '" data-ort="' . akv_h($lid) . '">';
        if ($multi) {
            $nt = isset($vals['naechste_text' . $sfx]) && !empty($p['source']) ? $vals['naechste_text' . $sfx] : '';
            echo '<h2 class="ak-ph"><span>' . akv_h($p['name']) . '</span>'
               . (!empty($p['gemeinde']) && $p['gemeinde'] !== $p['name'] ? '<span class="ak-ph-sub">' . akv_h($p['gemeinde']) . '</span>' : '')
               . ($nt !== '' && $nt !== 'Keine Termine' ? '<span class="ak-ph-next">Nächste Abfuhr: ' . akv_h($nt) . '</span>' : '') . '</h2>';
        }
        if ($p['error']) echo '<div class="ak-msg ak-err">Letzter Abruf der Termine fehlgeschlagen: ' . akv_h($p['error'])
            . ($p['events'] ? ' – es werden die zuletzt geladenen Termine angezeigt.' : '') . '</div>';

        // pickups: list on the left, address on the right (plugin page only)
        echo '<div class="ak-duo' . ($admin ? ' two' : '') . '"><div class="ak-panel">';
        if (empty($p['source'])) {
            echo '<div class="ak-panel-h"><h3>Nächste Abholungen</h3></div><p class="ak-sub">Für ' . akv_h($p['name']) . ' ist noch keine Adresse gewählt'
               . ($admin ? ' – bitte bei „Adresse“ eingeben' : '') . '.</p>';
        } else {
            akv_next_list($p, $hidden);
        }
        echo '</div>';
        if ($admin) akv_address_panel($lid, $p);
        echo '</div>';

        // facilities
        $t = isset($vals['ort_' . $lid . '_text']) ? $vals['ort_' . $lid . '_text'] : '';
        $n = isset($vals['ort_' . $lid . '_offen']) ? (int)$vals['ort_' . $lid . '_offen'] : 0;
        echo '<' . $hx . ' class="ak-h ak-loc">ASZ &amp; Kompostieranlagen'
           . ($t !== '' && !empty($groups[$lid]) ? ' <span class="ak-loc-state"><span class="ak-dot ' . ($n ? 'on' : 'off') . '"></span> ' . akv_h($t) . '</span>' : '')
           . '</' . $hx . '>';
        if (empty($groups[$lid])) {
            echo '<p class="ak-sub">Keine Anlagen im Umkreis' . ($multi ? ' dieses Orts' : '') . '.</p>';
        } else {
            echo '<div class="ak-cards ak-facs">';
            foreach ($groups[$lid] as $f) akv_fac_card($f, $locs);
            echo '</div>';
        }

        // dates
        if (!empty($p['source'])) {
            echo '<details class="ak-dates"><summary><' . $hx . ' class="ak-h">Alle Termine'
               . ($multi ? ' – ' . akv_h($p['name']) : '') . '</' . $hx . '></summary>';
            if (!akv_dates_table($p['events'], $hidden, $months)) echo '<p class="ak-sub">Keine kommenden Termine.</p>';
            echo '</details>';
        }
        echo '</section>';
    }
    if ($multi) {
        // plain ES5, no library: works on the LoxBerry page and on the public view page
        echo "<script>(function(){var K='ak_ort',tabs=document.querySelectorAll('.ak-tab'),secs=document.querySelectorAll('.ak-psec[data-ort]');"
           . "function show(o){var ok=false,i;for(i=0;i<secs.length;i++){if(secs[i].getAttribute('data-ort')===o)ok=true;}if(o!=='*'&&!ok)o=secs.length?secs[0].getAttribute('data-ort'):'*';"
           . "for(i=0;i<secs.length;i++){var s=secs[i],v=(o==='*'||s.getAttribute('data-ort')===o);s.style.display=v?'':'none';"
           . "}"
           . "for(i=0;i<tabs.length;i++){var a=tabs[i].getAttribute('data-ort')===o;tabs[i].className=tabs[i].className.replace(/ ?active/g,'')+(a?' active':'');tabs[i].setAttribute('aria-selected',a?'true':'false');}"
           . "try{localStorage.setItem(K,o);}catch(e){}}"
           . "for(var i=0;i<tabs.length;i++){tabs[i].addEventListener('click',function(ev){ev.preventDefault();show(this.getAttribute('data-ort'));});}"
           . "var st=null;try{st=localStorage.getItem(K);}catch(e){}show(st||(secs.length?secs[0].getAttribute('data-ort'):'*'));})();</script>";
    }
}

// one facility card; $locs: location names (distances to the other locations are shown too)
function akv_fac_card($f, $locs) {
    $dayNames = array('Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag', 'Sonntag');
    $wd = (int)date('N') - 1;
    $st = $f['status'];
    echo '<div class="ak-fac"><div class="ak-fac-top"><span class="ak-dot ' . ($st['offen'] ? 'on' : 'off') . '"></span>'
       . '<span class="ak-fac-name">' . akv_h($f['name']) . '</span>'
       . (isset($f['km']) ? '<span class="ak-fac-km">' . akv_h(number_format((float)$f['km'], 1, ',', '')) . ' km</span>' : '') . '</div>'
       . '<div class="ak-fac-state">' . akv_h($st['text']) . '</div>';
    // also near other locations: "Arbeit 0,8 km"
    $other = array();
    foreach ((isset($f['near']) ? $f['near'] : array()) as $i => $n) {
        if ($i === 0 || !isset($locs[$n['loc']])) continue;
        $other[] = akv_h($locs[$n['loc']]) . ' ' . akv_h(number_format((float)$n['km'], 1, ',', '')) . ' km';
    }
    if ($other) echo '<div class="ak-fac-info">auch nahe: ' . implode(' · ', $other) . '</div>';
    if (!empty($st['hinweis'])) echo '<div class="ak-fac-notice">' . akv_h($st['hinweis']) . '</div>';
    echo '<table class="ak-hours">';
    for ($i = 0; $i < 7; $i++) {
        $r = isset($f['hours'][(string)$i]) ? $f['hours'][(string)$i] : array();
        $txt = array();
        foreach ($r as $x) $txt[] = $x[0] . '–' . $x[1];
        echo '<tr class="' . ($i === $wd ? 'today' : '') . '"><td>' . akv_h($dayNames[$i]) . '</td><td>'
           . akv_h($txt ? implode(', ', $txt) : 'geschlossen') . '</td></tr>';
    }
    echo '</table>';
    if (!empty($f['season']))
        echo '<div class="ak-fac-info">Zeiten gelten ' . akv_h(date('d.m.', strtotime('2000-' . $f['season'][0]))) . ' – '
           . akv_h(date('d.m.', strtotime('2000-' . $f['season'][1]))) . (!empty($f['offseason']) ? '. ' . akv_h($f['offseason']) : '') . '</div>';
    if (!empty($f['info'])) echo '<div class="ak-fac-info">' . akv_h($f['info']) . '</div>';
    $hasHours = false;
    foreach ((array)$f['hours'] as $r) if ($r) $hasHours = true;
    if (!$hasHours && empty($f['info'])) echo '<div class="ak-fac-info">Öffnungszeiten unbekannt – bitte bei der Anlage nachfragen oder im Plugin eintragen.</div>';
    $bits = array();
    if (!empty($f['address'])) $bits[] = akv_h($f['address']);
    if (!empty($f['phone'])) $bits[] = '<a href="tel:' . akv_h(preg_replace('/[^0-9+]/', '', $f['phone'])) . '">' . akv_h($f['phone']) . '</a>';
    if (!empty($f['url'])) $bits[] = '<a href="' . akv_h($f['url']) . '" target="_blank" rel="noopener">Quelle</a>';
    elseif (!empty($f['osm'])) $bits[] = '<a href="https://www.openstreetmap.org/' . akv_h($f['osm']) . '" target="_blank" rel="noopener">OpenStreetMap</a>';
    if (!empty($f['fetched'])) $bits[] = 'Stand ' . akv_h(date('d.m.Y', (int)$f['fetched']));
    echo '<div class="ak-fac-addr">' . implode(' · ', $bits) . '</div></div>';
}
