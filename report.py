"""Génération des rapports PDF (ReportLab)."""
import io
from datetime import date

from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

BRAND, SOFT = colors.HexColor("#0e5a63"), colors.HexColor("#e1eef0")
STATUTS = {"portefeuille": "En portefeuille", "escompte": "Escompté", "encaisse": "Encaissé", "impaye": "Impayé"}


def fmt(x, unite=True):
    s = f"{x:,.3f}".replace(",", " ").replace(".", ",")
    return s + (" TND" if unite else "")


_st = getSampleStyleSheet()
CELL = ParagraphStyle("cell", parent=_st["Normal"], fontSize=8, leading=10)


def fmtn(x, d=2):
    return f"{x:,.{d}f}".replace(",", " ").replace(".", ",")


def pct(x):
    return fmtn(x, 3) + " %"


def dmy(iso):
    return f"{iso[8:]}/{iso[5:7]}/{iso[:4]}"


def table(data, widths, right_from=1):
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BRAND), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f4f7f8")]),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#d5dde1")),
        ("ALIGN", (right_from, 0), (-1, -1), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return t


def build(kind, ctx):
    """kind : complet | comparaison | effets. ctx : dict préparé par app.py."""
    if kind == "theorie":
        return methodes(ctx)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=1.8 * cm, rightMargin=1.8 * cm,
                            topMargin=1.6 * cm, bottomMargin=1.6 * cm, title="EscomptManager",
                            author=ctx["responsable"])
    st = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=st["Title"], textColor=BRAND, alignment=0, fontSize=20)
    h2 = ParagraphStyle("h2", parent=st["Heading2"], textColor=BRAND, spaceBefore=14)
    small = ParagraphStyle("s", parent=st["Normal"], fontSize=9, textColor=colors.HexColor("#5d6b75"))
    body = ParagraphStyle("b", parent=st["Normal"], fontSize=10, leading=14)
    titres = {"complet": "Rapport d’escompte", "comparaison": "Comparatif des offres bancaires", "effets": "Portefeuille d’effets",
              "theorie": "Méthodes d’escompte"}
    el = [Paragraph(f"EscomptManager · {titres[kind]}", h1),
          Paragraph(f"Responsable : {ctx['responsable']} · Édité le {date.today().strftime('%d/%m/%Y')}", small), Spacer(1, 10)]

    k = ctx["kpis"]
    if kind == "complet":
        e = k["etats"]
        ligne = lambda nom, c, net=False: [nom, c["nb"], fmt(c["montant"]), fmt(c["net"]) if net else "–"]
        el += [Paragraph("Situation des effets", h2), table([
            ["État", "Nombre", "Montant", "Net reçu"],
            ligne("En portefeuille", e["portefeuille"]), ligne("Escomptés", e["escompte"], True),
            ligne("Encaissés", e["encaisse"], True), ligne("Impayés", e["impaye"]),
            ["Solde total des comptes connectés", "", fmt(k["solde_total"]), ""],
        ], [6 * cm, 2.4 * cm, 4.5 * cm, 4.5 * cm])]

    cmp_ = ctx.get("compare")
    if kind in ("complet", "comparaison") and cmp_:
        p = ctx["params"]
        el += [Paragraph("Comparateur d’offres", h2), Paragraph(
            f"Effet de <b>{fmt(p['montant'])}</b> remis le {p['remise']:%d/%m/%Y}, échéance le {p['echeance']:%d/%m/%Y} "
            f"({cmp_['jours']} jours).", body), Spacer(1, 6)]
        rows = [["Banque", "Taux nominal", "Agios", "Commissions TTC", "Taux réel", "Net reçu"]]
        for o in cmp_["offres"]:
            rows.append([o["name"], f"{ctx['taux'][o['bank_id']]:.2f} %",
                         fmt(o["agios"], False) if o["ok"] else o["raison"],
                         fmt(o["commissions"], False) if o["ok"] else "–",
                         f"{o['taux_reel']:.3f} %" if o["ok"] else "–", fmt(o["net"]) if o["ok"] else "–"])
        t = table(rows, [3.4 * cm, 1.6 * cm, 3.4 * cm, 3.2 * cm, 2.4 * cm, 3.4 * cm])
        best = next((i for i, o in enumerate(cmp_["offres"], 1) if o["bank_id"] == cmp_["meilleure"]), None)
        if best:
            t.setStyle(TableStyle([("BACKGROUND", (0, best), (-1, best), colors.HexColor("#e3f2e9")),
                                   ("FONTNAME", (0, best), (-1, best), "Helvetica-Bold")]))
        el.append(t)
        okl = [o for o in cmp_["offres"] if o["ok"]]
        if okl:
            nom = next(o["name"] for o in okl if o["bank_id"] == cmp_["meilleure"])
            net = max(o["net"] for o in okl)
            txt = f"<b>Recommandation :</b> {nom}, net reçu {fmt(net)}"
            if cmp_["gain_max"]:
                txt += f", soit {fmt(cmp_['gain_max'])} de plus que {cmp_['pire']}."
            el += [Spacer(1, 8), Paragraph(txt, body)]
            d = Drawing(480, 150)
            ch = VerticalBarChart()
            ch.x, ch.y, ch.width, ch.height = 40, 25, 420, 110
            ch.data = [[o["net"] for o in okl]]
            ch.categoryAxis.categoryNames = [o["name"] for o in okl]
            ch.categoryAxis.labels.fontSize = 8
            ch.valueAxis.labels.fontSize = 7
            ch.valueAxis.valueMin = min(o["net"] for o in okl) * 0.97
            ch.bars[0].fillColor = BRAND
            d.add(ch)
            el += [Spacer(1, 8), Paragraph("Net reçu par banque (TND)", small), d]
            el += [Spacer(1, 6), Paragraph("Taux réel : Tr = 36000 × A / (Vn × n), avec A = agios + commissions TTC "
                                           "et Vn = N - A. Il dépasse toujours le taux nominal.", small)]
        cr = cmp_.get("croisements") or []
        if len(cr) > 1:
            el += [Paragraph("Seuils de rentabilité", h2)] + [
                Paragraph(f"À partir de <b>{c['jour']} jours</b>, la meilleure offre est celle de <b>{c['name']}</b> "
                          f"(net {fmt(c['net'])}).", body) for c in cr[1:]]

    if kind in ("complet", "effets"):
        rows = [["N° effet", "Client", "Échéance", "Montant", "Banque", "Net reçu", "Statut"]]
        for e in ctx["effets"]:
            rows.append([e["numero"], e["client"][:22], e["echeance"][8:] + "/" + e["echeance"][5:7] + "/" + e["echeance"][:4],
                         fmt(e["montant"], False), e["banque"] or "–", fmt(e["net"], False) if e["net"] else "–",
                         STATUTS[e["statut"]]])
        el += [Paragraph("Effets de commerce", h2), table(rows, [2.7 * cm, 3.6 * cm, 2.1 * cm, 2.7 * cm, 2.4 * cm, 2.5 * cm, 2.3 * cm], 3)]

    if kind == "complet" and ctx["comptes"]:
        rows = [["Banque", "Compte", "Solde"]] + [[a["banque"], f"{a['name']} {a['iban_masque']}", fmt(a["solde"])] for a in ctx["comptes"]]
        el += [Paragraph("Comptes connectés", h2), table(rows, [4 * cm, 8 * cm, 5.4 * cm], 2)]

    doc.build(el)
    return buf.getvalue()


