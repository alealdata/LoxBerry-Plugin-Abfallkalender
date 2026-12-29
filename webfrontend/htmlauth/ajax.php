<?php
// AJAX actions of the web UI (behind the LoxBerry login)
require_once "common.php";

function p($k, $d = '') {
    return isset($_POST[$k]) && is_string($_POST[$k]) ? trim($_POST[$k]) : $d;
}
function reply($a) {
    header('Content-Type: application/json; charset=utf-8');
    echo json_encode($a, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    exit;
}

$action = isset($_REQUEST['action']) && is_string($_REQUEST['action']) ? $_REQUEST['action'] : '';

// ---- Loxone template (GET download)
if ($action === 'template') {
    $v = ak_json(AK_VALUES);
    $vals = isset($v['values']) ? $v['values'] : array();
    $host = preg_replace('/[^A-Za-z0-9.:\[\]-]/', '', $_SERVER['HTTP_HOST']);
    $url = 'http://' . $host . '/plugins/' . basename(LBPHTMLDIR) . '/api.php?format=loxone';
    $x = "<?xml version=\"1.0\" encoding=\"utf-8\"?>\n";
    $x .= '<VirtualInHttp Title="Abfallkalender" Comment="LoxBerry Plugin Abfallkalender" Address="' . h($url) . '" PollingTime="300">' . "\n";
    foreach ($vals as $k => $val) {
        if (!is_int($val) && !is_float($val)) continue;      // virtual HTTP inputs only take numbers
        $title = ucfirst(str_replace('_', ' ', $k));
        $x .= "\t" . '<VirtualInHttpCmd Title="' . h($title) . '" Comment="" Check="' . h($k) . '=\v" Signed="true" Analog="true" '
            . 'SourceValLow="0" DestValLow="0" SourceValHigh="100" DestValHigh="100" DefVal="0" MinVal="-2147483648" MaxVal="2147483647"/>' . "\n";
    }
    $x .= "</VirtualInHttp>\n";
    header('Content-Type: application/xml; charset=utf-8');
    header('Content-Disposition: attachment; filename="VI_Abfallkalender.xml"');
    echo $x;
    exit;
}

// ---- Loxone template for the virtual UDP input (GET download)
if ($action === 'template_udp') {
    $cfg = ak_config();
    $v = ak_json(AK_VALUES);
    $vals = isset($v['values']) ? $v['values'] : array();
    $port = isset($cfg['udp_port']) ? (int)$cfg['udp_port'] : 0;
    $pre = isset($cfg['udp_prefix']) && trim($cfg['udp_prefix']) !== '' ? trim($cfg['udp_prefix']) . ' ' : '';
    $x = "<?xml version=\"1.0\" encoding=\"utf-8\"?>\r\n";
    $x .= '<VirtualInUdp Title="Abfallkalender" Comment="LoxBerry Plugin Abfallkalender" Address="" Port="' . ($port ?: '') . '">' . "\r\n";
    foreach ($vals as $k => $val) {
        if (!is_int($val) && !is_float($val)) continue;
        $x .= "\t" . '<VirtualInUdpCmd Title="' . h(ucfirst(str_replace('_', ' ', $k))) . '" Comment="" Address="" Check="' . h($pre . $k) . '=\v" '
            . 'Signed="true" Analog="true" SourceValLow="0" DestValLow="0" SourceValHigh="100" DestValHigh="100" DefVal="0" '
            . 'MinVal="-2147483648" MaxVal="2147483647"/>' . "\r\n";
    }
    $x .= "</VirtualInUdp>\r\n";
    header('Content-Type: application/xml; charset=utf-8');
    header('Content-Disposition: attachment; filename="VIU_Abfallkalender.xml"');
    echo $x;
    exit;
}

// ---- Loxone template: values of the MQTT gateway to a virtual UDP input (GET download)
if ($action === 'template_mqtt') {
    $r = ak_cli('mqtt-template');
    if (empty($r['ok'])) {
        header('Content-Type: text/plain; charset=utf-8');
        echo isset($r['error']) ? $r['error'] : 'Fehler';
        exit;
    }
    header('Content-Type: application/xml; charset=utf-8');
    header('Content-Disposition: attachment; filename="VIU_Abfallkalender_MQTT.xml"');
    echo $r['xml'];
    exit;
}

// ---- cheap: has anything changed for the subscriptions? (no Python start)
if ($action === 'mqtt_stamp') {
    $m = array();
    foreach (array(AK_CFG, LBHOMEDIR . '/config/system/mqttgateway.json', LBHOMEDIR . '/config/system/subscriptions.json', LBHOMEDIR . '/config/system/general.json') as $f) {
        clearstatcache(true, $f);
        $m[] = @filemtime($f) . ':' . @filesize($f);
    }
    reply(array('ok' => true, 'stamp' => md5(implode('|', $m))));
}

if ($_SERVER['REQUEST_METHOD'] !== 'POST') reply(array('ok' => false, 'error' => 'POST erforderlich'));

function udp_ms_value() {
    $ms = p('udp_ms');
    if ($ms === '__ip') $ms = p('udp_ip');
    return preg_match('/^[A-Za-z0-9.\-:]{1,100}$/', $ms) ? $ms : '';
}

switch ($action) {
    // ---- place and source (whole Austria)
    case 'gemeinde_search':
        reply(ak_cli('search', array('q' => mb_substr(p('q'), 0, 60))));

    case 'set_place':
        if (!preg_match('/^\d{5}$/', p('gkz'))) reply(array('ok' => false, 'error' => 'Ungültige Gemeindekennziffer'));
        reply(ak_cli('set-place', array('gkz' => p('gkz'))));

    case 'detect':
        $cfg = ak_config();
        $loc = preg_match('/^[a-z0-9_]{1,30}$/', p('loc')) && p('loc') !== 'zuhause' ? p('loc') : '';
        reply(ak_cli('detect', $loc !== '' ? array('loc' => $loc) : array('gkz' => preg_match('/^\d{5}$/', p('gkz')) ? p('gkz') : (isset($cfg['gkz']) ? $cfg['gkz'] : ''))));

    case 'probe_url':
        if (!preg_match('#^(https?|webcal)://#i', p('url'))) reply(array('ok' => false, 'error' => 'Adresse muss mit https://, http:// oder webcal:// beginnen'));
        reply(ak_cli('probe-url', array('url' => p('url'))));

    case 'zw_addresses':
        if (!preg_match('#^https://[a-z0-9.\-]+\.zerowaste\.io$#', p('base')) || !preg_match('/^\d{5}$/', p('gkz')))
            reply(array('ok' => false, 'error' => 'Ungültige Anfrage'));
        reply(ak_cli('zw-addresses', array('base' => p('base'), 'gkz' => p('gkz'), 'parent' => preg_match('/^\d+$/', p('parent')) ? p('parent') : null)));

    case 'uv_addresses':
        if (!preg_match('/^4\d{4}$/', p('gkz'))) reply(array('ok' => false, 'error' => 'Ungültige Anfrage'));
        reply(ak_cli('uv-addresses', array('gkz' => p('gkz'), 'street' => preg_match('/^\d+$/', p('street')) ? p('street') : null)));

    case 'uv_calendar':
    case 'vb_step':
        $src = isset($_POST['source']) && is_string($_POST['source']) ? $_POST['source'] : '';
        if (strlen($src) > 2000 || !is_array(json_decode($src, true))) reply(array('ok' => false, 'error' => 'Ungültige Anfrage'));
        reply(ak_cli($action === 'vb_step' ? 'vb-step' : 'uv-calendar', array('json' => $src)));

    case 'set_source':
        $src = isset($_POST['source']) && is_string($_POST['source']) ? $_POST['source'] : '';
        if (strlen($src) > 4000 || !is_array(json_decode($src, true))) reply(array('ok' => false, 'error' => 'Ungültige Quelle'));
        $new = p('new') === '1';
        $loc = preg_match('/^[a-z0-9_]{1,30}$/', p('loc')) ? p('loc') : 'zuhause';
        reply(ak_cli('set-source', array('json' => $src, 'loc' => $new ? null : $loc, 'new' => $new ? '1' : null, 'name' => $new ? mb_substr(p('name'), 0, 40) : null,
                                         'gkz' => preg_match('/^\d{5}$/', p('gkz')) ? p('gkz') : null)));

    case 'geocode':
        if (mb_strlen(p('q')) < 3) reply(array('ok' => false, 'error' => 'Bitte eine Adresse eingeben'));
        reply(ak_cli('geocode', array('q' => mb_substr(p('q'), 0, 200))));

    case 'set_center':
        $mode = in_array(p('mode'), array('gemeinde', 'address', 'manual'), true) ? p('mode') : 'manual';
        reply(ak_cli('set-center', array('mode' => $mode, 'loc' => preg_match('/^[a-z0-9_]{1,30}$/', p('loc')) ? p('loc') : 'zuhause', 'lat' => p('lat'), 'lon' => p('lon'), 'label' => mb_substr(p('label'), 0, 200))));

    case 'mail_send':
        if (mb_strlen(p('to')) > 500) reply(array('ok' => false, 'error' => 'Zu viele Empfänger'));
        reply(ak_cli('mail-send', array('to' => p('to') !== '' ? p('to') : null)));

    case 'mail_settings':
        $m = array('to' => mb_substr(p('to'), 0, 500), 'auto' => p('auto'), 'reminder' => p('reminder') === '1');
        reply(ak_cli('mail-settings', array('json' => json_encode($m, JSON_UNESCAPED_UNICODE))));

    case 'set_location':
        $loc = array('id' => preg_match('/^[a-z0-9_]{1,30}$/', p('id')) ? p('id') : '', 'name' => mb_substr(p('name'), 0, 40),
                     'radius_km' => (int)p('km'), 'label' => mb_substr(p('label'), 0, 200));
        if (preg_match('/^\d{5}$/', p('gkz'))) $loc['gkz'] = p('gkz');
        if (p('lat') !== '' && p('lon') !== '') { $loc['lat'] = (float)str_replace(',', '.', p('lat')); $loc['lon'] = (float)str_replace(',', '.', p('lon')); }
        reply(ak_cli('set-location', array('json' => json_encode($loc, JSON_UNESCAPED_UNICODE))));

    case 'delete_location':
        if (!preg_match('/^[a-z0-9_]{1,30}$/', p('id'))) reply(array('ok' => false, 'error' => 'Ort unbekannt'));
        reply(ak_cli('delete-location', array('id' => p('id'))));

    case 'set_radius':
        reply(ak_cli('set-radius', array('km' => (string)(int)p('km', '15'), 'osm' => p('osm') === '1' ? '1' : '0')));

    case 'discover':
        reply(ak_cli('refresh-hours'));

    case 'search_status':
        $lock = LBPLOGDIR . '/discover.running';
        $running = file_exists($lock) && time() - filemtime($lock) < 600;
        $s = ak_json(LBPDATADIR . '/sites.json');
        reply(array('ok' => true, 'running' => $running, 'ts' => isset($s['ts']) ? $s['ts'] : 0,
                    'count' => isset($s['items']) ? count($s['items']) : 0, 'errors' => isset($s['errors']) ? $s['errors'] : array()));

    case 'addresses':
        $url = p('page_url');
        if (!preg_match('#^https?://#i', $url)) reply(array('ok' => false, 'error' => 'Adresse muss mit http:// oder https:// beginnen'));
        reply(ak_cli('addresses', array('url' => $url)));

    case 'save_settings':
        $cfg = ak_config();
        $cfg['refresh_hours'] = max(1, min(168, (int)p('refresh_hours', '12')));
        $cfg['reminder_hour'] = max(0, min(23, (int)p('reminder_hour', '18')));
        $cfg['reminder_end_hour'] = max(0, min(24, (int)p('reminder_end_hour', '9')));
        $cfg['mqtt_enabled'] = p('mqtt_enabled') === '1';
        $topic = trim(p('topic', 'abfall'), '/');
        if (!preg_match('#^[A-Za-z0-9_\-/]{1,60}$#', $topic)) reply(array('ok' => false, 'error' => 'Ungültiges MQTT-Topic'));
        $cfg['topic'] = $topic;
        $hidden = isset($_POST['hidden']) && is_array($_POST['hidden']) ? $_POST['hidden'] : array();
        $cfg['hidden'] = array_values(array_filter($hidden, function ($s) { return is_string($s) && preg_match('/^[a-z0-9_]{1,30}$/', $s); }));
        $cfg['loglevel'] = p('loglevel') === 'DEBUG' ? 'DEBUG' : 'INFO';
        if (!ak_save_config($cfg)) reply(array('ok' => false, 'error' => 'Konfiguration nicht gespeichert'));
        $r = ak_cli('cron');
        reply(array('ok' => !empty($r['ok']), 'error' => isset($r['error']) ? $r['error'] : ''));

    case 'save_facility':
        if (p('url') !== '' && !preg_match('#^https?://#i', p('url'))) reply(array('ok' => false, 'error' => 'Seite muss mit http:// oder https:// beginnen'));
        reply(ak_cli('set-facility', array(
            'id' => p('id'), 'enabled' => p('enabled') === '1' ? '1' : '0', 'auto' => p('auto') === '1' ? '1' : '0',
            'info' => p('info'), 'url' => p('url'), 'hours' => p('auto') === '1' ? null : p('hours'))));

    case 'save_hours_update':
        $cfg = ak_config();
        $cfg['hours_update'] = p('hours_update') === 'monthly' ? 'monthly' : 'weekly';
        if (!ak_save_config($cfg)) reply(array('ok' => false, 'error' => 'Konfiguration nicht gespeichert'));
        ak_cli('cron');
        reply(array('ok' => true));

    case 'udp_check':
        $port = p('udp_port');
        reply(ak_cli('udp-check', array('port' => preg_match('/^\d{1,5}$/', $port) ? $port : '0', 'ms' => udp_ms_value())));

    case 'save_udp':
        $cfg = ak_config();
        $port = (int)p('udp_port');
        $ms = udp_ms_value();
        $on = p('udp_enabled') === '1';
        if ($on && ($port < 1 || $port > 65535)) reply(array('ok' => false, 'error' => 'Bitte einen UDP-Port 1–65535 angeben'));
        if ($on && $ms === '') reply(array('ok' => false, 'error' => 'Bitte Miniserver bzw. Adresse angeben'));
        $prefix = p('udp_prefix');
        if (!preg_match('/^[A-Za-z0-9_\-\/]{0,30}$/', $prefix)) reply(array('ok' => false, 'error' => 'Präfix: nur Buchstaben, Ziffern, _ - /'));
        $cfg['udp_enabled'] = $on;
        $cfg['udp_port'] = $port > 0 && $port < 65536 ? $port : 0;
        $cfg['udp_ms'] = $ms;
        $cfg['udp_prefix'] = $prefix;
        if (!ak_save_config($cfg)) reply(array('ok' => false, 'error' => 'Konfiguration nicht gespeichert'));
        $r = $on ? ak_cli('udp-test') : array('ok' => true);
        reply($r);

    case 'udp_test':
        reply(ak_cli('udp-test'));

    case 'refresh_hours':
        reply(ak_cli('refresh-hours'));

    case 'view_key':           // new link: the old one stops working
        $cfg = ak_config();
        $cfg['view_key'] = bin2hex(random_bytes(9));
        reply(array('ok' => ak_save_config($cfg)));

    case 'view_enable':
        $cfg = ak_config();
        $cfg['view_disabled'] = p('on') !== '1';
        reply(array('ok' => ak_save_config($cfg)));

    case 'reset_facility':
        reply(ak_cli('reset-facility', array('id' => p('id'))));

    case 'refresh':
        reply(ak_cli('refresh'));

    case 'mqtt_test':
        reply(ak_cli('mqtt-test'));

    case 'mqtt_subs':                   // compare with the MQTT gateway, values with topics and Loxone names
        reply(ak_cli('mqtt-subs'));

    case 'mqtt_subs_set':
        $keys = isset($_POST['keys']) && is_array($_POST['keys']) ? $_POST['keys'] : array();
        $keys = array_values(array_filter($keys, function ($k) { return is_string($k) && preg_match('/^[a-z0-9_]{1,80}$/', $k); }));
        if (count($keys) > 2000) reply(array('ok' => false, 'error' => 'Zu viele Werte'));
        $sel = array('mode' => p('mode') === 'pick' ? 'pick' : 'all', 'keys' => $keys);
        reply(ak_cli('mqtt-subs-set', array('json' => json_encode($sel, JSON_UNESCAPED_UNICODE))));

    case 'log':
        $lines = @file(AK_LOG, FILE_IGNORE_NEW_LINES);
        reply(array('ok' => true, 'log' => $lines ? implode("\n", array_slice($lines, -200)) : '(leer)'));
}
reply(array('ok' => false, 'error' => 'Unbekannte Aktion'));
