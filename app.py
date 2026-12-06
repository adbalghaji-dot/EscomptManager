"""EscomptManager : serveur Flask (API JSON + interface web)."""
import io
from datetime import date, timedelta

from flask import Flask, abort, jsonify, render_template, request, send_file

import db
import finance
import report

app = Flask(__name__)
db.init()


# ---------- utilitaires ----------
def rows(sql, *a):
    with db.conn() as c:
        return [dict(r) for r in c.execute(sql, a).fetchall()]


def one(sql, *a):
    r = rows(sql, *a)
    return r[0] if r else None


def run(sql, *a):
    with db.conn() as c:
        return c.execute(sql, a).lastrowid


def parse_date(s):
    try:
        return date.fromisoformat(s)
    except (TypeError, ValueError):
        abort(400, "Date invalide (format AAAA-MM-JJ attendu).")


def positive(v, nom="montant"):
    try:
        v = float(v)
    except (TypeError, ValueError):
        abort(400, f"Le {nom} doit être un nombre.")
    if v <= 0:
        abort(400, f"Le {nom} doit être positif.")
    return v


def nombre(v, nom, mini=0.0, maxi=None):
    """Nombre >= mini (et <= maxi si précisé) ; 0 accepté par défaut."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        abort(400, f"Le champ « {nom} » doit être un nombre.")
    if v < mini or (maxi is not None and v > maxi):
        abort(400, f"Le champ « {nom} » est hors limites.")
    return v


def duree(p):
    """Nombre de jours : champ « jours », sinon écart entre date_remise et echeance."""
    if p.get("jours") not in (None, ""):
        return int(nombre(p["jours"], "jours", 1))
    return finance.jours(parse_date(p.get("date_remise")), parse_date(p.get("echeance")))


def banks():
    return rows("SELECT * FROM banks ORDER BY id")


def choisir_effets(p):
    """Effets désignés par effet_ids (base) ou saisis à la main (montant, echeance)."""
    if p.get("effet_ids"):
        ids = [int(i) for i in p["effet_ids"]]
        eff = rows(f"SELECT * FROM effets WHERE id IN ({','.join('?' * len(ids))}) ORDER BY echeance", *ids)
    else:
        eff = [{"numero": e.get("numero") or f"Effet {i}", "client": e.get("client", ""),
                "montant": positive(e.get("montant")), "echeance": parse_date(e.get("echeance")).isoformat()}
               for i, e in enumerate(p.get("effets") or [], 1)]
    if not eff:
        abort(400, "Sélectionnez au moins un effet.")
    return eff


@app.errorhandler(400)
def bad_request(e):
    return jsonify(error=e.description), 400


@app.errorhandler(ValueError)
def value_error(e):
    return jsonify(error=str(e)), 400


@app.errorhandler(404)
def not_found(e):
    return jsonify(error="Introuvable."), 404


# ---------- pages ----------
@app.get("/")
def index():
    return render_template("index.html")


@app.get("/theorie")
def theorie():
    """Page de cours appliqué : intérêts simples, escompte, bordereau, équivalence, décision."""
    return render_template("theorie.html")


# ---------- tableau de bord ----------
STATUTS = ("portefeuille", "escompte", "encaisse", "impaye")


def kpis():
    """Montants selon l'état des effets + solde total des comptes."""
    etats = {k: {"nb": 0, "montant": 0.0, "net": 0.0} for k in STATUTS}
    for r in rows("SELECT statut, COUNT(*) nb, COALESCE(SUM(montant),0) montant, COALESCE(SUM(net),0) net FROM effets GROUP BY statut"):
        etats[r["statut"]] = {"nb": r["nb"], "montant": r["montant"], "net": r["net"]}
    s = one("SELECT COALESCE(SUM(solde),0) s, COUNT(*) n FROM accounts")
    return {"etats": etats, "solde_total": s["s"], "comptes_nb": s["n"]}


@app.get("/api/dashboard")
def dashboard():
    r = one("SELECT value FROM settings WHERE key='responsable'")
    return jsonify(responsable=r["value"], kpis=kpis(), today=date.today().isoformat())


@app.get("/api/transactions")
def get_transactions():
    lim = request.args.get("limit", 50, type=int)
    return jsonify(rows("""SELECT t.*, a.name AS compte, b.name AS banque FROM transactions t
                           JOIN accounts a ON a.id=t.account_id JOIN banks b ON b.id=a.bank_id
                           ORDER BY t.date DESC, t.id DESC LIMIT ?""", lim))


