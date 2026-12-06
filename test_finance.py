"""Tests de finance.py : chaque cas est calculé à la main (formules du cours)."""
import os
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import finance as f  # noqa: E402

BANQUE = {"id": 1, "name": "Test", "taux": 9, "commission": 0, "frais_fixes": 0, "jours_min": 1, "echeance_max": 180}
REMISE = date(2026, 1, 1)


class InteretsSimples(unittest.TestCase):
    def test_annees_mois_jours(self):
        self.assertEqual(f.interets_simples(5000, 8, 3, "annees")["interet"], 1200.0)    # 5000*8*3/100
        self.assertEqual(f.interets_simples(5000, 8, 6, "mois")["interet"], 200.0)       # 5000*8*6/1200
        self.assertEqual(f.interets_simples(5000, 8, 90, "jours")["interet"], 100.0)     # /36000

    def test_valeur_acquise_et_annee_civile(self):
        self.assertEqual(f.interets_simples(5000, 8, 90)["valeur_acquise"], 5100.0)
        self.assertEqual(f.interets_simples(5000, 8, 90, "jours", 365)["interet"], 98.630)  # 3600000/36500

    def test_jours_exacts_contre_30_360(self):
        r = f.nb_jours(date(2026, 1, 31), date(2026, 3, 31))
        self.assertEqual((r["exact"], r["commercial"]), (59, 60))


class Escompte(unittest.TestCase):
    def test_commercial(self):
        r = f.escompte_commercial(10000, 9, 60)       # 10000*9*60/36000 = 150
        self.assertEqual((r["escompte"], r["valeur_actuelle"]), (150.0, 9850.0))

    def test_rationnel(self):
        r = f.escompte_rationnel(10000, 9, 60)        # 5 400 000 / 36 540 = 147,783
        self.assertEqual((r["escompte"], r["valeur_actuelle"]), (147.783, 9852.217))

    def test_relation_E_moins_Er(self):
        r = f.comparer_methodes(10000, 9, 60)
        self.assertTrue(r["relation_verifiee"])
        self.assertEqual(r["ecart"], 2.217)
        self.assertGreater(r["commercial"]["escompte"], r["rationnel"]["escompte"])


class Taux(unittest.TestCase):
    def test_taux_reel_superieur_au_nominal(self):
        self.assertEqual(f.taux_reel(10000, 150, 60), 9.137)   # 36000*150 / (9850*60)

    def test_taux_equivalent_egal_taux_reel_sans_commission(self):
        self.assertEqual(f.taux_equivalent(9, 60), 9.137)

    def test_offre_sans_commission(self):
        o = f.offre(BANQUE, 10000, 60)
        self.assertEqual((o["agios"], o["cout"], o["net"], o["taux_reel"]), (150.0, 150.0, 9850.0, 9.137))

    def test_offre_avec_commission_et_tva(self):
        b = {**BANQUE, "commission": 0.1, "frais_fixes": 2}
        o = f.offre(b, 10000, 60)              # com HT 12 ; TVA 2,28 ; coût 164,28
        self.assertEqual((o["commissions"], o["cout"], o["net"]), (14.28, 164.28, 9835.72))

    def test_jours_minimum_factures(self):
        o = f.offre({**BANQUE, "jours_min": 10}, 10000, 5)   # facturé 10 jours : 10000*9*10/36000
        self.assertEqual((o["jours_factures"], o["agios"]), (10, 25.0))

    def test_echeance_refusee(self):
        self.assertFalse(f.offre(BANQUE, 10000, 200)["ok"])
        self.assertFalse(f.offre(BANQUE, 10000, 0)["ok"])


EFFETS = [{"numero": "A", "client": "X", "montant": 10000, "echeance": "2026-01-31"},   # 30 j
          {"numero": "B", "client": "Y", "montant": 20000, "echeance": "2026-03-02"}]   # 60 j


class Bordereau(unittest.TestCase):
    def test_nombres_et_diviseur_fixe(self):
        r = f.bordereau_calcul(BANQUE, EFFETS, REMISE)
        self.assertEqual([l["nombre"] for l in r["lignes"]], [3000.0, 12000.0])  # N*n/100
        self.assertEqual(r["somme_nombres"], 15000.0)
        self.assertEqual(r["diviseur_fixe"], 40.0)                                # 360/9
        self.assertEqual(r["agios"], 375.0)                                       # 15000/40
        self.assertEqual(r["net"], 29625.0)
        self.assertEqual(r["ecart_arrondi"], 0.0)

    def test_coherent_avec_offre_par_effet(self):
        r = f.bordereau_calcul(BANQUE, EFFETS, REMISE)
        somme = sum(f.offre(BANQUE, e["montant"], 30 if e["numero"] == "A" else 60)["net"] for e in EFFETS)
        self.assertEqual(r["net"], somme)


class Equivalence(unittest.TestCase):
    def test_echeance_moyenne(self):
        r = f.echeance_moyenne(EFFETS, REMISE)      # (10000*30 + 20000*60) / 30000
        self.assertEqual((r["jours"], r["date"]), (50.0, "2026-02-20"))

    def test_effet_equivalent(self):
        r = f.equivalence(10000, 60, 30, 9)         # 9850 / 0,9925
        self.assertEqual(r["nominal2_equivalent"], 9924.433)
        self.assertTrue(f.equivalence(10000, 60, 30, 9, 9924.433)["equivalents"])

    def test_remplacement(self):
        r = f.remplacement(EFFETS, 9, REMISE, date(2026, 2, 20))   # VA = 9925 + 19700 = 29625
        self.assertEqual(r["somme_va"], 29625.0)
        self.assertEqual(r["nominal_a_echeance_moyenne"], 30000.0)  # à l'échéance moyenne : N' = somme des Ni
        self.assertEqual(r["nominal_remplacement"], 30000.0)        # 29625 / 0,9875


class Decision(unittest.TestCase):
    def test_escompter_ou_decouvert(self):
        o = f.offre(BANQUE, 10000, 60)
        self.assertEqual(f.escompter_ou_attendre(o, 60, 12)["verdict"], "escompter")   # 12 % > 9,137 %
        self.assertEqual(f.escompter_ou_attendre(o, 60, 8)["verdict"], "decouvert")

    def test_impaye(self):
        r = f.simulation_impaye(10000, 150, 0, 50000, frais_retour=20, taux_retard=10, jours_retard=36)
        self.assertEqual(r["interets_retard"], 100.0)          # 10000*10*36/36000
        self.assertEqual((r["total_debite"], r["solde_apres"], r["cout_total"]), (10120.0, 39880.0, 270.0))

    def test_croisement_entre_deux_banques(self):
        a = {**BANQUE, "id": 1, "name": "A", "taux": 9, "commission": 0.1}
        b = {**BANQUE, "id": 2, "name": "B", "taux": 10, "commission": 0}
        c = f.croisements([a, b], 10000)    # A meilleure quand 0,00119 < n/36000, soit n > 42,84
        self.assertEqual([(x["jour"], x["name"]) for x in c], [(1, "B"), (43, "A")])


if __name__ == "__main__":
    unittest.main()
