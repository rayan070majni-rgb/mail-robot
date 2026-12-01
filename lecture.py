"""Reads the inbox and the spam folder of both Gmail accounts, keeps only the messages about the applications
(a reply from a company written to, a bounce, an anti-spam check, an out-of-office), sorts them, and mails Rayan
one short digest with what to do. Each message is reported once. At the end of the working day it also sends the day's count.
Usage: python3 lecture.py            (in GitHub Actions, every 30 minutes)
       python3 lecture.py --essai    (prints the digest, sends nothing, saves nothing)
"""
import email, html, imaplib, re, sys
from email.header import decode_header, make_header
from email.message import EmailMessage
from email.utils import formataddr, getaddresses, parseaddr
from commun import *

ESSAI = "--essai" in sys.argv
LIBRES = {"gmail.com", "orange.fr", "free.fr", "wanadoo.fr", "hotmail.com", "hotmail.fr", "yahoo.fr", "yahoo.com", "outlook.fr",
          "outlook.com", "sfr.fr", "laposte.net", "neuf.fr", "live.fr", "icloud.com"}
POSITIF = re.compile(r"entretien|rencontr|rendez[- ]vous|\brdv\b|appel(?:ez|er|le)|téléphon|telephon|joindre|passer nous voir|venir nous voir|"
                     r"passez|disponibilit|intéress|interess|convention|vos dates|quelles dates|quand (?:pourriez|êtes|seriez)|bienvenue|ok pour|"
                     r"d'accord|favorable|on peut|nous pouvons vous|n'hésitez pas à (?:passer|venir|appeler)", re.I)
NEGATIF = re.compile(r"bonne continuation|bonne chance dans vos recherches|toutefois|n'exer[cç]ons pas|pas véritablement|malheureusement|pas en mesure|ne (?:pouvons|pourrons|prenons|recrutons|sommes pas)|pas de stag|aucun stag|"
                     r"pas possible|pas donner suite|ne pas donner suite|regret|déjà (?:pourvu|un stagiaire|nos stagiaires)|complet|"
                     r"pas d'offre|pas de besoin|ne correspond", re.I)
REDIRIGE = re.compile(r"adresse suivante|envoyer votre candidature (?:à|a|sur|via)|adresser votre candidature|merci de (?:postuler|candidater) (?:sur|via)|"
                      r"transmettre votre candidature (?:à|a)|via notre site", re.I)
ABSENCE = re.compile(r"absen|out of office|réponse automatique|reponse automatique|automatic reply|auto(?:matic)?[- ]?reply|congés|conges", re.I)
ANTISPAM = re.compile(r"mailinblack|vade|altospam|anti-?spam|validez|confirmez que vous|vérification de l'expéditeur|cliquez ici", re.I)
FAIRE = {"positif": "Réponds vite (ou appelle), c'est une ouverture.",
         "redirection": "Ils demandent d'envoyer la candidature ailleurs (adresse ou site dans leur mail) : dis-le à Claude ou fais-le.", "question": "Lis le mail et réponds-leur.",
         "antispam": "Ouvre le mail et clique le lien de validation, sinon ta candidature n'arrive pas.",
         "absence": "Rien à faire : réponse automatique, ils liront à leur retour.",
         "refus": "Rien à faire.", "rebond": "Adresse fausse : rien à faire, elle est retirée de la liste."}
ORDRE = ["positif", "redirection", "question", "antispam", "refus", "absence", "rebond"]
NOMS = {"positif": ("réponse positive", "réponses positives"), "redirection": ("redirection", "redirections"), "question": ("question", "questions"),
        "antispam": ("anti-spam à valider", "anti-spam à valider"), "refus": ("refus", "refus"), "absence": ("absence", "absences"),
        "rebond": ("adresse fausse", "adresses fausses")}


def dec(v):
    try:
        return str(make_header(decode_header(v or "")))
    except Exception:
        return v or ""


