#!/bin/bash
# Runs as user loxberry after the files have been copied
PNAME=$2
PFOLDER=$3
PVERSION=$4
LBHOME=${5:-$LBHOMEDIR}
BIN="$LBHOME/bin/plugins/$PFOLDER"

echo "<INFO> Installiere $PNAME $PVERSION"
chmod +x "$BIN/abfall.py"
mkdir -p "$LBHOME/data/plugins/$PFOLDER" "$LBHOME/log/plugins/$PFOLDER"

if python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 7) else 1)'; then
    echo "<OK> $(python3 --version 2>&1)"
else
    echo "<FAIL> Python 3.7 oder neuer erforderlich"
    exit 2
fi
if python3 -c "import paho.mqtt.client" 2>/dev/null; then
    echo "<OK> Python-Modul paho-mqtt vorhanden"
else
    echo "<WARNING> Python-Modul paho-mqtt fehlt (python3-paho-mqtt) - MQTT nicht verfuegbar"
fi

echo "<INFO> Lade Abfuhrtermine und Oeffnungszeiten ..."
OUT=$(LBHOMEDIR="$LBHOME" PYTHONUTF8=1 python3 "$BIN/abfall.py" refresh 2>&1 | tail -n 1)
case "$OUT" in
    *'"ok": true'*) echo "<OK> Termine geladen" ;;
    *'Keine Quelle'*) echo "<INFO> Bitte im Plugin unter 'Ort & Quelle' die Gemeinde und die Quelle der Abfuhrtermine waehlen" ;;
    *) echo "<WARNING> Termine konnten noch nicht geladen werden: $OUT" ;;
esac
echo "<OK> Installation abgeschlossen"
exit 0
