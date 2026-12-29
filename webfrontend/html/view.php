<?php
// Public read-only view (no LoxBerry login) - e.g. for family members' phones.
//   /plugins/abfallkalender/view.php?k=<key>     the link incl. key is shown in the plugin ("Ansicht teilen")
require_once "loxberry_system.php";
require_once __DIR__ . "/view_lib.php";

header('Content-Type: text/html; charset=utf-8');
header('X-Robots-Tag: noindex');
$d = akv_data();
$key = isset($d['cfg']['view_key']) ? (string)$d['cfg']['view_key'] : '';
$given = isset($_GET['k']) && is_string($_GET['k']) ? $_GET['k'] : '';
$ok = $key !== '' && empty($d['cfg']['view_disabled']) && hash_equals($key, $given);
if (!$ok) http_response_code(403);
$place = !empty($d['cfg']['gemeinde']) ? $d['cfg']['gemeinde'] : '';
$months = isset($_GET['monate']) && preg_match('/^\d{1,2}$/', $_GET['monate']) ? (int)$_GET['monate'] : 3;
$compact = isset($_GET['ansicht']) && $_GET['ansicht'] === 'kompakt';
$ort = isset($_GET['ort']) && is_string($_GET['ort']) && preg_match('/^[a-z0-9_]{1,30}$/', $_GET['ort']) ? $_GET['ort'] : '';
$self = '/plugins/' . basename(LBPHTMLDIR);
?><!DOCTYPE html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<?php if ($ok): ?><meta http-equiv="refresh" content="900"><?php endif; ?>
<title>Abfallkalender<?= $place ? ' – ' . akv_h($place) : '' ?></title>
<link rel="icon" href="<?= akv_h($self) ?>/icon.svg">
<link rel="stylesheet" href="view.css?v=<?= akv_h(@filemtime(__DIR__ . '/view.css')) ?>">
</head>
<body class="ak-public<?= $compact ? ' ak-compact' : '' ?>">
<div id="ak-app">
<?php if (!$ok): ?>
  <h1>Abfallkalender</h1>
  <p class="ak-msg ak-err">Dieser Link ist ungültig oder die Ansicht wurde deaktiviert. Bitte den aktuellen Link im LoxBerry-Plugin „Abfallkalender“ kopieren.</p>
<?php elseif ($compact): akv_render_compact($d, $ort); else: akv_hero($place ?: 'Abfuhrtermine', 'Abfuhrtermine und Öffnungszeiten – aktualisiert sich automatisch', $d); ?>
<?php akv_render($d, $months); ?>
  <p class="ak-sub ak-foot">
    <?= $months ? 'Termine der nächsten ' . (int)$months . ' Monate · <a href="?k=' . akv_h(rawurlencode($given)) . '&amp;monate=0">alle anzeigen</a>' : '<a href="?k=' . akv_h(rawurlencode($given)) . '">nur 3 Monate</a>' ?>
    · <a href="api.php?format=ics&amp;download=1">In Outlook übernehmen (.ics)</a>
    · <a href="<?= akv_h(preg_replace('#^https?://#', 'webcal://', (!empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off' ? 'https' : 'http') . '://' . $_SERVER['HTTP_HOST'] . $self . '/api.php?format=ics')) ?>">Kalender abonnieren</a>
  </p>
<?php endif; ?>
</div>
</body>
</html>