# ---------- banques & comparateur ----------
@app.get("/api/banks")
def get_banks():
    return jsonify(banks())


@app.put("/api/banks/<int:bid>")
def put_bank(bid):
    p = request.get_json() or {}
    if not one("SELECT id FROM banks WHERE id=?", bid):
        abort(404)
    vals = []
    for k in ("taux", "commission", "frais_fixes", "jours_min", "echeance_max"):
        try:
            v = float(p[k])
        except (KeyError, TypeError, ValueError):
            abort(400, f"Valeur invalide : {k}.")
        if v < 0 or (k in ("jours_min", "echeance_max") and v < 1):
            abort(400, f"Valeur invalide : {k}.")
        vals.append(int(v) if k in ("jours_min", "echeance_max") else v)
    run("UPDATE banks SET taux=?,commission=?,frais_fixes=?,jours_min=?,echeance_max=? WHERE id=?", *vals, bid)
    return jsonify(ok=True)


@app.post("/api/compare")
def compare():
    p = request.get_json() or {}
    return jsonify(finance.comparer(banks(), positive(p.get("montant")), parse_date(p.get("date_remise")), parse_date(p.get("echeance"))))


# ---------- effets ----------
SELECT_EFFETS = """SELECT e.*, b.name AS banque FROM effets e LEFT JOIN banks b ON b.id=e.bank_id"""


@app.get("/api/effets")
def get_effets():
    lim = request.args.get("limit", type=int)
    sql = SELECT_EFFETS + " ORDER BY e.id DESC" + (" LIMIT ?" if lim else "")
    return jsonify(rows(sql, *([lim] if lim else [])))


def next_numero():
    n = one("SELECT COUNT(*) n FROM effets")["n"] + 401
    while one("SELECT 1 FROM effets WHERE numero=?", f"EF-{date.today().year}-{n:04d}"):
        n += 1
    return f"EF-{date.today().year}-{n:04d}"


@app.post("/api/effets")
def add_effet():
    p = request.get_json() or {}
    client = (p.get("client") or "").strip()
    if not client:
        abort(400, "Le client est obligatoire.")
    ech = parse_date(p.get("echeance"))
    eid = run("INSERT INTO effets(numero,client,montant,echeance) VALUES (?,?,?,?)",
              next_numero(), client, positive(p.get("montant")), ech.isoformat())
    return jsonify(id=eid), 201


def mouvement(c, acc, montant, libelle, jour):
    """Enregistre une opération sur un compte et met à jour le solde. montant > 0 = crédit, < 0 = débit."""
    nouveau = round(acc["solde"] + montant, 3)
    c.execute("UPDATE accounts SET solde=? WHERE id=?", (nouveau, acc["id"]))
    c.execute("INSERT INTO transactions(account_id,date,libelle,montant,solde_apres) VALUES (?,?,?,?,?)",
              (acc["id"], jour, libelle, round(montant, 3), nouveau))
    return nouveau


@app.post("/api/effets/<int:eid>/statut")
def set_statut(eid):
    body = request.get_json() or {}
    s = body.get("statut")
    frais = nombre(body.get("frais_retour", 0), "frais_retour")
    if s not in ("encaisse", "impaye"):
        abort(400, "Statut invalide.")
    e = one("SELECT * FROM effets WHERE id=?", eid)
    if not e:
        abort(404)
    if e["statut"] != "escompte":
        abort(400, "Seul un effet escompté peut être encaissé ou déclaré impayé.")
    nouveau = None
    with db.conn() as c:
        c.execute("UPDATE effets SET statut=? WHERE id=?", (s, eid))
        if s == "impaye":  # la banque reprend le montant de l'effet (contre-passation)
            acc = c.execute("SELECT * FROM accounts WHERE bank_id=? ORDER BY id LIMIT 1", (e["bank_id"],)).fetchone()
            if acc:
                nouveau = mouvement(c, acc, -e["montant"], f"Impayé {e['numero']}", date.today().isoformat())
                if frais:
                    nouveau = mouvement(c, acc, -frais, f"Frais de retour {e['numero']}", date.today().isoformat())
    return jsonify(ok=True, nouveau_solde=nouveau)


@app.delete("/api/effets/<int:eid>")
def del_effet(eid):
    run("DELETE FROM effets WHERE id=?", eid)
    return jsonify(ok=True)