def texte(m):
    """Plain text of the message, without the quoted part of our own mail."""
    corps = ""
    for p in m.walk():
        if p.get_content_maintype() == "multipart" or p.get("Content-Disposition", "").startswith("attachment"):
            continue
        try:
            t = p.get_payload(decode=True).decode(p.get_content_charset() or "utf-8", "replace")
        except Exception:
            continue
        if p.get_content_type() == "text/plain":
            corps = t; break
        if p.get_content_type() == "text/html" and not corps:
            corps = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(style|script).*?</\1>|<br\s*/?>|</p>", "\n", t)))
    corps = re.split(r"\n\s*(?:Le .{5,120}a écrit|On .{5,120}wrote|De ?: |From: |-----Original|-------- Message|>)", "\n" + corps)[0]
    return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n\n", corps)).strip()


def trouver(brut, envoyes):
    """Company an anti-spam challenge is about: our full recipient address quoted in it, else its own domain (never gmail.com & co)."""
    b = brut.lower()
    for a, e in envoyes.items():
        if a in b:
            return e["nom"]
    for a, e in envoyes.items():
        d = a.split("@")[1]
        if d not in LIBRES and re.search(r"[@./]" + re.escape(d), b):
            return e["nom"]
    return None


def dossiers(im):
    out = ["INBOX"]
    typ, lignes = im.list()
    for l in lignes or []:
        l = l.decode(errors="ignore")
        if "\\Junk" in l:
            out.append(re.search(r'"([^"]+)"\s*$|(\S+)\s*$', l).group(1) or l.split()[-1])
    return out


