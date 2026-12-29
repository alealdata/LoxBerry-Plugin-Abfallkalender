<?php
require_once "loxberry_web.php";
require_once "common.php";
require_once LBPHTMLDIR . "/view_lib.php";

$tabs = array('overview' => 'Übersicht', 'place' => 'Ort & Quelle', 'hours' => 'Öffnungszeiten', 'loxone' => 'Loxone & MQTT', 'settings' => 'Einstellungen');
$tab = isset($_GET['tab']) && is_string($_GET['tab']) && isset($tabs[$_GET['tab']]) ? $_GET['tab'] : (isset($_GET['tab']) && $_GET['tab'] === 'address' ? 'place' : 'overview');
$navbar = array();
$i = 1;
foreach ($tabs as $k => $label) {
    $navbar[$i] = array('Name' => $label, 'URL' => 'index.php?tab=' . $k);
    if ($k == $tab) $navbar[$i]['active'] = true;
    $i++;
}
LBWeb::lbheader("Abfallkalender", "doku.html", "help.html");

$raw = ak_config();
if (empty($raw['view_key'])) {                 // key for the shareable view link, created once
    $raw['view_key'] = bin2hex(random_bytes(9));
    ak_save_config($raw);
}
$cfg = array_merge(array('gkz' => '', 'gemeinde' => '', 'source' => array(), 'center' => array(), 'radius_km' => 15, 'use_osm' => true, 'home_name' => 'Zuhause', 'locations' => array(),
                         'refresh_hours' => 12, 'reminder_hour' => 18, 'reminder_end_hour' => 9, 'hidden' => array(),
                         'mqtt_enabled' => true, 'topic' => 'abfall', 'loglevel' => 'INFO', 'hours_update' => 'weekly',
                         'view_disabled' => false, 'udp_enabled' => false, 'udp_ms' => '1', 'udp_port' => 0, 'udp_prefix' => ''), $raw);
