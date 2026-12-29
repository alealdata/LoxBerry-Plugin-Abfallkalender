# Abfallkalender – LoxBerry-Plugin (ganz Österreich)

Abfuhrtermine der eigenen Gemeinde bzw. des Magistrats, dazu ASZ (Altstoffsammelzentren, Recyclinghöfe, Mistplätze)
und Kompostieranlagen in einem einstellbaren Umkreis, mit Öffnungszeiten und „jetzt geöffnet“.

## Einrichten

Am schnellsten in der **Übersicht** rechts unter „Adresse“: Ort oder Postleitzahl, Straße und Hausnummer eingeben, speichern.
Im Hintergrund wird die passende Quelle gesucht. Alle Möglichkeiten im Detail bietet der Reiter **„Ort & Quelle“**:

1. **Gemeinde** suchen (Name oder PLZ) – alle 2092 Gemeinden inkl. der 15 Statutarstädte (Magistrat),
   mitgeliefert in `bin/gemeinden.json` (Statistik Austria Gemeindeverzeichnis, CC BY 4.0; Website/Koordinaten: Wikidata, CC0).
2. **Quelle suchen** – das Plugin schaut auf der Website der Gemeinde (max. 9 Seiten) nach:
   - **GEM2GO-Müllabfrage** (Ortschaft/Straße + Hausnummer) oder **GEM2GO-Terminliste/Kalender** (in vielen Gemeinden aller Bundesländer)
   - **OÖ Umweltverbände** (ooe-umweltverbaende.at) – alle Bezirke Oberösterreichs außer Linz und Steyr: Straße und Hausnummer wählen,
     dazu je Abfallart der Abholrhythmus (z. B. Restabfall 2- oder 4-wöchentlich). Gespeichert werden Namen, die Kennungen
     der Website werden bei jedem Abruf neu gesucht. Verschwindet ein Rhythmus, meldet das Plugin es, statt falsche Termine zu zeigen.
   - **Burgenländischer Müllverband** – ganzes Burgenland, je Hausnummer
   - **NÖ Umweltverbände** – Bezirke Baden, Gänserndorf, Gmünd, Hollabrunn, Horn, Korneuburg, Krems-Land, Laa/Thaya, Melk, Mistelbach,
     Mödling, St. Pölten-Land, Scheibbs, Waidhofen/Thaya und Zwettl
   - **Stadt Salzburg, Innsbruck und Abfallverband Schwechat** – je Hausnummer
   - **zerowaste.io** – Abfallkalender des Umweltverbands Vorarlberg (alle Vorarlberger Gemeinden, Straße/Hausnummer)
   - **iCal/webcal-Links** auf den Abfallseiten der Gemeinde
   - sonst: Link auf die Abfallseiten der Gemeinde und Feld für einen eigenen **iCal-Link** (z. B. vom Abfallverband)
3. **Standorte** für die Umkreissuche: Zuhause (Ortsmitte der Gemeinde, eine Adresse oder Koordinaten) und bis zu 8
   weitere wie Arbeit oder Schule, jeweils mit eigenem Radius – am einfachsten über **Postleitzahl oder Ort**
   (Ortsmitte der Gemeinde aus der mitgelieferten Liste, ohne Internetabfrage). Adressen gehen nur zur Suche an OpenStreetMap Nominatim,
   gespeichert werden die Koordinaten. Jede Anlage erscheint einmal, beim nächstgelegenen Standort, mit Entfernung zu allen.
   **Jeder Standort kann eigene Abfuhrtermine haben**: Gemeinde kommt aus PLZ/Ort bzw. der Adresse, die Quelle wird wie bei
   Zuhause auf der Gemeinde-Website gesucht. Übersicht, geteilte Ansicht, Outlook (`api.php?format=ics&ort=<id>`) und E-Mail
   (ein .ics je Ort) sind nach Ort gegliedert. Terminwerte der Orte mit Endung: `restabfall_tage_ort_<id>`,
   `naechste_text_ort_<id>` (eine Vorsilbe würde in Loxone auch von `restabfall_tage=\v` gefunden); MQTT
   `abfall/ort_<id>/restabfall/tage`. Adresssuche: Beschriftung „Straße Nr, PLZ Gemeinde“ aus der eigenen Gemeindeliste
   (OSM-Hierarchie ist teils falsch, z. B. „Aspach, Helpfau-Uttendorf“), Treffer mit passender PLZ zuerst, Ortsmitte als Auswahl.
   Pro Standort: `ort_<id>_offen` (Anzahl jetzt geöffnet), `ort_<id>_asz_offen`, `ort_<id>_kompost_offen`, `ort_<id>_anlagen`,
   `ort_<id>_text` („ASZ X bis 17:30 (1,2 km)“ bzw. „nichts geöffnet – als Nächstes …“).

Nicht automatisch lesbar sind u. a. Citiesapps (Kärnten/Steiermark), die Verbände Amstetten, Bruck/Leitha, Lilienfeld, Neunkirchen und Tulln (nur PDF oder eigene App) und eigene
Stadt-Apps – dort einen iCal-Link eintragen, falls angeboten. Wien (MA 48) veröffentlicht keine adressbezogenen Abfuhrtermine.

## ASZ und Kompostieranlagen im Umkreis (Reiter „Öffnungszeiten“)