@app.post("/api/escompte")
def escompter():
    p = request.get_json() or {}
    bank = one("SELECT * FROM banks WHERE id=?", p.get("bank_id"))
    if not bank:
        abort(400, "Banque inconnue.")
    remise, ech = parse_date(p.get("date_remise")), parse_date(p.get("echeance"))
    effet = one("SELECT * FROM effets WHERE id=?", p.get("effet_id")) if p.get("effet_id") else None
    if effet and effet["statut"] != "portefeuille":
        abort(400, "Cet effet est déjà escompté.")
    montant = effet["montant"] if effet else positive(p.get("montant"))
    o = finance.offre(bank, montant, finance.jours(remise, ech))
    if not o["ok"]:
        abort(400, f"{bank['name']} refuse cette échéance ({o['raison']}).")
    if effet:
        eid, numero = effet["id"], effet["numero"]
    else:
        client = (p.get("client") or "").strip() or "Client non précisé"
        numero = next_numero()
        eid = run("INSERT INTO effets(numero,client,montant,echeance) VALUES (?,?,?,?)", numero, client, montant, ech.isoformat())
    with db.conn() as c:
        c.execute("UPDATE effets SET statut='escompte', bank_id=?, date_remise=?, echeance=?, agios=?, commissions=?, net=? WHERE id=?",
                  (bank["id"], remise.isoformat(), ech.isoformat(), o["agios"], o["commissions"], o["net"], eid))
        acc = c.execute("SELECT * FROM accounts WHERE bank_id=? ORDER BY id LIMIT 1", (bank["id"],)).fetchone()
        nouveau = None
        if acc:
            nouveau = mouvement(c, acc, o["net"], f"Escompte {numero}", remise.isoformat())
    return jsonify(numero=numero, net=o["net"], banque=bank["name"], nouveau_solde=nouveau)


# ---------- comptes ----------
@app.get("/api/accounts")
def get_accounts():
    return jsonify(rows("SELECT a.*, b.name AS banque FROM accounts a JOIN banks b ON b.id=a.bank_id ORDER BY a.id"))


@app.post("/api/accounts")
def add_account():
    """Démonstration : aucun identifiant bancaire réel n'est stocké (seulement les 4 derniers chiffres)."""
    p = request.get_json() or {}
    iban = "".join(str(p.get("iban", "")).split())
    if len(iban) < 8:
        abort(400, "RIB / IBAN trop court.")
    if not one("SELECT id FROM banks WHERE id=?", p.get("bank_id")):
        abort(400, "Banque inconnue.")
    try:
        solde = float(p.get("solde") or 0)
    except ValueError:
        abort(400, "Solde invalide.")
    name = (p.get("name") or "Compte courant").strip()
    aid = run("INSERT INTO accounts(bank_id,name,iban_masque,solde) VALUES (?,?,?,?)", p["bank_id"], name, "••••" + iban[-4:], solde)
    run("INSERT INTO transactions(account_id,date,libelle,montant,solde_apres) VALUES (?,?,?,?,?)",
        aid, date.today().isoformat(), "Solde initial", solde, solde)
    return jsonify(id=aid), 201


@app.delete("/api/accounts/<int:aid>")
def del_account(aid):
    run("DELETE FROM accounts WHERE id=?", aid)
    return jsonify(ok=True)


@app.post("/api/accounts/<int:aid>/transactions")
def add_transaction(aid):
    p = request.get_json() or {}
    acc = one("SELECT * FROM accounts WHERE id=?", aid)
    if not acc:
        abort(404)
    montant = positive(p.get("montant"))
    if p.get("type") not in ("credit", "debit"):
        abort(400, "Type d'opération invalide.")
    libelle = (p.get("libelle") or "").strip() or ("Encaissement" if p["type"] == "credit" else "Paiement")
    jour = parse_date(p.get("date") or date.today().isoformat()).isoformat()
    with db.conn() as c:
        nouveau = mouvement(c, acc, montant if p["type"] == "credit" else -montant, libelle, jour)
    return jsonify(nouveau_solde=nouveau), 201


@app.get("/api/bordereaux")
def get_bordereaux():
    """Remises à l'escompte disponibles : une par banque et par date de remise."""
    return jsonify(rows("""SELECT e.bank_id, b.name AS banque, e.date_remise, COUNT(*) nb, SUM(e.montant) total
                           FROM effets e JOIN banks b ON b.id=e.bank_id
                           WHERE e.statut!='portefeuille' AND e.date_remise IS NOT NULL
                           GROUP BY e.bank_id, e.date_remise ORDER BY e.date_remise DESC, b.name"""))


