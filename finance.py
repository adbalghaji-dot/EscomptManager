"""Calculs financiers de l'escompte (Decimal pour une précision au millime).

Conventions : année commerciale de 360 jours (diviseur 36000 avec un taux en %),
TVA de 19 % sur les commissions, jours facturés = max(jours réels, minimum de la banque).
"""
from datetime import timedelta
from decimal import Decimal as D, ROUND_HALF_UP

TVA = D("0.19")
MILLIME = D("0.001")
BASE = D(36000)  # 360 jours x 100 (le taux est exprimé en %)
UNITES = {"annees": D(100), "mois": D(1200)}  # "jours" : 100 x base (360, 365 ou 366)


def q(x):
    return x.quantize(MILLIME, ROUND_HALF_UP)


def _d(x):
    return D(str(x))


def jours(remise, echeance):
    return (echeance - remise).days


# =====================================================================
# 1. INTÉRÊTS SIMPLES
# =====================================================================
def interets_simples(capital, taux, duree, unite="jours", base_jours=360):
    """I = C·t·n/100 (années), C·t·n/1200 (mois), C·t·n/(100·base) (jours). Cn = C + I."""
    if unite not in ("annees", "mois", "jours"):
        raise ValueError("Unité invalide (annees, mois ou jours).")
    c, t, n = _d(capital), _d(taux), _d(duree)
    div = UNITES[unite] if unite != "jours" else D(base_jours) * 100
    i = c * t * n / div
    return {"interet": float(q(i)), "valeur_acquise": float(q(c + i)),
            "diviseur": float(div), "base_jours": base_jours if unite == "jours" else None}


def comparer_bases(capital, taux, nb_jours):
    """Année commerciale (360 j) contre année civile (365 ou 366 j)."""
    return [{"base": b, **interets_simples(capital, taux, nb_jours, "jours", b)} for b in (360, 365, 366)]


def nb_jours(d1, d2):
    """Nombre de jours exact contre nombre de jours « mois de 30 jours » (30/360)."""
    j1, j2 = min(d1.day, 30), min(d2.day, 30)
    return {"exact": (d2 - d1).days,
            "commercial": (d2.year - d1.year) * 360 + (d2.month - d1.month) * 30 + (j2 - j1)}


# =====================================================================
# 2. ESCOMPTE COMMERCIAL ET ESCOMPTE RATIONNEL
# =====================================================================
def escompte_commercial(nominal, taux, n):
    """En dehors : E = N·t·n/36000 ; valeur actuelle = N - E."""
    N, t, n = _d(nominal), _d(taux), _d(n)
    e = N * t * n / BASE
    return {"escompte": float(q(e)), "valeur_actuelle": float(q(N - e))}


def escompte_rationnel(nominal, taux, n):
    """En dedans : Er = N·t·n/(36000 + t·n) ; valeur actuelle = N/(1 + t·n/36000)."""
    N, t, n = _d(nominal), _d(taux), _d(n)
    er = N * t * n / (BASE + t * n)
    return {"escompte": float(q(er)), "valeur_actuelle": float(q(N - er))}


def comparer_methodes(nominal, taux, n):
    """Les deux méthodes sur le même effet + vérification de E - Er = Er·t·n/36000."""
    N, t, nn = _d(nominal), _d(taux), _d(n)
    e = N * t * nn / BASE
    er = N * t * nn / (BASE + t * nn)
    ecart, attendu = e - er, er * t * nn / BASE
    return {"commercial": escompte_commercial(nominal, taux, n),
            "rationnel": escompte_rationnel(nominal, taux, n),
            "ecart": float(q(ecart)), "ecart_attendu": float(q(attendu)),
            "relation_verifiee": abs(ecart - attendu) < D("1e-9")}


# =====================================================================
# 3. TAUX NOMINAL, TAUX RÉEL, TAUX ÉQUIVALENT
# =====================================================================
def taux_reel(nominal, retenues, n):
    """Taux réel d'escompte : Tr = 36000·A / (Vn·n), avec Vn = N - A (valeur nette)."""
    N, a, nn = _d(nominal), _d(retenues), _d(n)
    vn = N - a
    if vn <= 0 or nn <= 0:
        raise ValueError("Valeur nette ou durée invalide pour le taux réel.")
    return float((a * BASE / (vn * nn)).quantize(MILLIME, ROUND_HALF_UP))


def taux_equivalent(taux, n):
    """Taux de placement équivalent (sans commissions) : t' = t / (1 - t·n/36000)."""
    t, nn = _d(taux), _d(n)
    return float((t / _facteur(t, nn)).quantize(MILLIME, ROUND_HALF_UP))


def _facteur(t, n):
    f = 1 - t * n / BASE
    if f <= 0:
        raise ValueError("t·n/36000 doit rester inférieur à 1 (durée ou taux trop élevé).")
    return f


