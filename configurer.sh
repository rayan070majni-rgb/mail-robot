#!/bin/bash
# À lancer une seule fois par Rayan : demande les deux mots de passe d'application Gmail (rien ne s'affiche quand tu tapes),
# vérifie qu'ils marchent, puis les range dans les secrets GitHub du dépôt et dans ../.env (seulement sur ce Mac).
set -e
cd "$(dirname "$0")"
REPO=$(git remote get-url origin | sed -E 's#.*github.com[:/](.*)\.git#\1#; s#.*github.com[:/](.*)#\1#')
ENVF="../.env"
demande() { osascript -e "text returned of (display dialog \"Colle le mot de passe d'application de $1 puis clique OK\" default answer \"\" with hidden answer with title \"Robot stage\" giving up after 600)"; }
A=$(demande majnir07@gmail.com)
B=$(demande rayan070majni@gmail.com)
A=${A// /}; B=${B// /}
for P in "majnir07@gmail.com:$A" "rayan070majni@gmail.com:$B"; do
  python3 - "$P" <<'PY'
import smtplib, sys
u, p = sys.argv[1].split(":", 1)
try:
    s = smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30); s.login(u, p); s.quit(); print("OK  ", u)
except smtplib.SMTPAuthenticationError:
    print("ÉCHEC", u, ": mot de passe refusé"); sys.exit(1)
PY
done
CLE=$(grep '^CLE_DONNEES=' "$ENVF" | cut -d= -f2-)
gh secret set MDP_MAJNIR07 -R "$REPO" -b "$A"
gh secret set MDP_RAYAN070 -R "$REPO" -b "$B"
gh secret set CLE_DONNEES -R "$REPO" -b "$CLE"
grep -v '^MDP_MAJNIR07=\|^MDP_RAYAN070=' "$ENVF" > "$ENVF.tmp" || true
printf 'MDP_MAJNIR07=%s\nMDP_RAYAN070=%s\n' "$A" "$B" >> "$ENVF.tmp"
mv "$ENVF.tmp" "$ENVF"; chmod 600 "$ENVF"
echo "C'est bon : le robot peut envoyer et lire. Tu peux fermer ce terminal."