# ---------- cours appliqué (intérêts simples, escompte, équivalence, décision) ----------
@app.post("/api/theorie/interets")
def th_interets():
    p = request.get_json() or {}
    unite = p.get("unite", "jours")
    c, t, n = positive(p.get("capital"), "capital"), nombre(p.get("taux"), "taux", 0, 100), positive(p.get("duree"), "durée")
    res = {"principal": finance.interets_simples(c, t, n, unite)}
    if unite == "jours":
        res["bases"] = finance.comparer_bases(c, t, n)
    if p.get("date_debut") and p.get("date_fin"):
        res["jours"] = finance.nb_jours(parse_date(p["date_debut"]), parse_date(p["date_fin"]))
    return jsonify(res)


@app.post("/api/theorie/escompte")
def th_escompte():
    p = request.get_json() or {}
    return jsonify(finance.comparer_methodes(positive(p.get("montant")), nombre(p.get("taux"), "taux", 0, 100), duree(p)))


@app.post("/api/theorie/equivalence")
def th_equivalence():
    p = request.get_json() or {}
    n2 = p.get("nominal2")
    return jsonify(finance.equivalence(positive(p.get("nominal1"), "nominal 1"), nombre(p.get("jours1"), "jours 1"),
                                       nombre(p.get("jours2"), "jours 2"), nombre(p.get("taux"), "taux", 0, 100),
                                       positive(n2, "nominal 2") if n2 not in (None, "") else None))


@app.post("/api/theorie/remplacement")
def th_remplacement():
    p = request.get_json() or {}
    remise = parse_date(p.get("date_remise"))
    eff = choisir_effets(p)
    cible = parse_date(p["echeance"]) if p.get("echeance") else parse_date(finance.echeance_moyenne(eff, remise)["date"])
    return jsonify(finance.remplacement(eff, nombre(p.get("taux"), "taux", 0, 100), remise, cible))


@app.post("/api/theorie/decision")
def th_decision():
    p = request.get_json() or {}
    bank = one("SELECT * FROM banks WHERE id=?", p.get("bank_id"))
    if not bank:
        abort(400, "Banque inconnue.")
    montant, nb = positive(p.get("montant")), duree(p)
    o = finance.offre(bank, montant, nb)
    res = {"offre": o, "decision": finance.escompter_ou_attendre(o, nb, nombre(p.get("taux_decouvert"), "taux de découvert", 0, 100)),
           "croisements": finance.croisements(banks(), montant)}
    if o["ok"]:
        res["taux_equivalent"] = finance.taux_equivalent(bank["taux"], nb)
    return jsonify(res)


@app.post("/api/theorie/impaye")
def th_impaye():
    """Simulation (rien n'est enregistré) : effet escompté qui revient impayé."""
    p = request.get_json() or {}
    e = one("SELECT * FROM effets WHERE id=? AND statut='escompte'", p.get("effet_id"))
    if not e:
        abort(400, "Choisissez un effet escompté.")
    acc = one("SELECT * FROM accounts WHERE bank_id=? ORDER BY id LIMIT 1", e["bank_id"])
    return jsonify(finance.simulation_impaye(e["montant"], e["agios"] or 0, e["commissions"] or 0, acc["solde"] if acc else 0,
                                             nombre(p.get("frais_retour", 0), "frais de retour"),
                                             nombre(p.get("taux_retard", 0), "taux de retard", 0, 100),
                                             nombre(p.get("jours_retard", 0), "jours de retard")))


def bordereau_data(bank_id, dr):
    bank = one("SELECT * FROM banks WHERE id=?", bank_id)
    if not bank:
        abort(400, "Banque inconnue.")
    eff = rows(SELECT_EFFETS + " WHERE e.bank_id=? AND e.date_remise=? AND e.statut!='portefeuille' ORDER BY e.id",
               bank["id"], dr.isoformat())
    if not eff:
        abort(400, "Aucun effet remis à cette banque à cette date.")
    return bank, eff, finance.bordereau_calcul(bank, eff, dr)


@app.get("/api/bordereau/detail")
def bordereau_detail():
    dr = parse_date(request.args.get("date_remise"))
    bank, eff, calcul = bordereau_data(request.args.get("bank_id", type=int), dr)
    return jsonify(banque=bank["name"], net_enregistre=round(sum(e["net"] or 0 for e in eff), 3), **calcul)