# =====================================================================
# OFFRE D'UNE BANQUE POUR UN EFFET
# =====================================================================
def offre(bank, montant, nb_jours):
    """Offre d'une banque pour un effet. bank = dict issu de la table banks."""
    base = {"bank_id": bank["id"], "name": bank["name"], "ok": False}
    if nb_jours <= 0:
        return {**base, "raison": "Échéance invalide"}
    if nb_jours > bank["echeance_max"]:
        return {**base, "raison": f"Échéance max {bank['echeance_max']} j"}
    m = _d(montant)
    jb = max(nb_jours, bank["jours_min"])
    agios = q(m * _d(bank["taux"]) * jb / BASE)
    com_ht = q(m * _d(bank["commission"]) / D(100) + _d(bank["frais_fixes"]))
    tva = q(com_ht * TVA)
    cout = agios + com_ht + tva
    tr = taux_reel(m, cout, nb_jours) if 0 < cout < m else 0.0
    return {
        **base, "ok": True, "jours_factures": jb,
        "agios": float(agios), "commissions": float(com_ht + tva),
        "cout": float(cout), "net": float(q(m - cout)),
        "taux_nominal": float(bank["taux"]), "taux_reel": tr,
        "taeg": tr,  # alias conservé pour l'interface existante : c'est désormais le taux réel
    }


# =====================================================================
# 4. BORDEREAU : MÉTHODE DES NOMBRES ET DIVISEUR FIXE
# =====================================================================
def bordereau_calcul(bank, effets, remise):
    """effets : dicts avec numero, client, montant, echeance (ISO). remise : date.
    nombre = N·n/100 ; diviseur fixe D = 360/t ; agios = somme des nombres / D."""
    from datetime import date as _date
    t = _d(bank["taux"])
    lignes, nominal, s_nombres, s_agios_i, com_ht_t, tva_t, s_nn = [], D(0), D(0), D(0), D(0), D(0), D(0)
    for e in effets:
        n = jours(remise, _date.fromisoformat(e["echeance"]))
        jb = max(n, bank["jours_min"])
        N = _d(e["montant"])
        nombre = N * jb / 100
        agios_i = q(nombre * t / 360)
        com = q(N * _d(bank["commission"]) / D(100) + _d(bank["frais_fixes"]))
        tva = q(com * TVA)
        lignes.append({"numero": e["numero"], "client": e["client"], "echeance": e["echeance"],
                       "montant": float(N), "jours": n, "jours_factures": jb,
                       "nombre": float(nombre), "agios": float(agios_i)})
        nominal += N; s_nombres += nombre; s_agios_i += agios_i
        com_ht_t += com; tva_t += tva; s_nn += N * n
    agios = q(s_nombres * t / 360) if t > 0 else D(0)
    retenues = agios + com_ht_t + tva_t
    net = nominal - retenues
    n_moy = s_nn / nominal if nominal > 0 else D(0)
    tr = float((retenues * BASE / (net * n_moy)).quantize(MILLIME, ROUND_HALF_UP)) if net > 0 and n_moy > 0 else 0.0
    return {"lignes": lignes, "nominal": float(nominal), "somme_nombres": float(s_nombres),
            "taux": float(t), "diviseur_fixe": float((D(360) / t).quantize(D("0.0001"))) if t > 0 else None,
            "agios": float(agios), "commissions_ht": float(com_ht_t), "tva": float(tva_t),
            "retenues": float(retenues), "net": float(q(net)),
            "duree_moyenne": float(n_moy.quantize(D("0.01"))), "taux_reel": tr,
            "ecart_arrondi": float(agios - s_agios_i)}


# =====================================================================
# 5. ÉQUIVALENCE, ÉCHÉANCE MOYENNE, EFFET DE REMPLACEMENT (escompte commercial)
# =====================================================================
def equivalence(nominal1, n1, n2, taux, nominal2=None):
    """Deux effets sont équivalents à une date si leurs valeurs actuelles sont égales.
    Renvoie le nominal N2 équivalent à N1 (échéance n1) pour une échéance n2."""
    t, N1 = _d(taux), _d(nominal1)
    va1 = N1 * _facteur(t, _d(n1))
    n2_eq = va1 / _facteur(t, _d(n2))
    res = {"va1": float(q(va1)), "nominal2_equivalent": float(q(n2_eq))}
    if nominal2 is not None:
        va2 = _d(nominal2) * _facteur(t, _d(n2))
        res.update(va2=float(q(va2)), equivalents=abs(va1 - va2) < D("0.0005"))
    return res


def _echeance_moyenne(effets, remise):
    """n = somme(Ni·ni) / somme(Ni), ni = jours entre la date de remise et l'échéance."""
    from datetime import date as _date
    tot = sum(_d(e["montant"]) for e in effets)
    if tot <= 0:
        raise ValueError("Aucun effet à regrouper.")
    n = sum(_d(e["montant"]) * jours(remise, _date.fromisoformat(e["echeance"])) for e in effets) / tot
    return {"jours": float(n.quantize(D("0.001"))), "date": (remise + timedelta(days=int(n.to_integral_value(ROUND_HALF_UP)))).isoformat(),
            "somme_nominaux": float(tot), "_n": n}