- **altstoffsammelzentrum.at**: alle ~160 ASZ in Oberösterreich mit Koordinaten, Öffnungszeiten und Sonderhinweisen (eine Abfrage)
- **OpenStreetMap** (Overpass, ganz Österreich): `amenity=recycling + recycling_type=centre`, `industrial=composting`,
  Namen mit „Kompost/Grünschnitt“; Öffnungszeiten aus `opening_hours` (übliche Syntax inkl. Saison)
- **Seiten der Gemeinden**: Kompostieranlage Eberschwang (eberschwang.at: Zeiten, Saison, Sonderöffnungen), Hohenzell (Freitext)
  und jede GEM2GO-Einrichtungsseite, die man einer Anlage zuordnet
- Radius 1–100 km, Suche wöchentlich oder monatlich (bei Fehlern nach 6 h erneut). Die Suche läuft im Hintergrund,
  weil die Overpass-Server oft ausgelastet sind; bisherige Ergebnisse bleiben bei Fehlern erhalten.

## Installieren und aktualisieren

ZIP aus den [Releases](https://github.com/alealdata/LoxBerry-Plugin-Abfallkalender/releases) in der Plugin-Verwaltung des LoxBerry installieren. Neue Versionen findet der
LoxBerry danach selbst (`release.cfg`), Einstellungen und geladene Termine bleiben beim Update erhalten.

## Ausgaben

- **Übersicht** und **geteilte Ansicht** ohne Anmeldung (`view.php?k=…`, Link kopieren im Plugin)
- **Loxone App**: kompakte Seite nur mit den nächsten Abholungen für den Baustein „Webseite“ (`view.php?k=…&ansicht=kompakt`, optional `&ort=<id>`)
- **Outlook / Kalender**: `.ics` herunterladen (Doppelklick → Import) oder abonnieren (webcal, Outlook am PC);
  Abfallarten und Erinnerungszeit wählbar (`api.php?format=ics&arten=restabfall,bioabfall&erinnerung=18&download=1`).
  Outlook im Browser kann den LoxBerry im Heimnetz nicht abrufen → Datei importieren.
- **E-Mail**: Kalender als Anhang (`abfallkalender.ics`) plus Übersicht der nächsten Termine (Text + HTML), von Hand oder
  automatisch (bei neuen Terminen / monatlich / wöchentlich, 7–21 Uhr, max. 4 Mails pro Tag, nach Fehler 6 h Pause),
  optional Erinnerungsmail am Vortag. Versand über den in LoxBerry eingerichteten Mailserver (`sendmail -t` → msmtp,
  `config/system/mail.json`), keine Zugangsdaten im Plugin.
- **Loxone**: virtueller HTTP-Eingang (`api.php?format=loxone`) oder UDP-Eingang (mit Warnung bei doppelt belegtem Port), Vorlagen zum Import
- **MQTT** (retained, nur bei Änderung): `abfall/restabfall/tage`, `abfall/asz_ried/offen`, `abfall/morgen_text` …
  Wie im Shelly Manager: Abonnements im **LoxBerry MQTT-Gateway** (V1 `mqttgateway.json` mit Platzhalter `abfall/#`,
  V2 `subscriptions.json` je Wert einzeln) werden in beide Richtungen abgeglichen (`bin/gwsync.py`): „Alles“ oder „Auswahl“
  nach Ort und Wert, Änderungen im Gateway werden übernommen, fremde Einträge bleiben. Der Weg (UDP/HTTP) wird aus dem Gateway
  gelesen; je Wert der Name des virtuellen Eingangs (HTTP) bzw. die Befehlserkennung `MQTT:\iabfall/…=\i\v` (UDP) zum Kopieren,
  Vorlage `VIU_Abfallkalender_MQTT.xml`. Beim Deinstallieren werden die eigenen Abonnements wieder entfernt.
- **Ohne Termine**: `<art>_tage` ist -1, wenn für eine Abfallart keine Termine mehr veröffentlicht sind; `veraltet` ist 1, wenn seit
  3 Tagen kein Abruf gelungen ist (gut für eine Störungsmeldung in Loxone). Entfallene Werte werden auch am MQTT-Broker gelöscht.
- **JSON** `api.php?format=json`, Einzelwert `api.php?get=naechste_text`

## Ablauf

`cron.05min` → `bin/abfall.py cron`: Termine alle 12 h, Umkreissuche/Öffnungszeiten wöchentlich/monatlich,
Werte nach `log/plugins/abfallkalender/values.json` (RAM-Disk), MQTT/UDP bei Änderung.
Konfigurationen bis v0.3 (GEM2GO-Felder) werden automatisch übernommen.

## Entwicklung

Veröffentlichen: `VERSION` in `plugin.cfg` erhöhen, `build.ps1`, `release.cfg` committen und das ZIP als Release `v<version>` anhängen.

```powershell
.\build.ps1                                            # -> dist/loxberry-abfall-<version>.zip
python tools/build_gemeinden.py tools/data/gemliste_knz.csv tools/data/wikidata_gemeinden.json bin/gemeinden.json
```

Gemeindeliste neu erzeugen: `gemliste_knz.csv` von statistik.at, Wikidata-SPARQL (P964 Gemeindekennziffer, P856 Website,
P625 Koordinaten) als JSON nach `tools/data/wikidata_gemeinden.json`.

## Lizenz

MIT, siehe [LICENSE](LICENSE). Datenquellen und Marken: [THIRD-PARTY.md](THIRD-PARTY.md). Alle Angaben ohne Gewähr.