def main():
    env, lect = charger("envois", {"envoyes": {}}), charger("lectures", {"vus": [], "messages": [], "recaps": []})
    envoyes = env["envoyes"]
    par_dom = {a.split("@")[1]: e["nom"] for a, e in envoyes.items() if a.split("@")[1] not in LIBRES}
    nos_ids = {e.get("message_id") for e in envoyes.values() if e.get("message_id")}
    vus = set(lect["vus"])
    depuis = (maintenant() - datetime.timedelta(days=4)).strftime("%d-%b-%Y")
    nouveaux = []
    for compte, adresse in COMPTES.items():
        if not os.environ.get(MDP[compte]):
            continue
        im = imaplib.IMAP4_SSL("imap.gmail.com")
        im.login(adresse, os.environ[MDP[compte]].replace(" ", ""))
        for d in dossiers(im):
            if im.select(f'"{d}"', readonly=True)[0] != "OK":
                continue
            _, uids = im.uid("search", None, f"SINCE {depuis}")
            for uid in uids[0].split():
                _, h = im.uid("fetch", uid, "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID FROM)])")
                hm = email.message_from_bytes(h[0][1])
                mid = hm.get("Message-ID") or f"{compte}-{d}-{uid.decode()}"
                if mid in vus:
                    continue
                vus.add(mid)
                exp = parseaddr(hm.get("From", ""))[1].lower()
                if "@" not in exp:
                    exp += "@?"
                if exp in COMPTES.values():
                    continue
                _, b = im.uid("fetch", uid, "(BODY.PEEK[])")
                m = email.message_from_bytes(b[0][1])
                sujet, t = dec(m.get("Subject")), texte(m)
                refs = set(re.findall(r"<[^>]+>", (m.get("In-Reply-To") or "") + " " + (m.get("References") or "")))
                brut = b[0][1].decode("utf-8", "ignore")
                for part in m.walk():      # parts are often base64: search the decoded text too
                    try:
                        brut += "\n" + part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "ignore")
                    except Exception:
                        pass
                nom, cat = None, None
                if re.search(r"mailer-daemon|postmaster", exp):
                    cible = next((a for a in envoyes if a in brut.lower()), None)
                    if cible:
                        nom, cat = envoyes[cible]["nom"], "rebond"
                        env.setdefault("exclus", []).append(cible)
                elif ANTISPAM.search(exp):     # Mailinblack & co: find which company it is from the quoted address
                    nom = trouver(brut, envoyes)
                    if nom:
                        cat = "antispam"
                elif exp in envoyes or exp.split("@")[1] in par_dom or refs & nos_ids or "Stage de 7 semaines" in sujet:
                    nom = envoyes.get(exp, {}).get("nom") or par_dom.get(exp.split("@")[1]) or \
                          next((e["nom"] for e in envoyes.values() if e.get("message_id") in refs), None) or exp
                    auto = m.get("Auto-Submitted", "no") != "no" or m.get("X-Autoreply") or m.get("X-Autorespond")
                    cat = ("antispam" if ANTISPAM.search(sujet + " " + t[:1500]) and re.search(r"https?://", brut) and not POSITIF.search(t[:600]) else
                           "absence" if auto or ABSENCE.search(sujet) else
                           "redirection" if REDIRIGE.search(t[:1500]) else
                           "refus" if NEGATIF.search(t[:1500]) else "positif" if POSITIF.search(t[:1500]) else "question")
                elif ANTISPAM.search(sujet):
                    nom = trouver(brut, envoyes)
                    if nom:
                        cat = "antispam"
                if cat:
                    nouveaux.append({"date": maintenant().isoformat(timespec="minutes"), "compte": compte, "de": exp, "nom": nom,
                                     "cat": cat, "sujet": sujet, "texte": t[:1500]})
        im.logout()

    corps, sujet = [], None
    if nouveaux:
        nouveaux.sort(key=lambda x: ORDRE.index(x["cat"]))
        compte_cat = {c: [x for x in nouveaux if x["cat"] == c] for c in ORDRE}
        bouts = [f"{len(v)} {NOMS[c][len(v) > 1]}" for c, v in compte_cat.items() if v]
        tete = next((x["nom"] for x in nouveaux if x["cat"] in ("positif", "question")), None)
        sujet = "Stage : " + ", ".join(bouts) + (f" (dont {tete})" if tete else "")
        for x in nouveaux:
            corps.append(f"■ {x['nom']} — {x['cat'].upper()}\nArrivé sur : {COMPTES[x['compte']]}  |  de : {x['de']}\nObjet : {x['sujet']}\n"
                         f"À faire : {FAIRE[x['cat']]}\n\n{x['texte'][:900] if x['cat'] not in ('rebond',) else ''}\n")
    t = maintenant()
    jour = t.strftime("%Y-%m-%d")
    if t.hour >= 17 and t.minute >= 30 or t.hour >= 18:
        if jour not in lect["recaps"] and t.weekday() < 5:
            file = charger("file", [])
            faits = set(envoyes) | set(env.get("exclus", []))
            reste = sum(1 for c in file if c["to"].lower() not in faits)
            n = sum(1 for e in envoyes.values() if e["date"].startswith(jour))
            rep = [x for x in lect["messages"] + nouveaux if x["date"].startswith(jour)]
            corps.append(f"Bilan du jour : {n} candidatures envoyées, {len(rep)} retours aujourd'hui, {len(envoyes)} envoyées en tout.\n"
                         f"Il reste {reste} entreprises dans la file" + (" : demande à Claude d'en trouver d'autres." if reste < 150 else "."))
            sujet = sujet or f"Stage : bilan du jour, {n} envoyées"
            lect["recaps"].append(jour)
    if ESSAI:
        if os.environ.get("GITHUB_ACTIONS"):      # GitHub logs are public: counts only
            print(len(nouveaux), "nouveaux retours (détail masqué)"); return
        print(sujet); print("\n".join(corps)); return
    if sujet and "--init" not in sys.argv:      # --init: marks what is already there as seen, without a digest
        m = EmailMessage()
        m["From"] = formataddr(("Robot stage", COMPTES["majnir07"]))
        m["To"] = NOTIF
        m["Subject"] = sujet
        m.set_content("\n".join(corps) + "\n\nTous les retours sont aussi dans tes boîtes Gmail (majnir07 et rayan070).")
        s = smtp("majnir07"); s.send_message(m); s.quit()
    lect["vus"] = sorted(vus)[-5000:]
    lect["messages"] += nouveaux
    sauver("lectures", lect)
    publier("chiffre/lectures.json.enc", "lecture")
    if any(x["cat"] == "rebond" for x in nouveaux):
        print("rebonds : adresses retirées")
        sauver("envois_exclus", sorted(set(env.get("exclus", []))))
        publier("chiffre/envois_exclus.json.enc", "lecture")
    print(len(nouveaux), "nouveaux retours")


if __name__ == "__main__":
    main()
