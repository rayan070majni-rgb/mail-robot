"""Shared by envoi.py and lecture.py. Every data file is encrypted (openssl AES-256, key in the CLE_DONNEES secret),
so the repository can stay public: it holds code and encrypted blobs only. Logs never print a name or an address."""
import datetime, json, os, smtplib, subprocess, time, zoneinfo

ICI = os.path.dirname(os.path.abspath(__file__))
CHIFFRE = os.path.join(ICI, "chiffre")
PARIS = zoneinfo.ZoneInfo("Europe/Paris")
COMPTES = {"majnir07": "majnir07@gmail.com", "rayan070": "rayan070majni@gmail.com"}
MDP = {"majnir07": "MDP_MAJNIR07", "rayan070": "MDP_RAYAN070"}
NOTIF = "rayan070majni@gmail.com"      # where the reply digest goes
# no sending on public holidays or over Christmas (offices closed, mails pile up and get skipped)
FERIES = {"2026-12-24", "2026-12-25", "2026-12-26", "2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31", "2027-01-01",
          "2027-03-29", "2027-05-01", "2027-05-06", "2027-05-08", "2027-05-17", "2027-07-14", "2027-08-15", "2027-11-01", "2027-11-11"}


def cle():
    return os.environ["CLE_DONNEES"]


def _ossl(args, data):
    r = subprocess.run(["openssl", "enc", "-aes-256-cbc", "-md", "sha256", "-pbkdf2", "-iter", "200000", *args, "-pass", "env:CLE_DONNEES"],
                       input=data, capture_output=True, env={**os.environ, "CLE_DONNEES": cle()})
    if r.returncode:
        raise RuntimeError("openssl: " + r.stderr.decode()[:200])
    return r.stdout


def lire_bin(chemin):
    return _ossl(["-d"], open(chemin, "rb").read())


def ecrire_bin(chemin, data):
    open(chemin, "wb").write(_ossl(["-salt"], data))


def charger(nom, defaut):
    p = os.path.join(CHIFFRE, nom + ".json.enc")
    return json.loads(lire_bin(p)) if os.path.exists(p) else defaut


def sauver(nom, obj):
    ecrire_bin(os.path.join(CHIFFRE, nom + ".json.enc"), json.dumps(obj, ensure_ascii=False, indent=1).encode())


def maintenant():
    return datetime.datetime.now(PARIS)


def smtp(compte):
    s = smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60)
    s.login(COMPTES[compte], os.environ[MDP[compte]].replace(" ", ""))
    return s


def publier(fichier, message):
    """Commit one encrypted file and push it (rebasing on the other workflow's commits). Skipped outside GitHub Actions."""
    if not os.environ.get("GITHUB_ACTIONS"):
        return
    git = lambda *a: subprocess.run(["git", *a], cwd=ICI, capture_output=True, text=True)
    git("config", "user.name", "bot"); git("config", "user.email", "bot@users.noreply.github.com")  # the rebase needs it too
    git("add", fichier)
    if git("diff", "--cached", "--quiet").returncode == 0:
        return
    git("-c", "user.name=bot", "-c", "user.email=bot@users.noreply.github.com", "commit", "-q", "-m", message)
    for essai in range(5):
        if git("pull", "-q", "--rebase").returncode != 0:
            git("rebase", "--abort")
            print("pull:", git("status", "--short").stdout[-300:], flush=True)
        if git("push", "-q").returncode == 0:
            return
        time.sleep(5 + 5 * essai)
    print("push impossible, on continue (les Envoyés de Gmail évitent les doublons)", flush=True)
