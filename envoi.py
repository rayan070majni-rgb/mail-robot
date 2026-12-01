"""Sends the applications of chiffre/file.json.enc, office hours only (Paris), by batches of 20:
one mail every 2 to 4 minutes, 20 minutes of pause between batches, the two Gmail accounts in turn.
Morning run: up to 60 mails, stops at 12:30. Afternoon run: up to 100 for the day, stops at 17:15.
A second trigger of the same half-day finds its target reached and stops, so a late or doubled GitHub cron sends nothing twice.
Every mail is recorded and pushed before the next one, so a crash never resends.
Usage: python3 envoi.py            (in GitHub Actions)
       python3 envoi.py --essai    (prints what it would send now, sends nothing)
"""
import os, random, re, smtplib, sys, time
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from commun import *

LOT, PAUSE_LOT, ECART = 20, 20 * 60, (120, 240)
MATIN, SOIR = (60, (12, 30)), (100, (17, 15))
PAR_COMPTE = 50
LIBRES = {"gmail.com", "orange.fr", "free.fr", "wanadoo.fr", "hotmail.com", "hotmail.fr", "yahoo.fr", "yahoo.com", "outlook.fr",
          "outlook.com", "sfr.fr", "laposte.net", "neuf.fr", "live.fr", "icloud.com"}
ESSAI = "--essai" in sys.argv


def dom(a):
    return a.lower().split("@")[-1]


def prochain(file, env):
    """First company of the queue not written to yet (same address or same company domain = already done)."""
    faits = set(env["envoyes"]) | set(env.get("exclus", []))
    doms = {dom(a) for a in faits if dom(a) not in LIBRES}
    for c in file:
        a = c["to"].lower()
        if a not in faits and (dom(a) in LIBRES or dom(a) not in doms):
            return c
    return None


def message(c, compte):
    m = EmailMessage()
    m["From"] = formataddr(("Rayan Majni", COMPTES[compte]))
    m["To"] = c["to"]
    m["Subject"] = c["objet"]
    m["Date"] = formatdate(localtime=True)
    m["Message-ID"] = make_msgid(domain="gmail.com")
    m.set_content(c["msg"])
    m.add_attachment(lire_bin(os.path.join(CHIFFRE, "cv", c["cv"] + ".enc")), maintype="application", subtype="pdf", filename=c["fichier"])
    return m


def main():
    t = maintenant()
    jour = t.strftime("%Y-%m-%d")
    if t.weekday() >= 5 or jour in FERIES:
        print("pas de jour ouvré"); return
    cible, fin = MATIN if t.hour < 13 else SOIR
    if not ESSAI and (t.hour < 8 or (t.hour, t.minute) >= fin) and not (12, 30) <= (t.hour, t.minute) < (14, 0):
        print("hors des heures"); return
    if not ESSAI and (12, 30) <= (t.hour, t.minute) < (14, 0):      # lunch: a run started now waits for 14:00
        time.sleep(((14 - t.hour) * 60 - t.minute) * 60 - t.second)
        t = maintenant()
        cible, fin = SOIR
    file, env = charger("file", []), charger("envois", {"envoyes": {}})
    env["exclus"] = sorted(set(env.get("exclus", [])) | set(charger("envois_exclus", [])))   # bounces found by lecture.py
    du_jour = lambda: [e for e in env["envoyes"].values() if e["date"].startswith(jour)]
    if ESSAI:
        c = prochain(file, env)
        print("aujourd'hui", len(du_jour()), "| restant en file", sum(1 for x in file if x["to"].lower() not in env["envoyes"]))
        if not os.environ.get("GITHUB_ACTIONS"):      # GitHub logs are public: no name, no address there
            print("prochain:", c and (c["nom"], c["to"], c["fichier"]))
        return
    # a run that starts less than 20 minutes after the last mail waits: the pause between batches always holds
    dernier = max((e["date"] for e in du_jour()), default=None)
    if dernier:
        attente = PAUSE_LOT - (t - datetime.datetime.fromisoformat(dernier)).total_seconds()
        if attente > 0:
            time.sleep(attente)
    conn = {}
    envoye = erreurs = 0
    sans_mdp = {k for k in COMPTES if not os.environ.get(MDP[k])}
    if len(sans_mdp) == len(COMPTES):
        print("aucun mot de passe d'application : rien à envoyer"); return
    while True:
        n = len(du_jour())
        if n >= cible:
            print("objectif atteint:", n); break
        if envoye and envoye % LOT == 0:
            print("pause entre deux lots"); time.sleep(PAUSE_LOT)
        t = maintenant()
        if (t.hour, t.minute) >= fin:
            print("fin de créneau"); break
        c = prochain(file, env)
        if not c:
            print("file vide"); break
        par = {k: sum(1 for e in du_jour() if e["compte"] == k) for k in COMPTES}
        dernier_compte = max(du_jour(), key=lambda e: e["date"])["compte"] if du_jour() else None
        libres = [k for k in COMPTES if par[k] < PAR_COMPTE and env.get("bloques", {}).get(k) != jour and k not in sans_mdp]
        if not libres:
            print("quota des deux comptes atteint"); break
        compte = min(libres, key=lambda k: (par[k], k == dernier_compte))
        try:
            if compte not in conn:
                conn[compte] = smtp(compte)
            try:
                conn[compte].noop()
            except Exception:
                conn[compte] = smtp(compte)
            m = message(c, compte)
            conn[compte].send_message(m)
            env["envoyes"][c["to"].lower()] = {"date": maintenant().isoformat(timespec="seconds"), "compte": compte, "nom": c["nom"],
                                                "id": c["id"], "message_id": m["Message-ID"], "objet": c["objet"]}
        except smtplib.SMTPRecipientsRefused:
            env.setdefault("exclus", []).append(c["to"].lower())
            print("adresse refusée, suivante")
        except smtplib.SMTPAuthenticationError:
            print(f"connexion refusée pour le compte {list(COMPTES).index(compte) + 1} (mot de passe d'application ?)")
            sans_mdp.add(compte); conn.pop(compte, None); erreurs += 1   # not saved: works again as soon as the password is fixed
        except (smtplib.SMTPDataError, smtplib.SMTPSenderRefused) as e:
            if re.search(rb"quota|limit|rate", getattr(e, "smtp_error", b"") or b"", re.I):
                print(f"Gmail limite le compte {list(COMPTES).index(compte) + 1} aujourd'hui")
                env.setdefault("bloques", {})[compte] = jour; conn.pop(compte, None)
            else:
                print("erreur Gmail", e.smtp_code); erreurs += 1; conn.pop(compte, None); time.sleep(60)
        except (OSError, smtplib.SMTPException) as e:
            print("erreur réseau", type(e).__name__); erreurs += 1; conn.pop(compte, None); time.sleep(60)
        if erreurs >= 4:
            sauver("envois", env); publier("chiffre/envois.json.enc", "envoi"); raise SystemExit("trop d'erreurs, arrêt")
        if c["to"].lower() not in env["envoyes"]:
            sauver("envois", env); publier("chiffre/envois.json.enc", "envoi")
            continue
        sauver("envois", env)
        publier("chiffre/envois.json.enc", "envoi")
        envoye += 1
        print(f"{len(du_jour())} envoyés aujourd'hui (compte {list(COMPTES).index(compte) + 1})", flush=True)
        if len(du_jour()) < cible and envoye % LOT:
            time.sleep(random.randint(*ECART))
    for s in conn.values():
        try:
            s.quit()
        except Exception:
            pass


if __name__ == "__main__":
    main()
