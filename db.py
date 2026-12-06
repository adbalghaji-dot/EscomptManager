"""Stockage SQLite : schéma, connexion et données de démonstration."""
import os
import random
import sqlite3
from contextlib import contextmanager
from datetime import date, timedelta

import finance

DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "escomptmanager.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS banks (
  id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL,
  taux REAL NOT NULL, commission REAL NOT NULL, frais_fixes REAL NOT NULL,
  jours_min INTEGER NOT NULL, echeance_max INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS accounts (
  id INTEGER PRIMARY KEY, bank_id INTEGER NOT NULL REFERENCES banks(id),
  name TEXT NOT NULL, iban_masque TEXT NOT NULL, solde REAL NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS transactions (
  id INTEGER PRIMARY KEY, account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
  date TEXT NOT NULL, libelle TEXT NOT NULL, montant REAL NOT NULL, solde_apres REAL NOT NULL);
CREATE TABLE IF NOT EXISTS effets (
  id INTEGER PRIMARY KEY, numero TEXT UNIQUE NOT NULL, client TEXT NOT NULL,
  montant REAL NOT NULL, date_remise TEXT, echeance TEXT NOT NULL,
  statut TEXT NOT NULL DEFAULT 'portefeuille'
    CHECK (statut IN ('portefeuille','escompte','encaisse','impaye')),
  bank_id INTEGER REFERENCES banks(id), agios REAL, commissions REAL, net REAL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
"""

# Conditions d'exemple : à remplacer par celles de vos conventions bancaires.
BANKS = [
    ("BIAT", 9.25, 0.15, 2.0, 10, 180), ("Amen Bank", 9.60, 0.10, 1.5, 15, 120),
    ("Attijari Bank", 9.10, 0.25, 3.0, 10, 150), ("STB", 9.80, 0.05, 0.0, 5, 90),
    ("BH Bank", 9.45, 0.12, 2.5, 20, 180),
]


@contextmanager
def conn():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init():
    with conn() as c:
        c.executescript(SCHEMA)
        if c.execute("SELECT COUNT(*) FROM banks").fetchone()[0]:
            return
        c.execute("INSERT INTO settings VALUES ('responsable','Ahmed Balghaji')")
        c.executemany("INSERT INTO banks(name,taux,commission,frais_fixes,jours_min,echeance_max) VALUES (?,?,?,?,?,?)", BANKS)
        seed_demo(c)


def seed_demo(c):
    today, rnd = date.today(), random.Random(42)
    c.execute("INSERT INTO accounts(bank_id,name,iban_masque,solde) VALUES (1,'Compte courant (démo)','••••8831',0)")
    solde = 45000.0
    c.execute("INSERT INTO transactions(account_id,date,libelle,montant,solde_apres) VALUES (1,?,?,?,?)",
              ((today - timedelta(days=90)).isoformat(), "Solde initial", solde, solde))
    for i in range(89, -1, -1):
        for _ in range(rnd.choice([0, 0, 1, 1, 2])):
            enc = rnd.random() < 0.5 or solde < 8000
            mt = round(rnd.uniform(2000, 15000) if enc else -rnd.uniform(1000, 12000), 3)
            solde = round(solde + mt, 3)
            c.execute("INSERT INTO transactions(account_id,date,libelle,montant,solde_apres) VALUES (1,?,?,?,?)",
                      ((today - timedelta(days=i)).isoformat(),
                       "Encaissement client" if enc else "Paiement fournisseur", mt, solde))
    c.execute("UPDATE accounts SET solde=? WHERE id=1", (solde,))
    demo = [("Sotuver SA", 18500, 6, "escompte", 1), ("Meubles Carthage", 7250, 19, "escompte", 2),
            ("Agro Cap Bon", 32000, 24, "escompte", 1), ("Textile Monastir", 6800, -16, "impaye", 4),
            ("Pharma Sfax", 12900, -5, "encaisse", 1), ("Électro Tunis", 24400, 43, "portefeuille", None)]
    banks = {r["id"]: dict(r) for r in c.execute("SELECT * FROM banks")}
    for n, (client, mt, off, statut, bid) in enumerate(demo, 1):
        ech, remise = today + timedelta(days=off), today - timedelta(days=20)
        agios = com = net = None
        if bid:
            o = finance.offre(banks[bid], mt, (ech - remise).days)
            if o["ok"]:
                agios, com, net = o["agios"], o["commissions"], o["net"]
        c.execute("""INSERT INTO effets(numero,client,montant,date_remise,echeance,statut,bank_id,agios,commissions,net)
                     VALUES (?,?,?,?,?,?,?,?,?,?)""",
                  (f"EF-{today.year}-{400 + n:04d}", client, mt, remise.isoformat() if bid else None,
                   ech.isoformat(), statut, bid, agios, com, net))