$src = is_array($cfg['source']) ? $cfg['source'] : array();
$srcTypes = array('gem2go' => 'GEM2GO (Gemeinde-Website)', 'zerowaste' => 'zerowaste.io (Umweltverband)', 'ooeuv' => 'OÖ Umweltverbände', 'verband' => 'Abfallverband', 'ical' => 'iCal-Kalender');
$d = akv_data();
$vf = ak_json(AK_VALUES);
$vals = $d['vals'];
$facs = $d['facs'];
$types = array();                      // waste types of all places (settings, Outlook selection)
foreach ($d['places'] as $pl) $types = array_merge($types, $pl['types']);
ksort($types);
$icsPlaces = array();                  // places with pickup dates (Outlook / e-mail)
foreach ($d['places'] as $lid => $pl) if (!empty($pl['source'])) $icsPlaces[$lid] = $pl['name'] . (!empty($pl['gemeinde']) && $pl['gemeinde'] !== $pl['name'] ? ' (' . $pl['gemeinde'] . ')' : '');
$hidden = $cfg['hidden'];
$base = (!empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off' ? 'https' : 'http') . '://' . $_SERVER['HTTP_HOST'] . '/plugins/' . basename(LBPHTMLDIR);
$viewUrl = $base . '/view.php?k=' . rawurlencode($cfg['view_key']);
$icsUrl = $base . '/api.php?format=ics';
// e-mail: LoxBerry mail server (config/system/mail.json) and the plugin's settings
$mj = ak_json(LBHOMEDIR . '/config/system/mail.json');
$smtp = isset($mj['SMTP']) && is_array($mj['SMTP']) ? $mj['SMTP'] : array();
$lbMail = array('active' => !empty($smtp['ACTIVATE_MAIL']) && in_array(strtolower((string)$smtp['ACTIVATE_MAIL']), array('1', 'true', 'on', 'yes', 'enabled'), true),
                'to' => isset($smtp['EMAIL']) ? (string)$smtp['EMAIL'] : '');
$mailCfg = array_merge(array('to' => '', 'auto' => 'off', 'reminder' => false), isset($cfg['mail']) && is_array($cfg['mail']) ? $cfg['mail'] : array());
$mailState = ak_json(LBPDATADIR . '/mail_state.json');
$searchRunning = file_exists(LBPLOGDIR . '/discover.running') && time() - filemtime(LBPLOGDIR . '/discover.running') < 600;
?>
<link rel="stylesheet" href="/plugins/<?= h(basename(LBPHTMLDIR)) ?>/view.css?v=<?= h(@filemtime(LBPHTMLDIR . '/view.css')) ?>">
<link rel="stylesheet" href="ui.css?v=<?= h(@filemtime(__DIR__ . '/ui.css')) ?>">
<div id="ak-app">
<?php if (empty($src) && $tab !== 'place' && $tab !== 'overview'): ?>
  <div class="ak-msg ak-err">Noch keine Quelle für die Abfuhrtermine gewählt. <a href="index.php?tab=place" data-ajax="false">Jetzt unter „Ort &amp; Quelle“ einrichten</a>.</div>
<?php endif; ?>

<?php if ($tab === 'overview'): ?>
<?php akv_hero($cfg['gemeinde'] ?: 'Abfuhrtermine', 'Abfuhrtermine, Altstoffsammelzentren und Kompostieranlagen', $d,
              $src ? '<button type="button" data-role="none" class="ak-btn" id="ak-refresh">Jetzt aktualisieren</button>' : ''); ?>
<?php akv_render($d, 0, true); ?>

  <h2 class="ak-h">Teilen und Kalender</h2>
  <div class="ak-share">
    <strong>Ansicht teilen</strong>
    <div class="ak-sub">Diese Übersicht als eigene Webseite ohne LoxBerry-Anmeldung – z. B. als Lesezeichen am Handy oder Tablet im Heimnetz. Die Hausnummer wird dort nicht angezeigt.</div>
<?php if (empty($cfg['view_disabled'])): ?>
    <div class="ak-share-row">
      <input type="text" readonly id="ak-view-url" value="<?= h($viewUrl) ?>" aria-label="Link zur Ansicht">
      <button type="button" data-role="none" class="ak-btn ak-primary" id="ak-copy">Link kopieren</button>
      <a class="ak-btn" data-role="none" data-ajax="false" href="<?= h($viewUrl) ?>" target="_blank" rel="noopener">Öffnen</a>
    </div>
    <div class="ak-row">
      <button type="button" data-role="none" class="ak-btn" id="ak-newkey">Neuen Link erzeugen</button>
      <button type="button" data-role="none" class="ak-btn ak-danger" id="ak-viewoff">Ansicht deaktivieren</button>
    </div>
<?php else: ?>
    <p>Die geteilte Ansicht ist deaktiviert.</p>
    <button type="button" data-role="none" class="ak-btn ak-primary" id="ak-viewon">Ansicht aktivieren</button>
<?php endif; ?>
  </div>

  <details class="ak-share ak-outlook" id="ak-outlook">
    <summary><strong>Termine in Outlook übernehmen</strong> <span class="ak-sub">– oder in einen anderen Kalender (Apple, Google, Thunderbird)</span></summary>
    <form onsubmit="return false" class="ak-outlook-form">
<?php if (count($icsPlaces) > 1): ?>
      <label class="ak-inline">Ort
        <select data-role="none" name="ort">
<?php foreach ($icsPlaces as $lid => $label): ?>
          <option value="<?= h($lid) ?>"><?= h($label) ?></option>
<?php endforeach; ?>
        </select>
        <span class="ak-sub" style="font-weight:normal">je Ort ein eigener Kalender – die E-Mail enthält alle Orte</span>
      </label>
<?php endif; ?>
      <fieldset><legend>Abfallarten</legend>
<?php foreach ($types as $slug => $name): if (in_array($slug, $hidden, true)) continue; ?>
        <label class="ak-check"><input type="checkbox" data-role="none" name="art" value="<?= h($slug) ?>" checked> <?= h($name) ?></label>
<?php endforeach; ?>
      </fieldset>
      <label class="ak-inline">Erinnerung am Vortag um
        <select data-role="none" name="erinnerung">
<?php for ($hh = 6; $hh <= 22; $hh++): ?>
          <option value="<?= $hh ?>" <?= $hh === (int)$cfg['reminder_hour'] ? 'selected' : '' ?>><?= sprintf('%02d:00', $hh) ?> Uhr</option>
<?php endfor; ?>
          <option value="0">keine Erinnerung</option>
        </select>
      </label>
      <div class="ak-outlook-ways">
        <div>
          <h4>1. Einmalig übernehmen</h4>
          <p class="ak-sub">Datei herunterladen und doppelklicken – Outlook fragt, ob die Termine importiert werden sollen. Neue Termine (z. B. nächstes Jahr) später erneut herunterladen.</p>
          <a class="ak-btn ak-primary" data-role="none" data-ajax="false" id="ak-ics-download" href="<?= h($icsUrl) ?>&amp;download=1">Datei herunterladen (.ics)</a>
        </div>
        <div>
          <h4>2. Abonnieren (aktualisiert sich selbst)</h4>
          <p class="ak-sub">Outlook am PC: Link öffnen und „Ja“ wählen, oder in Outlook <em>Kalender hinzufügen → Aus dem Internet</em> und die Adresse einfügen.
             Outlook im Browser (outlook.com, Microsoft 365) kann den LoxBerry im Heimnetz nicht erreichen – dort Weg 1 verwenden.</p>
          <div class="ak-share-row">
            <input type="text" readonly id="ak-ics-url" value="<?= h($icsUrl) ?>" aria-label="Kalenderadresse">
            <button type="button" data-role="none" class="ak-btn" id="ak-ics-copy">Adresse kopieren</button>
            <a class="ak-btn" data-role="none" data-ajax="false" id="ak-ics-webcal" href="<?= h(preg_replace('#^https?://#', 'webcal://', $icsUrl)) ?>">In Outlook öffnen</a>
          </div>
        </div>
        <div>
          <h4>3. Per E-Mail senden</h4>
<?php if ($lbMail['active']): ?>
          <p class="ak-sub">Kalender als Anhang (abfallkalender.ics) mit Übersicht der nächsten Termine – z. B. an die ganze Familie. Mehrere Adressen mit Komma trennen.
             Automatischer Versand unter <a href="index.php?tab=settings" data-ajax="false">Einstellungen</a>.</p>
          <div class="ak-share-row">
            <input type="text" id="ak-mail-to" value="<?= h($mailCfg['to'] ?: $lbMail['to']) ?>" placeholder="name@example.at" aria-label="Empfänger">
            <button type="button" data-role="none" class="ak-btn ak-primary" id="ak-mail-send">Jetzt senden</button>
          </div>
<?php else: ?>
          <p class="ak-sub">Dafür muss im LoxBerry der Mailserver eingerichtet sein: <a href="/admin/system/mailserver.cgi" data-ajax="false">Einstellungen → Mailserver</a>.</p>
<?php endif; ?>
        </div>
      </div>
    </form>
  </details>

<?php elseif ($tab === 'place'): ?>
  <h2 class="ak-h">1. Gemeinde</h2>
  <div class="ak-form">
<?php if ($cfg['gkz']): ?>
    <p style="margin:0">Gewählt: <strong><?= h($cfg['gemeinde']) ?></strong> <span class="ak-sub">(Gemeindekennziffer <?= h($cfg['gkz']) ?>)</span></p>
<?php else: ?>
    <p style="margin:0">Noch keine Gemeinde gewählt.</p>
<?php endif; ?>
    <label>Gemeinde oder Postleitzahl suchen
      <input type="text" data-role="none" id="ak-gem-q" placeholder="z. B. Hohenzell, 4921, Graz, St. Pölten" autocomplete="off">
    </label>
    <div id="ak-gem-results" class="ak-results"></div>
    <p class="ak-sub" style="margin:0">Alle 2092 Gemeinden Österreichs inkl. der 15 Statutarstädte (Magistrat). Quelle: Statistik Austria, Wikidata.</p>
  </div>

<?php if ($cfg['gkz']): ?>
  <h2 class="ak-h">2. Quelle der Abfuhrtermine</h2>
  <div class="ak-form">
    <p style="margin:0">Aktuell:
<?php if ($src): ?>
      <strong><?= h(isset($srcTypes[$src['type']]) ? $srcTypes[$src['type']] : $src['type']) ?></strong><?= !empty($src['label']) ? ' – ' . h($src['label']) : '' ?>
      <span class="ak-sub"><?= h(isset($src['page_url']) ? $src['page_url'] : (isset($src['url']) ? $src['url'] : (isset($src['base']) ? $src['base'] : ''))) ?></span>
<?php else: ?>
      <strong>noch keine</strong>
<?php endif; ?>
    </p>
    <div><button type="button" data-role="none" class="ak-btn ak-primary" id="ak-detect">Quelle suchen (Gemeinde-Website, Umweltverband)</button></div>
    <div id="ak-detect-out"></div>
    <details>
      <summary>Adresse selbst eingeben (iCal-Link oder Abfallseite der Gemeinde)</summary>
      <div class="ak-row" style="margin-top:8px">
        <label>Adresse <input type="url" data-role="none" id="ak-probe-url" placeholder="https://… oder webcal://…"></label>
        <button type="button" data-role="none" class="ak-btn" id="ak-probe">Prüfen</button>
      </div>
      <p class="ak-sub">Viele Gemeinden und Abfallverbände bieten einen Kalender zum Abonnieren an („iCal“, „Kalender-Abo“, „webcal“). Diese Adresse hier einfügen.</p>
      <div id="ak-probe-out"></div>
    </details>
  </div>

  <h2 class="ak-h">3. Standorte für ASZ und Kompostieranlagen im Umkreis</h2>
  <p class="ak-sub">Um jeden Standort wird im eigenen Radius gesucht – z. B. Zuhause, Arbeit, Schule. Die Abfuhrtermine gelten immer für die Gemeinde oben.
     Am einfachsten über Postleitzahl oder Ort (Ortsmitte der Gemeinde, ohne Internetabfrage). Genaue Adressen gehen nur für die Suche an OpenStreetMap (Nominatim); gespeichert werden nur die Koordinaten.</p>

  <div class="ak-form ak-locbox" id="ak-home">
    <div class="ak-row">
      <label>Name <input type="text" data-role="none" name="name" maxlength="40" value="<?= h($cfg['home_name'] ?: 'Zuhause') ?>"></label>
      <label>Radius (km) <input type="number" data-role="none" name="km" min="1" max="100" value="<?= (int)$cfg['radius_km'] ?>"></label>
      <button type="button" data-role="none" class="ak-btn ak-primary" id="ak-home-save">Speichern</button>
    </div>
    <p style="margin:0">Ort: <strong><?= h(!empty($cfg['center']['label']) ? $cfg['center']['label'] : (!empty($cfg['center']) ? $cfg['center']['lat'] . ', ' . $cfg['center']['lon'] : 'nicht gesetzt')) ?></strong>
      <?php if (!empty($cfg['center']['lat'])): ?><a class="ak-sub" href="https://www.openstreetmap.org/?mlat=<?= h($cfg['center']['lat']) ?>&amp;mlon=<?= h($cfg['center']['lon']) ?>#map=13/<?= h($cfg['center']['lat']) ?>/<?= h($cfg['center']['lon']) ?>" target="_blank" rel="noopener">Karte</a><?php endif; ?></p>
    <div class="ak-row">
      <button type="button" data-role="none" class="ak-btn" id="ak-center-gem">Ortsmitte der Gemeinde verwenden</button>
      <label>Adresse suchen <input type="text" data-role="none" id="ak-geo-q" placeholder="Straße Hausnummer, Ort"></label>
      <button type="button" data-role="none" class="ak-btn" id="ak-geo">Suchen</button>
    </div>
    <div id="ak-geo-out" class="ak-results"></div>
    <details>
      <summary>Koordinaten eingeben</summary>
      <div class="ak-row" style="margin-top:8px">
        <label>Breite <input type="text" data-role="none" id="ak-lat" placeholder="48.2104"></label>
        <label>Länge <input type="text" data-role="none" id="ak-lon" placeholder="13.4886"></label>
        <button type="button" data-role="none" class="ak-btn" id="ak-center-manual">Übernehmen</button>
      </div>
    </details>
  </div>

<?php foreach ((is_array($cfg['locations']) ? $cfg['locations'] : array()) as $loc): if (!is_array($loc) || empty($loc['id'])) continue; ?>
  <div class="ak-form ak-locbox ak-loc-item" id="loc-<?= h($loc['id']) ?>" data-id="<?= h($loc['id']) ?>" data-gkz="<?= h(isset($loc['gkz']) ? $loc['gkz'] : '') ?>" data-lat="<?= h(isset($loc['lat']) ? $loc['lat'] : '') ?>" data-lon="<?= h(isset($loc['lon']) ? $loc['lon'] : '') ?>" data-label="<?= h(isset($loc['label']) ? $loc['label'] : '') ?>">
    <div class="ak-row">
      <label>Name <input type="text" data-role="none" name="name" maxlength="40" value="<?= h(isset($loc['name']) ? $loc['name'] : '') ?>"></label>
      <label>Radius (km) <input type="number" data-role="none" name="km" min="1" max="100" value="<?= (int)(isset($loc['radius_km']) ? $loc['radius_km'] : $cfg['radius_km']) ?>"></label>
      <button type="button" data-role="none" class="ak-btn ak-primary" data-act="save">Speichern</button>
      <button type="button" data-role="none" class="ak-btn ak-danger" data-act="delete">Löschen</button>
    </div>
    <p style="margin:0">Ort: <strong class="lbl"><?= h(!empty($loc['label']) ? $loc['label'] : (isset($loc['lat']) ? $loc['lat'] . ', ' . $loc['lon'] : '')) ?></strong>
      <?php if (isset($loc['lat'])): ?><a class="ak-sub" href="https://www.openstreetmap.org/?mlat=<?= h($loc['lat']) ?>&amp;mlon=<?= h($loc['lon']) ?>#map=14/<?= h($loc['lat']) ?>/<?= h($loc['lon']) ?>" target="_blank" rel="noopener">Karte</a><?php endif; ?>
      <span class="ak-sub"> · Loxone/MQTT: <code>ort_<?= h($loc['id']) ?>_offen</code>, <code>ort_<?= h($loc['id']) ?>_text</code></span></p>
    <div class="ak-loc-src">
      <p style="margin:0"><strong>Abfuhrtermine:</strong>
        Gemeinde <strong><?= h(!empty($loc['gemeinde']) ? $loc['gemeinde'] : '–') ?></strong> ·
<?php $ls = isset($loc['source']) && is_array($loc['source']) ? $loc['source'] : array(); ?>
<?php if ($ls): ?>
        Quelle: <?= h(isset($srcTypes[$ls['type']]) ? $srcTypes[$ls['type']] : $ls['type']) ?><?= !empty($ls['label']) ? ' – ' . h($ls['label']) : '' ?>
        <span class="ak-sub"> · Werte z. B. <code>restabfall_tage_ort_<?= h($loc['id']) ?></code></span>
<?php else: ?>
        <span class="ak-sub">noch keine Quelle gewählt</span>
<?php endif; ?>
      </p>
<?php if (!empty($loc['gkz'])): ?>
      <div class="ak-row">
        <button type="button" data-role="none" class="ak-btn" data-act="detect">Quelle suchen (Gemeinde-Website, Umweltverband)</button>
        <label>oder iCal-Link / Abfallseite <input type="url" data-role="none" name="probe" placeholder="https://… oder webcal://…"></label>
        <button type="button" data-role="none" class="ak-btn" data-act="probe">Prüfen</button>
      </div>
      <div class="detect-out"></div>
<?php else: ?>
      <p class="ak-sub" style="margin:0">Zuerst unter „Ort ändern“ Postleitzahl oder Ort wählen – dann kann die Quelle gesucht werden.</p>
<?php endif; ?>
    </div>
    <details>
      <summary>Ort ändern</summary>
      <div class="ak-row" style="margin-top:8px">
        <label>Postleitzahl oder Ort <input type="text" data-role="none" name="plz" placeholder="z. B. 4910 oder Ried im Innkreis" autocomplete="off"></label>
      </div>
      <div class="ak-results plz-out"></div>
      <div class="ak-row">
        <label>oder Adresse suchen <input type="text" data-role="none" name="q" placeholder="Straße Hausnummer, Ort"></label>
        <button type="button" data-role="none" class="ak-btn" data-act="geo">Suchen</button>
      </div>
      <div class="ak-results geo-out"></div>
      <div class="ak-row">
        <label>Breite <input type="text" data-role="none" name="lat" value="<?= h(isset($loc['lat']) ? $loc['lat'] : '') ?>"></label>
        <label>Länge <input type="text" data-role="none" name="lon" value="<?= h(isset($loc['lon']) ? $loc['lon'] : '') ?>"></label>
      </div>
    </details>
  </div>
<?php endforeach; ?>

<?php if (count(is_array($cfg['locations']) ? $cfg['locations'] : array()) < 8): ?>
  <div class="ak-form ak-locbox ak-loc-item ak-loc-new" data-id="">
    <strong>Standort hinzufügen</strong>
    <div class="ak-row">
      <label>Name <input type="text" data-role="none" name="name" maxlength="40" placeholder="z. B. Arbeit, Schule, Oma"></label>
      <label>Radius (km) <input type="number" data-role="none" name="km" min="1" max="100" value="<?= (int)min(10, $cfg['radius_km']) ?>"></label>
    </div>
    <div class="ak-row">
      <label>Postleitzahl oder Ort <input type="text" data-role="none" name="plz" placeholder="z. B. 4910 oder Ried im Innkreis" autocomplete="off"></label>
    </div>
    <div class="ak-results plz-out"></div>
    <details>
      <summary>oder genaue Adresse suchen</summary>
      <div class="ak-row" style="margin-top:8px">
        <label>Adresse <input type="text" data-role="none" name="q" placeholder="Straße Hausnummer, Ort"></label>
        <button type="button" data-role="none" class="ak-btn" data-act="geo">Suchen</button>
      </div>
    </details>
    <div class="ak-results geo-out"></div>
    <p class="ak-sub sel" style="margin:0"></p>
    <details>
      <summary>oder Koordinaten eingeben</summary>
      <div class="ak-row" style="margin-top:8px">
        <label>Breite <input type="text" data-role="none" name="lat" placeholder="48.2104"></label>
        <label>Länge <input type="text" data-role="none" name="lon" placeholder="13.4886"></label>
      </div>
    </details>
    <div><button type="button" data-role="none" class="ak-btn ak-primary" data-act="save">Standort anlegen</button></div>
  </div>
<?php endif; ?>
<?php endif; ?>

<?php elseif ($tab === 'hours'): ?>
  <h2 class="ak-h">Umkreis</h2>
  <form class="ak-form" id="ak-radius" onsubmit="return false">
    <div class="ak-row">
      <label>Radius <?= h($cfg['home_name'] ?: 'Zuhause') ?> (km) <input type="number" data-role="none" name="km" min="1" max="100" value="<?= (int)$cfg['radius_km'] ?>"></label>
      <label class="ak-check"><input type="checkbox" data-role="none" name="osm" value="1" <?= !empty($cfg['use_osm']) ? 'checked' : '' ?>> auch OpenStreetMap durchsuchen (ganz Österreich)</label>
      <button type="button" data-role="none" class="ak-btn ak-primary" id="ak-radius-save">Speichern &amp; suchen</button>
    </div>
    <p class="ak-sub" style="margin:0"><?= h($cfg['home_name'] ?: 'Zuhause') ?>: <?= h(!empty($cfg['center']['label']) ? $cfg['center']['label'] : 'nicht gesetzt') ?>
<?php foreach ((is_array($cfg['locations']) ? $cfg['locations'] : array()) as $loc): if (!is_array($loc) || empty($loc['id'])) continue; ?>
      · <?= h(isset($loc['name']) ? $loc['name'] : $loc['id']) ?> (<?= (int)(isset($loc['radius_km']) ? $loc['radius_km'] : $cfg['radius_km']) ?> km)
<?php endforeach; ?>
      (<a href="index.php?tab=place" data-ajax="false">Standorte verwalten</a>).
      Quellen: altstoffsammelzentrum.at (alle ASZ in Oberösterreich, mit Öffnungszeiten), OpenStreetMap (© OpenStreetMap-Mitwirkende, ODbL) und die Seiten der Gemeinden.</p>
    <div id="ak-search-state" class="ak-sub" data-running="<?= $searchRunning ? '1' : '0' ?>">
      <?= $searchRunning ? 'Suche läuft …' : '' ?>
      <?php if (!$searchRunning && !empty($vf['search']['errors'])): ?><span class="ak-state err">Letzte Suche unvollständig: <?= h(implode('; ', $vf['search']['errors'])) ?></span><?php endif; ?>
    </div>
  </form>

  <h2 class="ak-h">Öffnungszeiten aktualisieren</h2>
  <form class="ak-form" id="ak-hours-update" onsubmit="return false">
    <div class="ak-row">
      <label>Aktualisierung
        <select data-role="none" name="hours_update">
          <option value="weekly" <?= $cfg['hours_update'] !== 'monthly' ? 'selected' : '' ?>>wöchentlich</option>
          <option value="monthly" <?= $cfg['hours_update'] === 'monthly' ? 'selected' : '' ?>>monatlich</option>
        </select>
      </label>
      <button type="button" data-role="none" class="ak-btn ak-primary" id="ak-save-hu">Speichern</button>
      <button type="button" data-role="none" class="ak-btn" id="ak-refresh-hours">Jetzt suchen &amp; aktualisieren</button>
    </div>
    <div class="ak-sub">Umkreissuche und Öffnungszeiten zuletzt: <?= !empty($vf['hours_last']) ? h(date('d.m.Y H:i', (int)$vf['hours_last'])) : 'noch nie' ?>
      · nächste: <?= !empty($vf['hours_next']) ? h(date('d.m.Y H:i', (int)$vf['hours_next'])) : 'beim nächsten Durchlauf' ?>.
      Ist eine Seite nicht erreichbar, bleiben die bisherigen Zeiten und es wird nach 6 Stunden erneut versucht.</div>
  </form>

  <h2 class="ak-h">Anlagen im Umkreis (<?= count($facs) ?>)</h2>
  <p class="ak-sub">Abgewählte Anlagen werden weder angezeigt noch an Loxone/MQTT gesendet. Eigene Zeiten: „automatisch“ abwählen, Format pro Zeile <code>Mo-Fr: 08:00-12:00, 13:00-17:30</code>.
     Eigene Seite: Detailseite auf altstoffsammelzentrum.at oder die Seite der Anlage auf der GEM2GO-Website der Gemeinde.</p>
<?php foreach ($facs as $f): ?>
  <details class="ak-facbox<?= empty($f['enabled']) ? ' off' : '' ?>">
    <summary>
      <span class="ak-dot <?= !empty($f['status']['offen']) ? 'on' : 'off' ?>"></span>
      <strong><?= h($f['name']) ?></strong>
      <span class="ak-sub"><?php
        $locNames = akv_locations($cfg);
        $nearTxt = array();
        foreach ((isset($f['near']) ? $f['near'] : array()) as $n) {
            if (isset($locNames[$n['loc']])) $nearTxt[] = $locNames[$n['loc']] . ' ' . number_format((float)$n['km'], 1, ',', '') . ' km';
        }
        echo $nearTxt ? h(implode(', ', $nearTxt)) . ' · ' : (isset($f['km']) ? h(number_format((float)$f['km'], 1, ',', '')) . ' km · ' : '');
      ?><?= h($f['kind'] === 'asz' ? 'ASZ' : 'Kompost') ?> · <?= h(isset($f['source']) ? $f['source'] : 'Plugin') ?><?= empty($f['enabled']) ? ' · ausgeblendet' : '' ?></span>
    </summary>
    <form class="ak-form ak-facform" data-id="<?= h($f['id']) ?>" onsubmit="return false">
      <div class="ak-state<?= !empty($f['error']) ? ' err' : '' ?>">
        <?php if (!empty($f['auto'])): ?>
          <?= !empty($f['fetched']) ? 'Aus dem Internet gelesen am ' . h(date('d.m.Y H:i', (int)$f['fetched'])) : (in_array(isset($f['parser']) ? $f['parser'] : '', array('asz', 'gem2go'), true) ? 'Noch nicht gelesen – Standardwerte' : 'Zeiten aus der Umkreissuche') ?>
          <?= !empty($f['error']) ? ' · letzter Versuch fehlgeschlagen: ' . h($f['error']) : '' ?>
        <?php else: ?>Eigene Zeiten bzw. Zeiten aus OpenStreetMap (keine Seite zum Auslesen)<?php endif; ?>
        · MQTT/Loxone: <code><?= h($f['id']) ?>_offen</code>
      </div>
      <div class="ak-row">
        <label class="ak-check"><input type="checkbox" data-role="none" name="enabled" <?= !empty($f['enabled']) ? 'checked' : '' ?>> anzeigen &amp; ausgeben</label>
        <label class="ak-check"><input type="checkbox" data-role="none" name="auto" <?= !empty($f['auto']) ? 'checked' : '' ?>> Zeiten automatisch aus dem Internet</label>
      </div>
      <label>Seite mit den Öffnungszeiten <input type="url" data-role="none" name="url" value="<?= h($f['url']) ?>"></label>
      <label>Öffnungszeiten
        <textarea data-role="none" name="hours" rows="6" <?= !empty($f['auto']) ? 'disabled' : '' ?>><?= h($f['hours_text']) ?></textarea>
      </label>
      <?php if (!empty($f['season'])): ?><p class="ak-sub">Saison <?= h(date('d.m.', strtotime('2000-' . $f['season'][0]))) ?> – <?= h(date('d.m.', strtotime('2000-' . $f['season'][1]))) ?>; außerhalb: <?= h(isset($f['offseason']) ? $f['offseason'] : '') ?></p><?php endif; ?>
      <?php if (!empty($f['status']['hinweis'])): ?><div class="ak-fac-notice"><?= h($f['status']['hinweis']) ?></div><?php endif; ?>
      <label>Zusatzinfo <input type="text" data-role="none" name="info" value="<?= h(isset($f['info']) ? $f['info'] : '') ?>"></label>
      <p class="ak-sub" style="margin:0"><?= h($f['address']) ?><?= !empty($f['phone']) ? ' · ' . h($f['phone']) : '' ?><?php if (isset($f['lat'])): ?> · <a href="https://www.openstreetmap.org/?mlat=<?= h($f['lat']) ?>&amp;mlon=<?= h($f['lon']) ?>#map=16/<?= h($f['lat']) ?>/<?= h($f['lon']) ?>" target="_blank" rel="noopener">Karte</a><?php endif; ?></p>
      <div class="ak-row">
        <button type="button" data-role="none" class="ak-btn ak-primary" data-act="save_facility">Speichern</button>
        <button type="button" data-role="none" class="ak-btn" data-act="reset_facility">Standardwerte</button>
      </div>
    </form>
  </details>
<?php endforeach; ?>
<?php if (!$facs): ?>
  <p><?= $searchRunning ? 'Die Suche läuft noch …' : 'Keine Anlagen im Umkreis gefunden – Radius vergrößern oder Mittelpunkt prüfen.' ?></p>
<?php endif; ?>

<?php elseif ($tab === 'loxone'): $api = $base . '/api.php'; ?>
  <h2 class="ak-h">Loxone: Virtueller HTTP-Eingang</h2>
  <p>Der Miniserver fragt die Werte selbst ab. Vorlage herunterladen und in Loxone Config unter <em>Virtuelle Eingänge → Vorlage importieren</em> einlesen, oder manuell anlegen:</p>
  <div class="ak-form">
    <label>URL <input type="text" data-role="none" readonly value="<?= h($api) ?>?format=loxone" onclick="this.select()"></label>
    <p class="ak-sub">Abfragezyklus z. B. 300 s. Befehlserkennung je Wert: <code>name=\v</code> (z. B. <code>restabfall_tage=\v</code>).</p>
    <div><a class="ak-btn ak-primary" data-role="none" data-ajax="false" href="ajax.php?action=template">Vorlage VI_Abfallkalender.xml herunterladen</a></div>
  </div>
  <p>Texte (z. B. „Morgen: Restabfall“) kann ein virtueller HTTP-Eingang nicht übernehmen – dafür MQTT (unten) oder <code><?= h($api) ?>?get=morgen_text</code> verwenden.</p>

<?php if (empty($cfg['view_disabled'])): ?>
  <h2 class="ak-h">Anzeige in der Loxone App</h2>
  <div class="ak-form">
    <p class="ak-sub" style="margin:0">Kompakte Seite nur mit den nächsten Abholungen – Adresse beim Baustein <em>Webseite</em> eintragen. Das Handy muss den LoxBerry erreichen (Heimnetz oder VPN).
       Hell/Dunkel richtet sich nach dem Gerät. Nur ein Ort: <code>&amp;ort=zuhause</code> bzw. die Kennung des Standorts anhängen.</p>
    <div class="ak-share-row">
      <input type="text" readonly id="ak-compact-url" value="<?= h($viewUrl) ?>&amp;ansicht=kompakt" aria-label="Adresse der kompakten Ansicht">
      <button type="button" data-role="none" class="ak-btn ak-primary" id="ak-compact-copy">Adresse kopieren</button>
      <a class="ak-btn" data-role="none" data-ajax="false" href="<?= h($viewUrl) ?>&amp;ansicht=kompakt" target="_blank" rel="noopener">Öffnen</a>
    </div>
  </div>
<?php endif; ?>

  <h2 class="ak-h">UDP an den Miniserver</h2>
<?php
  $gen = ak_json(LBHOMEDIR . '/config/system/general.json');
  $mslist = isset($gen['Miniserver']) && is_array($gen['Miniserver']) ? $gen['Miniserver'] : array();
?>
  <form class="ak-form" id="ak-udp" onsubmit="return false">
    <p class="ak-sub" style="margin:0">Der LoxBerry schickt die Zahlenwerte an einen <em>virtuellen UDP-Eingang</em> – sofort bei jeder Änderung, ohne Abfragezyklus, und stündlich alles erneut.
       Ein Datenpaket je Wert: <code>restabfall_tage=3</code> (Befehlserkennung <code>restabfall_tage=\v</code>). Texte gehen nur über MQTT.</p>
    <label class="ak-check"><input type="checkbox" data-role="none" name="udp_enabled" value="1" <?= !empty($cfg['udp_enabled']) ? 'checked' : '' ?>> UDP senden</label>
    <div class="ak-row">
      <label>Miniserver
        <select data-role="none" name="udp_ms">
<?php $msSel = (string)$cfg['udp_ms']; $found = false;
      foreach ($mslist as $num => $ms): $low = array_change_key_case(is_array($ms) ? $ms : array(), CASE_LOWER);
        $sel = ((string)$num === $msSel); $found = $found || $sel; ?>
          <option value="<?= h($num) ?>" <?= $sel ? 'selected' : '' ?>><?= h((isset($low['name']) ? $low['name'] : 'Miniserver ' . $num) . ' (' . (isset($low['ipaddress']) ? $low['ipaddress'] : '?') . ')') ?></option>
<?php endforeach; ?>
          <option value="__ip" <?= !$found && $msSel !== '' ? 'selected' : '' ?>>andere Adresse …</option>
        </select>
      </label>
      <label id="ak-udp-ip-wrap" <?= $found || $msSel === '' ? 'hidden' : '' ?>>Adresse <input type="text" data-role="none" name="udp_ip" value="<?= h($found ? '' : $msSel) ?>" placeholder="192.168.1.10"></label>
      <label>UDP-Port <input type="number" data-role="none" name="udp_port" min="1" max="65535" value="<?= (int)$cfg['udp_port'] ?: '' ?>" placeholder="z. B. 7060"></label>
      <label>Präfix (optional) <input type="text" data-role="none" name="udp_prefix" maxlength="30" value="<?= h($cfg['udp_prefix']) ?>" placeholder="leer"></label>
    </div>
    <div id="ak-udp-check" class="ak-udp-check" aria-live="polite"></div>
    <div class="ak-row">
      <button type="button" data-role="none" class="ak-btn ak-primary" id="ak-udp-save">Speichern</button>
      <button type="button" data-role="none" class="ak-btn" id="ak-udp-suggest">Freien Port vorschlagen</button>
      <button type="button" data-role="none" class="ak-btn" id="ak-udp-test">Jetzt alle Werte senden</button>
      <a class="ak-btn" data-role="none" data-ajax="false" href="ajax.php?action=template_udp">Vorlage VIU_Abfallkalender.xml</a>
    </div>
    <details><summary>Bekannte UDP-Ports auf diesem LoxBerry</summary><div id="ak-udp-known" class="ak-sub">wird geladen …</div></details>
  </form>

  <h2 class="ak-h">MQTT</h2>
  <div class="ak-form" id="ak-mq">
    <p class="ak-mqflow"><span>Abfallkalender</span> → <span>LoxBerry (MQTT-Gateway)</span> → <span>Miniserver</span></p>
<?php if (empty($cfg['mqtt_enabled'])): ?>
    <div class="ak-msg ak-err" style="margin:0">MQTT senden ist ausgeschaltet. <a href="index.php?tab=settings" data-ajax="false">Unter „Einstellungen“ einschalten</a>.</div>
<?php endif; ?>
    <p class="ak-sub" style="margin:0">Das Plugin schickt alle Werte an den MQTT-Broker des LoxBerry: Topic <code><?= h($cfg['topic']) ?>/…</code>, retained, nur bei Änderung.
       Das MQTT-Gateway des LoxBerry gibt die <b>abonnierten</b> Werte an den Miniserver weiter.
       <button type="button" data-role="none" class="ak-btn" id="ak-mqtt-test" style="padding:3px 10px">MQTT testen</button></p>
    <div id="ak-mq-body" aria-live="polite"><p class="ak-sub">wird geladen …</p></div>
  </div>

  <h2 class="ak-h">Kalender-Abo (Handy/PC)</h2>
  <div class="ak-form"><label>iCal-Adresse <input type="text" data-role="none" readonly value="<?= h($api) ?>?format=ics" onclick="this.select()"></label></div>

  <h2 class="ak-h">Aktuelle Werte</h2>
  <table class="ak-table ak-vals">
    <tr><th>Name</th><th>MQTT-Topic</th><th>Wert</th></tr>
<?php
  $slugs = isset($vf['slugs']) ? $vf['slugs'] : array();
  $vtopics = isset($vf['topics']) && is_array($vf['topics']) ? $vf['topics'] : array();
  usort($slugs, function ($a, $b) { return strlen($b) - strlen($a); });
  foreach ($vals as $k => $v):
    if (isset($vtopics[$k])) $topic = $vtopics[$k];
    else {
      $topic = $cfg['topic'] . '/' . $k;
      foreach ($slugs as $s) if (strpos($k, $s . '_') === 0) { $topic = $cfg['topic'] . '/' . $s . '/' . substr($k, strlen($s) + 1); break; }
    }
?>
    <tr><td><code><?= h($k) ?></code></td><td><code><?= h($topic) ?></code></td><td><?= h(is_bool($v) ? ($v ? 1 : 0) : $v) ?></td></tr>
<?php endforeach; ?>
  </table>
  <p class="ak-sub"><code>*_tage</code>: Tage bis zur Abfuhr (0 = heute) · <code>*_morgen</code>/<code>*_heute</code>: 1/0 · <code>*_erinnerung</code>: 1 am Vortag ab <?= (int)$cfg['reminder_hour'] ?> Uhr bis zum Abfuhrtag <?= (int)$cfg['reminder_end_hour'] ?> Uhr ·
     <code>*_lox</code> / <code>*_naechste_lox</code>: Loxone-Zeitwert (Sekunden seit 1.1.2009) · <code>asz_*_offen</code>, <code>kompost_*_offen</code>: 1 = jetzt geöffnet</p>

<?php elseif ($tab === 'settings'): ?>
  <h2 class="ak-h">Einstellungen</h2>
  <form class="ak-form" id="ak-settings" onsubmit="return false">
    <div class="ak-row">
      <label>Termine neu laden alle (Stunden) <input type="number" data-role="none" name="refresh_hours" min="1" max="168" value="<?= (int)$cfg['refresh_hours'] ?>"></label>
      <label>Erinnerung am Vortag ab (Uhr) <input type="number" data-role="none" name="reminder_hour" min="0" max="23" value="<?= (int)$cfg['reminder_hour'] ?>"></label>
      <label>… bis am Abfuhrtag (Uhr) <input type="number" data-role="none" name="reminder_end_hour" min="0" max="24" value="<?= (int)$cfg['reminder_end_hour'] ?>"></label>
    </div>
    <div class="ak-row">
      <label class="ak-check"><input type="checkbox" data-role="none" name="mqtt_enabled" value="1" <?= !empty($cfg['mqtt_enabled']) ? 'checked' : '' ?>> MQTT senden</label>
      <label>MQTT-Topic <input type="text" data-role="none" name="topic" value="<?= h($cfg['topic']) ?>"></label>
      <label>Log-Level <select data-role="none" name="loglevel">
        <option <?= $cfg['loglevel'] !== 'DEBUG' ? 'selected' : '' ?>>INFO</option><option <?= $cfg['loglevel'] === 'DEBUG' ? 'selected' : '' ?>>DEBUG</option></select></label>
    </div>
    <fieldset><legend>Abfallarten anzeigen &amp; ausgeben</legend>
<?php foreach ($types as $slug => $name): ?>
      <label class="ak-check"><input type="checkbox" data-role="none" name="show" value="<?= h($slug) ?>" <?= in_array($slug, $hidden, true) ? '' : 'checked' ?>> <?= h($name) ?></label>
<?php endforeach; ?>
    </fieldset>
    <div><button type="button" data-role="none" class="ak-btn ak-primary" id="ak-save-settings">Speichern</button></div>
  </form>

  <h2 class="ak-h">Kalender per E-Mail</h2>
  <form class="ak-form" id="ak-mail" onsubmit="return false">
<?php if (!$lbMail['active']): ?>
    <div class="ak-msg ak-err" style="margin:0">Im LoxBerry ist noch kein Mailserver eingerichtet: <a href="/admin/system/mailserver.cgi" data-ajax="false">Einstellungen → Mailserver</a>. Das Plugin verwendet diesen Mailserver (keine eigenen Zugangsdaten).</div>
<?php endif; ?>
    <label>Empfänger (mehrere mit Komma trennen)
      <input type="text" data-role="none" name="to" value="<?= h($mailCfg['to']) ?>" placeholder="<?= h($lbMail['to'] ?: 'name@example.at') ?>">
    </label>
    <p class="ak-sub" style="margin:0">Leer = Empfänger aus den LoxBerry-Mail-Einstellungen<?= $lbMail['to'] ? ' (' . h($lbMail['to']) . ')' : '' ?>.</p>
    <div class="ak-row">
      <label>Kalender automatisch senden
        <select data-role="none" name="auto">
          <option value="off" <?= $mailCfg['auto'] === 'off' ? 'selected' : '' ?>>nein, nur von Hand</option>
          <option value="new" <?= $mailCfg['auto'] === 'new' ? 'selected' : '' ?>>wenn neue Termine dazukommen</option>
          <option value="monthly" <?= $mailCfg['auto'] === 'monthly' ? 'selected' : '' ?>>monatlich</option>
          <option value="weekly" <?= $mailCfg['auto'] === 'weekly' ? 'selected' : '' ?>>wöchentlich</option>
        </select>
      </label>
      <label class="ak-check"><input type="checkbox" data-role="none" name="reminder" value="1" <?= !empty($mailCfg['reminder']) ? 'checked' : '' ?>> Erinnerung per E-Mail am Vortag ab <?= (int)$cfg['reminder_hour'] ?> Uhr</label>
    </div>
    <p class="ak-sub" style="margin:0">Automatische Mails nur zwischen 7 und 21 Uhr, höchstens <?= 4 ?> pro Tag. Nach einem Fehler wird frühestens nach 6 Stunden erneut versucht.
<?php if (!empty($mailState['last'])): ?>
      Zuletzt: <?= h($mailState['last']['what']) ?> am <?= h(date('d.m.Y H:i', (int)$mailState['last']['ts'])) ?> an <?= h(implode(', ', (array)$mailState['last']['to'])) ?>.
<?php endif; ?>
<?php if (!empty($mailState['last_error']['error']) && (empty($mailState['last']) || $mailState['last_error']['ts'] > $mailState['last']['ts'])): ?>
      <span class="ak-state err">Letzter Fehler (<?= h(date('d.m.Y H:i', (int)$mailState['last_error']['ts'])) ?>): <?= h($mailState['last_error']['error']) ?></span>
<?php endif; ?></p>
    <div class="ak-row">
      <button type="button" data-role="none" class="ak-btn ak-primary" id="ak-mail-save">Speichern</button>
      <button type="button" data-role="none" class="ak-btn" id="ak-mail-now" <?= $lbMail['active'] ? '' : 'disabled' ?>>Jetzt senden</button>
    </div>
  </form>

  <h2 class="ak-h">Log</h2>
  <button type="button" data-role="none" class="ak-btn" id="ak-log-btn">Log anzeigen</button>
  <pre id="ak-log" class="ak-log" hidden></pre>
<?php endif; ?>
</div>
<div id="ak-toast" role="status"></div>
<script>
const AK_SRCS = <?php $srcs = array('zuhause' => (object)$src);
foreach ((is_array($cfg['locations']) ? $cfg['locations'] : array()) as $l) if (is_array($l) && !empty($l['id'])) $srcs[$l['id']] = (object)(isset($l['source']) && is_array($l['source']) ? $l['source'] : array());
echo json_encode($srcs, JSON_HEX_TAG | JSON_HEX_AMP); ?>;
const AK_GKZ = <?= json_encode((string)$cfg['gkz'], JSON_HEX_TAG | JSON_HEX_AMP) ?>;
const AK_TYPES = <?= json_encode(array_keys($types), JSON_HEX_TAG | JSON_HEX_AMP) ?>;
</script>
<script src="ui.js?v=<?= h(@filemtime(__DIR__ . '/ui.js')) ?>"></script>
<?php
LBWeb::lbfooter();
?>