def bordereau(ctx):
    """Bordereau de remise à l'escompte (une banque, une date) : méthode des nombres et diviseur fixe."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=1.8 * cm, rightMargin=1.8 * cm, topMargin=1.6 * cm,
                            bottomMargin=1.6 * cm, title="Bordereau de remise à l'escompte", author=ctx["responsable"])
    st = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=st["Title"], textColor=BRAND, alignment=0, fontSize=17, leading=21)
    small = ParagraphStyle("s", parent=st["Normal"], fontSize=8, textColor=colors.HexColor("#5d6b75"), leading=11)
    body = ParagraphStyle("b", parent=st["Normal"], fontSize=10, leading=14)
    c, dr = ctx["calcul"], ctx["date_remise"]
    el = [Paragraph("Bordereau de remise des effets à l’escompte", h1),
          Paragraph(f"N° {ctx['numero']} · Édité le {date.today():%d/%m/%Y}", small), Spacer(1, 12)]
    info = Table([["Banque", ctx["banque"]], ["Remettant", f"{ctx['responsable']}, responsable"],
                  ["Date de remise", f"{dr:%d/%m/%Y}"], ["Nombre d’effets", str(len(c["lignes"]))],
                  ["Taux d’escompte", pct(c["taux"])]], colWidths=[4 * cm, 13.4 * cm])
    info.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 10), ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                              ("BACKGROUND", (0, 0), (0, -1), SOFT), ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#d5dde1")),
                              ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    el += [info, Spacer(1, 12),
           Paragraph("Nous remettons à votre banque, pour escompte, les effets de commerce ci-dessous. "
                     "Nous vous prions de bien vouloir créditer notre compte du net, après déduction des agios et commissions.", body),
           Spacer(1, 10)]
    rows = [["N° effet", "Tiré (client)", "Échéance", "Jours", "Montant", "Nombre", "Agios"]]
    marque = False
    for l in c["lignes"]:
        plus = l["jours_factures"] > l["jours"]
        marque = marque or plus
        rows.append([l["numero"], l["client"][:24], dmy(l["echeance"]), f"{l['jours']}{'*' if plus else ''}",
                     fmt(l["montant"], False), fmtn(l["nombre"]), fmt(l["agios"], False)])
    rows.append(["TOTAL", "", "", "", fmt(c["nominal"], False), fmtn(c["somme_nombres"]), fmt(c["agios"], False)])
    t = table(rows, [2.7 * cm, 3.7 * cm, 2.2 * cm, 1.2 * cm, 2.8 * cm, 2.4 * cm, 2.4 * cm], 3)
    t.setStyle(TableStyle([("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("BACKGROUND", (0, -1), (-1, -1), SOFT)]))
    el += [t, Spacer(1, 4)]
    if marque:
        el.append(Paragraph("* Jours facturés : minimum de la banque (le nombre est calculé sur les jours facturés).", small))
    if c["diviseur_fixe"]:
        el += [Spacer(1, 6), Paragraph(
            f"<b>Méthode des nombres.</b> Nombre = montant × jours / 100. Diviseur fixe D = 360 / t = 360 / {fmtn(c['taux'])} = "
            f"{fmtn(c['diviseur_fixe'], 4)}. Agios = somme des nombres / D = {fmtn(c['somme_nombres'])} / "
            f"{fmtn(c['diviseur_fixe'], 4)} = <b>{fmt(c['agios'])}</b>.", body)]
    el.append(Spacer(1, 10))
    dec = Table([["1. Total nominal des effets", fmt(c["nominal"])],
                 ["2. Escompte (agios)", fmt(c["agios"])],
                 ["3. Commissions HT (endos, manipulation)", fmt(c["commissions_ht"])],
                 ["4. TVA 19 % sur commissions", fmt(c["tva"])],
                 ["Total des retenues", fmt(c["retenues"])],
                 ["5. Net à créditer au compte", fmt(c["net"])]],
                colWidths=[8.4 * cm, 4.6 * cm], hAlign="RIGHT")
    dec.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 10), ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                             ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#e3f2e9")),
                             ("LINEBELOW", (0, 0), (-1, -2), 0.25, colors.HexColor("#d5dde1")),
                             ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    el.append(dec)
    el += [Spacer(1, 4), Paragraph(
        f"Durée moyenne pondérée : {fmtn(c['duree_moyenne'])} j · Taux réel global = 36000 × retenues / (net × durée moyenne) = "
        f"<b>{pct(c['taux_reel'])}</b>, contre un taux nominal de {pct(c['taux'])}.", small)]
    if abs(ctx.get("net_enregistre", c["net"]) - c["net"]) > 0.001:
        el.append(Paragraph(f"Remarque : le net enregistré lors de l’escompte était de {fmt(ctx['net_enregistre'])} "
                            "(conditions de la banque modifiées depuis).", small))
    sig = Table([["Cachet et signature du remettant", "Visa de la banque"], ["", ""]], colWidths=[8.7 * cm, 8.7 * cm],
                rowHeights=[0.8 * cm, 2.6 * cm])
    sig.setStyle(TableStyle([("BOX", (0, 0), (0, -1), 0.5, colors.grey), ("BOX", (1, 0), (1, -1), 0.5, colors.grey),
                             ("FONTSIZE", (0, 0), (-1, -1), 9), ("VALIGN", (0, 0), (-1, 0), "MIDDLE")]))
    el += [Spacer(1, 22), sig]
    doc.build(el)
    return buf.getvalue()


def methodes(ctx):
    """Rapport « méthodes » : chaque formule du cours, appliquée à un exemple chiffré."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=1.8 * cm, rightMargin=1.8 * cm, topMargin=1.6 * cm,
                            bottomMargin=1.6 * cm, title="EscomptManager · Méthodes d'escompte", author=ctx["responsable"])
    st = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=st["Title"], textColor=BRAND, alignment=0, fontSize=20)
    h2 = ParagraphStyle("h2", parent=st["Heading2"], textColor=BRAND, spaceBefore=14)
    small = ParagraphStyle("s", parent=st["Normal"], fontSize=9, textColor=colors.HexColor("#5d6b75"), leading=12)
    body = ParagraphStyle("b", parent=st["Normal"], fontSize=10, leading=14)
    P = lambda txt: Paragraph(txt, CELL)
    p, b, o = ctx["params"], ctx["banque"], ctx["offre"]
    N, t, n = p["montant"], b["taux"], ctx["jours"]
    el = [Paragraph("EscomptManager · Méthodes d’escompte", h1),
          Paragraph(f"Responsable : {ctx['responsable']} · Édité le {date.today():%d/%m/%Y}", small), Spacer(1, 8),
          Paragraph(f"Exemple suivi dans tout le rapport : effet de <b>{fmt(N)}</b> remis le {p['remise']:%d/%m/%Y}, "
                    f"échéance le {p['echeance']:%d/%m/%Y} (<b>{n} jours</b>), escompté chez <b>{b['name']}</b> "
                    f"(la meilleure offre) au taux de {pct(t)}.", body)]

    # 1. intérêts simples
    ic, bases = ctx["interets"], ctx["bases"]
    el += [Paragraph("1. Intérêts simples", h2), Paragraph(
        "L’escompte est un intérêt simple, calculé sur la durée restant à courir jusqu’à l’échéance.", body), Spacer(1, 6),
        table([["Formule", "Application"],
               [P("I = C × t × n / 100 (années) ; C × t × n / 1200 (mois) ; C × t × n / 36000 (jours)"),
                P(f"{fmt(N)} × {fmtn(t)} % × {n} j / 36000 = <b>{fmt(ic['interet'])}</b>")],
               [P("Valeur acquise Cn = C + I"), P(f"<b>{fmt(ic['valeur_acquise'])}</b>")],
               [P("Année civile : C × t × n / 36500 (365 j) ou / 36600 (366 j)"),
                P(f"{fmt(bases[1]['interet'])} (365 j) ; {fmt(bases[2]['interet'])} (366 j)")]],
              [8.4 * cm, 9 * cm], 9)]

    # 2. commercial / rationnel
    m = ctx["methodes"]
    el += [Paragraph("2. Escompte commercial et escompte rationnel", h2), table([
        ["", "Commercial (en dehors)", "Rationnel (en dedans)"],
        ["Formule", P("E = N × t × n / 36000"), P("Er = N × t × n / (36000 + t × n)")],
        ["Escompte", fmt(m["commercial"]["escompte"]), fmt(m["rationnel"]["escompte"])],
        ["Valeur actuelle", P(f"N - E = {fmt(m['commercial']['valeur_actuelle'])}"),
         P(f"N / (1 + t × n / 36000) = {fmt(m['rationnel']['valeur_actuelle'])}")],
        ["Base de calcul", "valeur nominale", "valeur actuelle"]], [3.4 * cm, 7 * cm, 7 * cm], 9),
        Spacer(1, 6), Paragraph(
        f"Vérification : E - Er = {fmt(m['ecart'])} et Er × t × n / 36000 = {fmt(m['ecart_attendu'])} "
        f": relation {'vérifiée' if m['relation_verifiee'] else 'non vérifiée'}. "
        "L’escompte commercial est toujours le plus élevé.", body)]

    # 3. taux nominal / réel
    A = o["cout"]
    el += [Paragraph("3. Taux nominal, taux réel et taux équivalent", h2), table([
        ["Grandeur", "Formule", "Valeur"],
        ["Retenues A", P("agios + commissions HT + TVA 19 %"), fmt(A)],
        ["Valeur nette Vn", P("N - A"), fmt(o["net"])],
        ["Taux nominal", P("t (affiché par la banque)"), pct(t)],
        ["Taux réel", P("Tr = 36000 × A / (Vn × n)"), pct(o["taux_reel"])],
        ["Taux équivalent (sans commissions)", P("t' = t / (1 - t × n / 36000)"), pct(ctx["taux_equiv"])]],
        [5.4 * cm, 7 * cm, 5 * cm], 2), Spacer(1, 4),
        Paragraph("Le taux réel est supérieur au taux nominal : les retenues sont prélevées d’avance, on emprunte donc "
                  "la valeur nette et non le nominal.", small)]

    # 4. bordereau
    c = ctx.get("bordereau")
    if c and c["lignes"]:
        rows = [["Effet", "Montant", "Jours", "Nombre (N × n / 100)", "Agios"]]
        rows += [[l["numero"], fmt(l["montant"], False), str(l["jours_factures"]), fmtn(l["nombre"]), fmt(l["agios"], False)]
                 for l in c["lignes"]]
        rows.append(["TOTAL", fmt(c["nominal"], False), "", fmtn(c["somme_nombres"]), fmt(c["agios"], False)])
        tb = table(rows, [3.4 * cm, 3.6 * cm, 2 * cm, 4.8 * cm, 3.6 * cm], 1)
        tb.setStyle(TableStyle([("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("BACKGROUND", (0, -1), (-1, -1), SOFT)]))
        el += [Paragraph("4. Bordereau : méthode des nombres et diviseur fixe", h2), tb, Spacer(1, 6), Paragraph(
            f"Diviseur fixe D = 360 / t = {fmtn(c['diviseur_fixe'], 4)}. Agios = somme des nombres / D = "
            f"{fmtn(c['somme_nombres'])} / {fmtn(c['diviseur_fixe'], 4)} = <b>{fmt(c['agios'])}</b>. "
            f"Commissions HT {fmt(c['commissions_ht'])}, TVA {fmt(c['tva'])}, "
            f"net à créditer = <b>{fmt(c['net'])}</b>.", body)]

    # 5. équivalence / échéance moyenne / remplacement
    r = ctx.get("remplacement")
    if r:
        mo = r["echeance_moyenne"]
        rows = [["Effet", "Montant", "Jours", "Valeur actuelle = N × (1 - t × n / 36000)"]]
        rows += [[d["numero"], fmt(d["montant"], False), str(d["jours"]), fmt(d["valeur_actuelle"], False)] for d in r["detail"]]
        rows.append(["TOTAL", fmt(mo["somme_nominaux"], False), "", fmt(r["somme_va"], False)])
        tr = table(rows, [3.4 * cm, 3.6 * cm, 2 * cm, 8.4 * cm], 1)
        tr.setStyle(TableStyle([("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("BACKGROUND", (0, -1), (-1, -1), SOFT)]))
        el += [Paragraph("5. Équivalence, échéance moyenne et effet de remplacement", h2), tr, Spacer(1, 6), Paragraph(
            f"<b>Échéance moyenne</b> : n = somme(Ni × ni) / somme(Ni) = {fmtn(mo['jours'], 3)} jours, soit le "
            f"{dmy(mo['date'])}. <b>Effet unique de remplacement</b> à cette date : N' = somme des valeurs actuelles / "
            f"(1 - t × n' / 36000) = <b>{fmt(r['nominal_remplacement'])}</b> "
            f"(à l’échéance moyenne exacte, N' = somme des Ni = {fmt(r['nominal_a_echeance_moyenne'])}).", body)]
        eq = ctx.get("equivalence")
        if eq:
            el += [Spacer(1, 4), Paragraph(
                f"<b>Équivalence</b> : l’effet {eq['numero']} de {fmt(eq['nominal'])} à {eq['n1']} j équivaut à un effet de "
                f"<b>{fmt(eq['nominal2_equivalent'])}</b> à {eq['n2']} j (même valeur actuelle : {fmt(eq['va1'])}).", body)]

    # 6. décision
    d = ctx["decision"]
    el += [Paragraph("6. Aide à la décision", h2)]
    if d["ok"]:
        el += [table([["Option", "Coût"], ["Escompter l’effet", fmt(d["cout_escompte"])],
                      [f"Découvert à {fmtn(ctx['taux_decouvert'])} % sur {fmt(o['net'])} pendant {n} j", fmt(d["cout_decouvert"])]],
                     [12 * cm, 5.4 * cm]), Spacer(1, 4),
               Paragraph(f"{d['conseil']} Écart : {fmt(d['economie'])}. Le taux de découvert d’équilibre est le taux réel "
                         f"({pct(d['taux_reel'])}).", body)]
    cr = ctx["croisements"]
    if len(cr) > 1:
        el += [Spacer(1, 4)] + [Paragraph(f"Seuil de rentabilité : à partir de <b>{c_['jour']} jours</b>, "
                                          f"<b>{c_['name']}</b> devient la meilleure offre.", body) for c_ in cr[1:]]
    else:
        el += [Spacer(1, 4), Paragraph(f"Pour ce montant, {cr[0]['name']} reste la meilleure offre quelle que soit la durée.", body)]
    im = ctx["impaye"]
    el += [Spacer(1, 4), Paragraph(
        f"<b>Simulation d’impayé</b> (frais de retour {fmt(im['frais_retour'])}, intérêts de retard {fmt(im['interets_retard'])}) : "
        f"débit total {fmt(im['total_debite'])}, coût réel de l’opération pour l’entreprise {fmt(im['cout_total'])}.", body)]

    # 7. conventions
    el += [Paragraph("7. Conventions et hypothèses", h2), Paragraph(
        "Année commerciale de 360 jours ; taux en % annuel ; TVA de 19 % sur les commissions (pas sur les agios) ; "
        "jours facturés = max(jours réels, minimum de la banque) ; montants arrondis au millime (TND). "
        "Les taux et commissions des banques sont fictifs (valeurs d’exemple modifiables dans le comparateur).", body)]
    doc.build(el)
    return buf.getvalue()
