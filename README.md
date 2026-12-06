# EscomptManager

Gestion de l'escompte d'effets de commerce : comparateur de banques, comptes, graphiques interactifs, export PDF,
et un module de **cours appliqué** (intérêts simples, escompte commercial et rationnel, méthode des nombres,
équivalence, aide à la décision).

## Lancer
    pip install -r requirements.txt
    python app.py          # puis ouvrir http://127.0.0.1:5000
    # cours appliqué :     http://127.0.0.1:5000/theorie

Tests unitaires (valeurs calculées à la main) :

    python -m unittest discover -s tests -v

## Structure
- `app.py`      serveur Flask et API JSON (tous les boutons appellent cette API)
- `finance.py`  calculs financiers (voir le tableau des formules ci-dessous)
- `db.py`       schéma SQLite + données de démonstration (fichier `escomptmanager.db` créé au premier lancement)
- `report.py`   export PDF (ReportLab) : rapport complet, comparatif, effets, bordereau, méthodes
- `templates/`, `static/`  interface web (`templates/theorie.html` : page du cours appliqué)
- `tests/test_finance.py`  20 tests, un par formule du cours

## Conventions
- Année commerciale de **360 jours** (diviseur 36000 avec un taux en %).
- TVA de **19 %** sur les commissions (pas sur les agios).
- Jours facturés = max(jours réels, minimum de la banque). Montants arrondis au millime (TND).
- Les taux et commissions des banques sont **fictifs** : modifiez-les dans le comparateur, ils sont enregistrés.

## Formules implémentées (`finance.py`)
| Notion | Formule | Fonction |
|---|---|---|
| Intérêt simple | I = C·t·n / 100 (années), / 1200 (mois), / 36000 (jours) ; Cn = C + I | `interets_simples` |
| Année civile ou commerciale | 360, 365 ou 366 jours ; jours exacts ou mois de 30 jours | `comparer_bases`, `nb_jours` |
| Escompte commercial | E = N·t·n / 36000 ; Va = N - E | `escompte_commercial` |
| Escompte rationnel | Er = N·t·n / (36000 + t·n) ; Va = N / (1 + t·n/36000) | `escompte_rationnel` |
| Relation | E - Er = Er·t·n / 36000 | `comparer_methodes` |
| Taux réel | Tr = 36000·A / (Vn·n), Vn = N - A (valeur nette) | `taux_reel` |
| Taux équivalent | t' = t / (1 - t·n/36000) | `taux_equivalent` |
| Méthode des nombres | nombre = N·n / 100 ; diviseur fixe D = 360 / t ; agios = somme des nombres / D | `bordereau_calcul` |
| Équivalence | N1·(1 - t·n1/36000) = N2·(1 - t·n2/36000) | `equivalence` |
| Échéance moyenne | n = somme(Ni·ni) / somme(Ni) | `echeance_moyenne` |
| Effet de remplacement | N' = somme des Va / (1 - t·n'/36000) | `remplacement` |
| Escompter ou découvert | coût de l'escompte contre Vn·td·n / 36000 | `escompter_ou_attendre` |
| Impayé | reprise du nominal + frais de retour + intérêts de retard | `simulation_impaye` |
| Seuil de rentabilité | jour où la meilleure banque change | `croisements` |

## API ajoutée
- `GET /theorie` : page du cours appliqué
- `POST /api/theorie/{interets,escompte,equivalence,remplacement,decision,impaye}`
- `GET /api/bordereau/detail?bank_id=&date_remise=` : détail nombres et diviseur fixe
- `GET /api/export/pdf?type=theorie&montant=&remise=&echeance=&taux_decouvert=` : rapport « méthodes »
- `POST /api/effets/<id>/statut` accepte désormais `frais_retour` (facultatif) pour un impayé

## Exemple fait à la main (identique à l'application)
Effet de 10 000 TND, taux 9 %, 60 jours :
- Commercial : E = 10000 × 9 × 60 / 36000 = **150,000** ; Va = 9 850,000
- Rationnel : Er = 5 400 000 / 36 540 = **147,783** ; Va = 9 852,217 ; E - Er = 2,217 = Er·t·n/36000
- Taux réel : Tr = 36000 × 150 / (9850 × 60) = **9,137 %** (> 9 % nominal)
- Bordereau de 10 000 (30 j) + 20 000 (60 j) à 9 % : nombres 3 000 + 12 000 = 15 000 ; D = 360/9 = 40 ; agios = **375,000**
- Échéance moyenne : (10000×30 + 20000×60) / 30000 = **50 jours** ; effet de remplacement = 29 625 / 0,9875 = **30 000**

## Notes
- Responsable : Ahmed Balghaji (table `settings`, clé `responsable`).
- Pour repartir de zéro : supprimer `escomptmanager.db`.
- La connexion bancaire est simulée : seuls les 4 derniers chiffres de l'IBAN sont stockés.
- Export PDF : rapport complet, comparatif, liste des effets, **bordereau de remise à l'escompte**
  (méthode des nombres, diviseur fixe, TVA sur commissions, net à créditer) et **rapport « méthodes »**.
- Le solde varie avec les opérations : net reçu à l'escompte (+), impayé (−, la banque reprend le montant),
  encaissements et paiements saisis à la main (onglet Comptes).
- Le « coût annuel » affiché par le comparateur est désormais le **taux réel** (le champ JSON `taeg` en est l'alias).