def echeance_moyenne(effets, remise):
    r = _echeance_moyenne(effets, remise)
    r.pop("_n")
    return r


def remplacement(effets, taux, remise, echeance_cible):
    """Effet unique N' de remplacement : valeur actuelle de N' = somme des valeurs actuelles."""
    from datetime import date as _date
    t = _d(taux)
    detail, va_tot = [], D(0)
    for e in effets:
        n = jours(remise, _date.fromisoformat(e["echeance"]))
        va = _d(e["montant"]) * _facteur(t, D(n))
        va_tot += va
        detail.append({"numero": e.get("numero"), "montant": float(e["montant"]), "jours": n, "valeur_actuelle": float(q(va))})
    moy = _echeance_moyenne(effets, remise)
    n_cible = jours(remise, echeance_cible)
    nominal = va_tot / _facteur(t, D(n_cible))
    verif = va_tot / _facteur(t, moy.pop("_n"))  # à l'échéance moyenne exacte, N' = somme des nominaux
    return {"detail": detail, "somme_va": float(q(va_tot)), "echeance_moyenne": moy,
            "jours_cible": n_cible, "nominal_remplacement": float(q(nominal)),
            "nominal_a_echeance_moyenne": float(q(verif))}


# =====================================================================
# 6. AIDE À LA DÉCISION
# =====================================================================
def escompter_ou_attendre(o, nb_jours, taux_decouvert):
    """Compare le coût de l'escompte au coût d'un découvert qui procurerait la même trésorerie."""
    if not o["ok"]:
        return {"ok": False, "raison": o["raison"]}
    net, cout = _d(o["net"]), _d(o["cout"])
    interet = q(net * _d(taux_decouvert) * nb_jours / BASE)
    escompter = cout <= interet
    return {"ok": True, "cout_escompte": float(cout), "cout_decouvert": float(interet),
            "economie": float(abs(interet - cout)), "taux_reel": o["taux_reel"],
            "verdict": "escompter" if escompter else "decouvert",
            "conseil": ("Escompter l'effet coûte moins cher qu'un découvert à ce taux."
                        if escompter else
                        "Un découvert à ce taux coûte moins cher que l'escompte. "
                        "Sans besoin de trésorerie avant l'échéance, attendre ne coûte rien.")}


def simulation_impaye(montant, agios, commissions, solde, frais_retour=0, taux_retard=0, jours_retard=0):
    """Impayé à l'échéance : la banque reprend le nominal ; frais de retour et intérêts de retard en plus."""
    m = _d(montant)
    interets = q(m * _d(taux_retard) * _d(jours_retard) / BASE)
    debit = m + _d(frais_retour) + interets
    return {"reprise": float(m), "frais_retour": float(_d(frais_retour)), "interets_retard": float(interets),
            "total_debite": float(q(debit)), "solde_apres": float(q(_d(solde) - debit)),
            "cout_total": float(q(_d(agios) + _d(commissions) + _d(frais_retour) + interets))}


def croisements(banks, montant, max_jours=180):
    """Seuils de rentabilité : jours à partir desquels la meilleure banque change."""
    meilleur, res = None, []
    for j in range(1, max_jours + 1):
        ok = [o for o in (offre(b, montant, j) for b in banks) if o["ok"]]
        if not ok:
            continue
        best = max(ok, key=lambda o: o["net"])
        if best["bank_id"] != meilleur:
            res.append({"jour": j, "bank_id": best["bank_id"], "name": best["name"], "net": best["net"]})
            meilleur = best["bank_id"]
    return res


# =====================================================================
# COMPARATEUR
# =====================================================================
def courbe(banks, montant, max_jours=180, pas=5):
    """Net reçu selon le nombre de jours : montre où la meilleure banque change."""
    axe = list(range(pas, max_jours + 1, pas))
    series = []
    for b in banks:
        vals = []
        for j in axe:
            o = offre(b, montant, j)
            vals.append(o["net"] if o["ok"] else None)
        series.append({"name": b["name"], "values": vals})
    return {"jours": axe, "series": series}


def comparer(banks, montant, remise, echeance):
    nb = jours(remise, echeance)
    offres = [offre(b, montant, nb) for b in banks]
    ok = sorted([o for o in offres if o["ok"]], key=lambda o: o["net"], reverse=True)
    gain = round(ok[0]["net"] - ok[-1]["net"], 3) if len(ok) > 1 else 0.0
    return {
        "jours": nb, "offres": offres,
        "meilleure": ok[0]["bank_id"] if ok else None,
        "pire": ok[-1]["name"] if len(ok) > 1 else None,
        "gain_max": gain, "courbe": courbe(banks, montant),
        "croisements": croisements(banks, montant),
    }
