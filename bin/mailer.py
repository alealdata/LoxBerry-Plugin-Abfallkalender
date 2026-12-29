"""E-mail via the mail server configured in LoxBerry (System → Mailserver).

LoxBerry writes the SMTP settings to system/msmtp/msmtprc and links it to /etc/msmtprc; its own notifications go
through `sendmail` (msmtp). config/system/mail.json: SMTP.ACTIVATE_MAIL, SMTP.EMAIL (recipient), SMTP.EMAIL_FROM.
The plugin builds a MIME message and hands it to sendmail -t: no SMTP credentials in the plugin.
"""
import email.message
import email.utils
import html
import json
import os
import re
import shutil
import subprocess

ADDR = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9-]{1,63})+$")
SENDMAIL_PATHS = ["/usr/sbin/sendmail", "/usr/bin/msmtp", "/usr/local/bin/msmtp"]


def lb_mail(lbhome):
    try:
        with open(os.path.join(lbhome, "config", "system", "mail.json"), encoding="utf-8") as f:
            smtp = (json.load(f) or {}).get("SMTP") or {}
    except (OSError, ValueError):
        smtp = {}
    on = str(smtp.get("ACTIVATE_MAIL", "")).lower() in ("1", "true", "on", "yes", "enabled")
    return {"active": on, "to": str(smtp.get("EMAIL") or ""), "from": str(smtp.get("EMAIL_FROM") or smtp.get("EMAIL") or "")}


def parse_recipients(text):
    """'a@x.at, b@y.at; c@z.at' -> (valid list, invalid list); max 10"""
    parts = [p.strip() for p in re.split(r"[,;\s]+", text or "") if p.strip()]
    good = [p for p in parts if ADDR.match(p)]
    bad = [p for p in parts if not ADDR.match(p)]
    return list(dict.fromkeys(good))[:10], bad


def build(to, sender, subject, text, html_body=None, attachments=()):
    msg = email.message.EmailMessage()
    msg["From"] = email.utils.formataddr(("LoxBerry Abfallkalender", sender))
    msg["To"] = ", ".join(to)
    msg["Subject"] = subject
    msg["Date"] = email.utils.formatdate(localtime=True)
    msg["Message-ID"] = email.utils.make_msgid(domain="abfallkalender.loxberry")
    msg.set_content(text)
    if html_body:
        msg.add_alternative(html_body, subtype="html")
    for name, data, mime in attachments:
        maintype, subtype = mime.split("/", 1)
        params = {"method": "PUBLISH"} if mime == "text/calendar" else {}
        if isinstance(data, str):
            msg.add_attachment(data, subtype=subtype, filename=name, params=params)
        else:
            msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=name)
    return msg


def sendmail_binary():
    for p in SENDMAIL_PATHS:
        if os.path.exists(p):
            return p
    return shutil.which("sendmail") or shutil.which("msmtp")


def send(msg, runner=None, binary=None):
    """-> (ok, error)"""
    binary = binary or sendmail_binary()
    if not binary:
        return False, "sendmail/msmtp nicht gefunden – ist im LoxBerry der Mailserver eingerichtet?"
    try:
        p = (runner or subprocess.run)([binary, "-t", "-i"], input=msg.as_bytes(), capture_output=True, timeout=60)
    except Exception as e:  # noqa: BLE001
        return False, "Mailversand: %s" % e
    if p.returncode != 0:
        err = (p.stderr or p.stdout or b"").decode("utf-8", "replace").strip()
        return False, "Mailversand fehlgeschlagen (%s): %s" % (p.returncode, err[:300] or "keine Meldung")
    return True, ""


def calendar_mail_bodies(sections, weekdays):
    """text + html, one section per location: [{"title", "file", "next": [(name, date)], "upcoming": [(date, name)]}]"""
    h = html.escape
    lines, parts = [], []
    for s in sections:
        lines += [s["title"], "=" * len(s["title"]), "", "Nächste Abfuhr:"]
        for name, d in s["next"]:
            lines.append("  %-22s %s, %s" % (name, weekdays[d.weekday()], d.strftime("%d.%m.%Y")))
        lines += ["", "Kommende Termine:"]
        for d, name in s["upcoming"]:
            lines.append("  %s %s  %s" % (weekdays[d.weekday()][:2], d.strftime("%d.%m.%Y"), name))
        lines += ["", "Kalender: %s" % s["file"], "", ""]
        rows = "".join("<tr><td style='padding:3px 12px 3px 0'><b>%s</b></td><td>%s, %s</td></tr>" % (h(n), weekdays[d.weekday()], d.strftime("%d.%m.%Y"))
                       for n, d in s["next"])
        rows2 = "".join("<tr><td style='padding:2px 12px 2px 0;color:#555'>%s</td><td style='padding:2px 12px 2px 0'>%s</td><td>%s</td></tr>"
                        % (weekdays[d.weekday()][:2], d.strftime("%d.%m.%Y"), h(n)) for d, n in s["upcoming"])
        parts.append("<div style='margin:0 0 22px;padding:12px 16px;border:1px solid #e3e7eb;border-left:5px solid #6dac20;border-radius:8px'>"
                     "<h2 style='margin:0 0 8px;color:#3d7a0f;font-size:18px'>%s</h2><h3 style='margin:10px 0 4px;font-size:14px'>Nächste Abfuhr</h3>"
                     "<table>%s</table><h3 style='margin:12px 0 4px;font-size:14px'>Kommende Termine</h3><table>%s</table>"
                     "<p style='margin:10px 0 0;color:#555'>Kalender: <b>%s</b></p></div>" % (h(s["title"]), rows, rows2, h(s["file"])))
    lines += ["Die .ics-Anhänge öffnen (Doppelklick), um die Termine in Outlook oder einen anderen Kalender zu übernehmen.",
              "", "Gesendet vom LoxBerry-Plugin Abfallkalender."]
    body = ("<div style='font-family:Segoe UI,Arial,sans-serif;font-size:14px;color:#1f2933'>%s"
            "<p>Die <b>.ics</b>-Anhänge öffnen (Doppelklick), um die Termine in Outlook oder einen anderen Kalender zu übernehmen.</p>"
            "<p style='color:#888;font-size:12px'>Gesendet vom LoxBerry-Plugin Abfallkalender.</p></div>") % "".join(parts)
    return "\n".join(lines), body
