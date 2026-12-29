<?php
// Shared helpers for the Abfallkalender web frontend
require_once "loxberry_system.php";

define('AK_CFG', LBPCONFIGDIR . '/abfall.json');
define('AK_EVENTS', LBPDATADIR . '/events.json');
define('AK_VALUES', LBPLOGDIR . '/values.json');
define('AK_PY', LBPBINDIR . '/abfall.py');
define('AK_LOG', LBPLOGDIR . '/abfall.log');

function ak_json($path, $default = array()) {
    for ($i = 0; $i < 5; $i++) {
        $raw = @file_get_contents($path);
        if ($raw === false) return $default;
        $d = json_decode($raw, true);
        if (is_array($d)) return $d;
        usleep(100000);       // file is being replaced right now
    }
    return $default;
}

function ak_config() {
    return ak_json(AK_CFG, array());
}

function ak_save_config($cfg) {
    if (!is_array($cfg)) return false;
    $json = json_encode($cfg, JSON_PRETTY_PRINT | JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    if ($json === false) return false;
    $tmp = AK_CFG . '.' . getmypid() . '.tmp';
    if (file_put_contents($tmp, $json, LOCK_EX) === false) return false;
    return rename($tmp, AK_CFG);
}

function ak_cli($action, $args = array()) {
    setlocale(LC_CTYPE, 'C.UTF-8', 'de_DE.UTF-8', 'en_US.UTF-8');      // otherwise escapeshellarg() drops umlauts
    $cmd = 'PYTHONUTF8=1 LBHOMEDIR=' . escapeshellarg(LBHOMEDIR) . ' python3 ' . escapeshellarg(AK_PY) . ' ' . escapeshellarg($action);
    foreach ($args as $k => $v) {
        if ($v === null) continue;
        $cmd .= ' ' . escapeshellarg('--' . $k . '=' . (string)$v);
    }
    $out = shell_exec($cmd . ' 2>&1');
    $lines = array_filter(explode("\n", trim((string)$out)));
    $res = json_decode((string)end($lines), true);
    return is_array($res) ? $res : array('ok' => false, 'error' => 'Ungültige Antwort: ' . substr((string)$out, 0, 500));
}

function h($s) {
    return htmlspecialchars((string)$s, ENT_QUOTES, 'UTF-8');
}

function ak_api_base() {
    $scheme = (!empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off') ? 'https' : 'http';
    return $scheme . '://' . $_SERVER['HTTP_HOST'] . '/plugins/' . basename(LBPHTMLDIR) . '/api.php';
}
