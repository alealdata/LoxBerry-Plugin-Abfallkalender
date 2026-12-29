# Fremde Daten, Software und Marken

Das Plugin steht unter der MIT-Lizenz ([LICENSE](LICENSE)). Das Paket enthält keine fremden Programme.

| Bestandteil | Lizenz / Quelle |
|---|---|
| Gemeindeliste `bin/gemeinden.json` | Statistik Austria, Gemeindeverzeichnis (CC BY 4.0); Websites und Koordinaten: Wikidata (CC0) |
| Anlagen, Öffnungszeiten, Adresssuche | © OpenStreetMap-Mitwirkende (ODbL), über Overpass und Nominatim |
| Abfragewege von Burgenland, NÖ und infeo: anhand von [hacs_waste_collection_schedule](https://github.com/mampfes/hacs_waste_collection_schedule) nachvollzogen, kein Code übernommen | MIT |
| paho-mqtt (`python3-paho-mqtt`, aus Debian installiert) | EPL-2.0 oder EDL-1.0 |

Abfuhrtermine und Öffnungszeiten liest das Plugin zur Laufzeit von den öffentlichen Seiten der Gemeinden (GEM2GO), der
OÖ und NÖ Umweltverbände, des Burgenländischen Müllverbands, der infeo-Kalender (Salzburg, Innsbruck, Schwechat), von zerowaste.io, altstoffsammelzentrum.at oder aus einem selbst eingetragenen
Kalender-Link. Diese Daten gehören den jeweiligen Betreibern. Alle Angaben ohne Gewähr, verbindlich ist der Abfuhrplan
der Gemeinde.

Loxone gehört der Loxone Electronics GmbH, GEM2GO, zerowaste.io und die übrigen Namen ihren Inhabern. Das Plugin ist mit
keinem dieser Unternehmen verbunden und wird von keinem unterstützt.
