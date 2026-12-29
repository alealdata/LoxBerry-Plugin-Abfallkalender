<?php
// Public read-only interface (no LoxBerry login): waste pickups + opening hours
//   api.php?format=loxone        key=value lines for a Loxone virtual HTTP input (numbers only)
//   api.php?format=json          all values + facilities as JSON
//   api.php?format=ics           calendar subscription (all-day events)
//   api.php?get=morgen_text      a single value as plain text
require_once "loxberry_system.php";

function ak_read($path) {
    $d = json_decode((string)@file_get_contents($path), true);
    return is_array($d) ? $d : array();
}
$vf = ak_read(LBPLOGDIR . '/values.json');
$vals = isset($vf['values']) ? $vf['values'] : array();
$format = isset($_GET['format']) && is_string($_GET['format']) ? $_GET['format'] : 'loxone';

if (isset($_GET['get']) && is_string($_GET['get'])) {
    header('Content-Type: text/plain; charset=utf-8');
    if (!array_key_exists($_GET['get'], $vals)) { http_response_code(404); echo 'unbekannt'; exit; }
    echo $vals[$_GET['get']];
    exit;
}

if ($format === 'json') {
    header('Content-Type: application/json; charset=utf-8');
    $facs = array();
    foreach (isset($vf['facilities']) ? $vf['facilities'] : array() as $f) {
        if (empty($f['enabled'])) continue;
        $facs[] = array('id' => $f['id'], 'name' => $f['name'], 'address' => $f['address'], 'phone' => $f['phone'],
                        'hours' => $f['hours'], 'status' => $f['status']);
    }
    echo json_encode(array('values' => $vals, 'facilities' => $facs), JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    exit;
}

if ($format === 'ics') {
    $cfg = ak_read(LBPCONFIGDIR . '/abfall.json');
    // &ort=arbeit: calendar of a further location (own pickup source), default home
    $ort = isset($_GET['ort']) && is_string($_GET['ort']) && preg_match('/^[a-z0-9_]{1,30}$/', $_GET['ort']) && $_GET['ort'] !== 'zuhause' ? $_GET['ort'] : '';
    $placeName = '';
    if ($ort !== '') {
        foreach ((isset($cfg['locations']) && is_array($cfg['locations']) ? $cfg['locations'] : array()) as $l) {
            if (is_array($l) && isset($l['id']) && $l['id'] === $ort) $placeName = (!empty($l['name']) ? $l['name'] : $ort) . (!empty($l['gemeinde']) ? ' ' . $l['gemeinde'] : '');
        }
        if ($placeName === '') { http_response_code(404); header('Content-Type: text/plain; charset=utf-8'); echo 'Ort unbekannt'; exit; }
    }
    $ev = ak_read(LBPDATADIR . ($ort !== '' ? '/events_' . $ort . '.json' : '/events.json'));
    $hidden = isset($cfg['hidden']) ? $cfg['hidden'] : array();
    $rh = isset($cfg['reminder_hour']) ? (int)$cfg['reminder_hour'] : 18;
    // Outlook & co: &download=1 (file to import), &arten=restabfall,bioabfall (only these), &erinnerung=0 / 6..23 (hour on the day before)
    $only = isset($_GET['arten']) && is_string($_GET['arten']) && $_GET['arten'] !== ''
        ? array_filter(explode(',', strtolower($_GET['arten'])), function ($s) { return preg_match('/^[a-z0-9_]{1,30}$/', $s); }) : null;
    if (isset($_GET['erinnerung']) && is_string($_GET['erinnerung']) && preg_match('/^\d{1,2}$/', $_GET['erinnerung'])) {
        $rh = (int)$_GET['erinnerung'];
    }
    $alarm = $rh >= 1 && $rh <= 23;
    $esc = function ($s) { return str_replace(array('\\', ';', ',', "\n"), array('\\\\', '\;', '\,', '\n'), $s); };
    $slug = function ($s) {
        $s = mb_strtolower(trim($s), 'UTF-8');
        $s = strtr($s, array('ä' => 'ae', 'ö' => 'oe', 'ü' => 'ue', 'ß' => 'ss'));
        return substr(trim(preg_replace('/[^a-z0-9]+/', '_', $s), '_'), 0, 30);
    };
    $cal = 'Abfallkalender' . ($ort !== '' ? ' ' . $placeName : (!empty($cfg['gemeinde']) ? ' ' . $cfg['gemeinde'] : ''));
    $lines = array('BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//LoxBerry//Abfallkalender//DE', 'CALSCALE:GREGORIAN',
                   'METHOD:PUBLISH',                                  // Outlook: import as calendar items, not as invitations
                   'X-WR-CALNAME:' . $esc($cal), 'X-WR-TIMEZONE:Europe/Vienna',
                   'REFRESH-INTERVAL;VALUE=DURATION:PT12H', 'X-PUBLISHED-TTL:PT12H');
    $stamp = gmdate('Ymd\THis\Z');
    foreach (isset($ev['events']) ? $ev['events'] : array() as $e) {
        $s = $slug($e['name']);
        if (in_array($s, $hidden, true) || ($only !== null && !in_array($s, $only, true))) continue;
        if ($e['date'] < date('Y-m-d', strtotime('-30 days'))) continue;
        $d = str_replace('-', '', $e['date']);
        $next = date('Ymd', strtotime($e['date'] . ' +1 day'));
        $lines[] = 'BEGIN:VEVENT';
        $lines[] = 'UID:' . $d . '-' . $s . '@abfallkalender.loxberry';
        $lines[] = 'DTSTAMP:' . $stamp;
        $lines[] = 'DTSTART;VALUE=DATE:' . $d;
        $lines[] = 'DTEND;VALUE=DATE:' . $next;
        $lines[] = 'SUMMARY:' . $esc($e['name']);
        $lines[] = 'CATEGORIES:Abfall';
        $lines[] = 'TRANSP:TRANSPARENT';                                // Outlook: shown as "frei"
        $lines[] = 'X-MICROSOFT-CDO-BUSYSTATUS:FREE';
        $lines[] = 'X-MICROSOFT-CDO-ALLDAYEVENT:TRUE';
        if ($alarm) {
            $lines[] = 'BEGIN:VALARM';
            $lines[] = 'ACTION:DISPLAY';
            $lines[] = 'DESCRIPTION:' . $esc('Morgen: ' . $e['name']);
            $lines[] = 'TRIGGER:-PT' . (24 - $rh) . 'H';
            $lines[] = 'END:VALARM';
        }
        $lines[] = 'END:VEVENT';
    }
    $lines[] = 'END:VCALENDAR';
    // fold lines longer than 75 octets (RFC 5545; Outlook is strict)
    $out = '';
    foreach ($lines as $l) {
        while (strlen($l) > 75) {
            $cut = 75;
            while ($cut > 1 && (ord($l[$cut]) & 0xC0) === 0x80) $cut--;      // never inside a UTF-8 character
            $out .= substr($l, 0, $cut) . "\r\n ";
            $l = substr($l, $cut);
        }
        $out .= $l . "\r\n";
    }
    header('Content-Type: text/calendar; charset=utf-8');
    $fnPart = $ort !== '' ? $placeName : (!empty($cfg['gemeinde']) ? $cfg['gemeinde'] : '');
    $fn = 'abfallkalender' . ($fnPart !== '' ? '-' . preg_replace('/[^a-z0-9]+/', '-', $slug($fnPart)) : '') . '.ics';
    header('Content-Disposition: ' . (!empty($_GET['download']) ? 'attachment' : 'inline') . '; filename="' . $fn . '"');
    echo $out;
    exit;
}

// loxone: numbers only (virtual HTTP input cannot take texts)
header('Content-Type: text/plain; charset=utf-8');
foreach ($vals as $k => $v) {
    if (is_int($v) || is_float($v)) echo $k . '=' . $v . "\n";
}
