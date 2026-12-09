"""Récupère le calendrier de contributions des 12 derniers mois via l'API GraphQL de GitHub.

Écrit donnees/contributions.json : {"total": int, "semaines": [[{"date": "AAAA-MM-JJ", "n": int}, ...], ...]}
Jeton : PROFIL_TOKEN (facultatif, compte aussi les contributions privées) ou GITHUB_TOKEN.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
PROFIL = json.loads((RACINE / "donnees" / "profil.json").read_text(encoding="utf-8"))

REQUETE = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}
"""


def main() -> None:
    jeton = os.environ.get("PROFIL_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not jeton:
        sys.exit("Aucun jeton : définir PROFIL_TOKEN ou GITHUB_TOKEN.")
    corps = json.dumps({"query": REQUETE, "variables": {"login": PROFIL["utilisateur"]}}).encode()
    req = urllib.request.Request(
        "https://api.github.com/graphql", data=corps,
        headers={"Authorization": f"bearer {jeton}", "Content-Type": "application/json",
                 "User-Agent": "profil-cartes"})
    with urllib.request.urlopen(req, timeout=30) as r:
        rep = json.load(r)
    if "errors" in rep:
        sys.exit(f"Erreur GraphQL : {rep['errors']}")
    cal = rep["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    sortie = {
        "total": cal["totalContributions"],
        "semaines": [[{"date": j["date"], "n": j["contributionCount"]} for j in s["contributionDays"]]
                     for s in cal["weeks"]],
    }
    (RACINE / "donnees" / "contributions.json").write_text(json.dumps(sortie), encoding="utf-8")
    print(f"{sortie['total']} contributions récupérées")


if __name__ == "__main__":
    main()