# ---------- export PDF ----------
def ctx_theorie(resp, bs, montant, remise, ech, taux_decouvert):
    """Contexte du rapport « méthodes » : un exemple chiffré qui applique chaque formule du cours."""
    cmp_ = finance.comparer(bs, montant, remise, ech)
    if cmp_["meilleure"] is None:
        abort(400, "Aucune banque n'accepte cette échéance : impossible de construire l'exemple.")
    best = next(b for b in bs if b["id"] == cmp_["meilleure"])
    nb = cmp_["jours"]
    offre = next(o for o in cmp_["offres"] if o["bank_id"] == best["id"])
    ctx = {"responsable": resp, "params": {"montant": montant, "remise": remise, "echeance": ech}, "jours": nb,
           "banque": best, "offre": offre, "taux_decouvert": taux_decouvert,
           "interets": finance.interets_simples(montant, best["taux"], nb), "bases": finance.comparer_bases(montant, best["taux"], nb),
           "methodes": finance.comparer_methodes(montant, best["taux"], nb), "taux_equiv": finance.taux_equivalent(best["taux"], nb),
           "decision": finance.escompter_ou_attendre(offre, nb, taux_decouvert), "croisements": cmp_["croisements"],
           "impaye": finance.simulation_impaye(montant, offre["agios"], offre["commissions"], 0, 20, taux_decouvert + 3, 30)}
    eff = rows("SELECT * FROM effets WHERE statut IN ('portefeuille','escompte') AND echeance>? ORDER BY echeance LIMIT 6",
               remise.isoformat())
    if eff:
        ctx["bordereau"] = finance.bordereau_calcul(best, eff, remise)
    if len(eff) >= 2:
        ctx["remplacement"] = finance.remplacement(eff, best["taux"], remise, parse_date(finance.echeance_moyenne(eff, remise)["date"]))
        n1, n2 = (finance.jours(remise, date.fromisoformat(e["echeance"])) for e in eff[:2])
        ctx["equivalence"] = {"numero": eff[0]["numero"], "nominal": eff[0]["montant"], "n1": n1, "n2": n2,
                              **finance.equivalence(eff[0]["montant"], n1, n2, best["taux"])}
    return ctx


@app.get("/api/export/pdf")
def export_pdf():
    kind = request.args.get("type", "complet")
    if kind not in ("complet", "comparaison", "effets", "bordereau", "theorie"):
        abort(400, "Type de rapport inconnu.")
    resp = one("SELECT value FROM settings WHERE key='responsable'")["value"]
    if kind == "bordereau":
        dr = parse_date(request.args.get("date_remise"))
        bank, eff, calcul = bordereau_data(request.args.get("bank_id", type=int), dr)
        pdf = report.bordereau({"responsable": resp, "banque": bank["name"], "date_remise": dr, "calcul": calcul,
                                "net_enregistre": round(sum(e["net"] or 0 for e in eff), 3),
                                "numero": f"BDX-{dr:%Y%m%d}-{bank['id']:02d}"})
        return send_file(io.BytesIO(pdf), mimetype="application/pdf", as_attachment=True,
                         download_name=f"bordereau_{bank['name'].replace(' ', '_')}_{dr.isoformat()}.pdf")
    montant = positive(request.args.get("montant", 20000))
    remise = parse_date(request.args.get("remise", date.today().isoformat()))
    ech = parse_date(request.args.get("echeance", (date.today() + timedelta(days=60)).isoformat()))
    bs = banks()
    if kind == "theorie":
        pdf = report.build("theorie", ctx_theorie(resp, bs, montant, remise, ech, nombre(request.args.get("taux_decouvert", 11), "taux de découvert", 0, 100)))
        return send_file(io.BytesIO(pdf), mimetype="application/pdf", as_attachment=True,
                         download_name=f"escomptmanager_methodes_{date.today().isoformat()}.pdf")
    ctx = {"responsable": resp, "kpis": kpis(),
           "effets": rows(SELECT_EFFETS + " ORDER BY e.id DESC"),
           "comptes": rows("SELECT a.*, b.name AS banque FROM accounts a JOIN banks b ON b.id=a.bank_id"),
           "params": {"montant": montant, "remise": remise, "echeance": ech},
           "compare": finance.comparer(bs, montant, remise, ech), "taux": {b["id"]: b["taux"] for b in bs}}
    pdf = report.build(kind, ctx)
    return send_file(io.BytesIO(pdf), mimetype="application/pdf", as_attachment=True,
                     download_name=f"escomptmanager_{kind}_{date.today().isoformat()}.pdf")


if __name__ == "__main__":
    app.run(debug=True)
