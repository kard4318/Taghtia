"""Formulaire Survey123 (XLSForm) de vérification terrain, généré à partir de la checklist."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from .config import THRESHOLDS

_COLS = ["type", "name", "label", "hint", "relevant", "required", "constraint", "calculation", "choice_filter"]


def _survey_rows() -> pd.DataFrame:
    b, g = THRESHOLDS["zone_blanche_max_mbps"], THRESHOLDS["zone_grise_max_mbps"]
    R = [
        ["start", "start"], ["end", "end"],
        ["today", "date_releve", "Date du relevé"],
        ["select_one gouvernorat", "gouvernorat", "Gouvernorat", "", "", "yes"],
        ["select_one lieux", "id_terrain", "Lieu à vérifier (checklist)", "Code de checklist_terrain_*.csv ; « Autre lieu » sinon",
         "", "yes", "", "", "gouv = ${gouvernorat} or name = 'autre'"],
        ["text", "lieu_autre", "Nom du lieu", "", "${id_terrain} = 'autre'", "yes"],
        ["geopoint", "position", "Position GPS du relevé", "Attendre une précision < 20 m", "", "yes"],
        ["select_one operateur", "operateur", "Opérateur de la carte SIM", "", "", "yes"],
        ["select_one techno", "techno", "Technologie affichée par le téléphone", "", "", "yes"],
        ["integer", "barres", "Nombre de barres de signal (0-5)", "", "", "yes", ". >= 0 and . <= 5"],
        ["select_one oui_non", "appel_ok", "Un appel de 30 s passe-t-il sans coupure ?", "", "", "yes"],
        ["decimal", "debit_dl", "Débit descendant (Mbit/s)", "Test Speedtest / nPerf ; 0 si le test échoue", "", "yes",
         ". >= 0 and . <= 2000"],
        ["decimal", "debit_ul", "Débit montant (Mbit/s)", "", "${debit_dl} > 0", "no", ". >= 0 and . <= 1000"],
        ["integer", "latence_ms", "Latence (ms)", "", "${debit_dl} > 0", "no", ". >= 0 and . <= 5000"],
        ["integer", "rsrp_dbm", "RSRP (dBm), si disponible", "Android : Paramètres > À propos > État SIM, ou app Network Cell Info",
         "", "no", ". >= -150 and . <= -40"],
        ["select_one emplacement", "emplacement", "Mesure prise", "", "", "yes"],
        ["calculate", "classe_terrain", "", "", "", "", "",
         f"if(${{debit_dl}} < {b}, 'zone blanche', if(${{debit_dl}} < {g}, 'zone grise', 'couvert'))"],
        ["note", "note_classe", "Classe constatée : ${classe_terrain}", "", "${debit_dl} != ''"],
        ["image", "photo", "Photo du lieu (facultatif)", "", "", "no"],
        ["text", "commentaire", "Commentaire", "", "", "no"],
    ]
    return pd.DataFrame([r + [""] * (len(_COLS) - len(r)) for r in R], columns=_COLS)


def write_xlsform(checklist: pd.DataFrame, out_path: Path | str, form_id: str, title: str, version: str) -> Path:
    """Écrit l'XLSForm ; ``checklist`` doit contenir ``id_terrain``, ``governorate``, ``place_type``, ``name``."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ck = checklist.copy()
    gov_code = {g: "g" + "".join(c for c in g.lower() if c.isalnum() and c.isascii()) for g in ck.governorate.unique()}
    L = lambda n, names, labels, **kw: pd.DataFrame({"list_name": n, "name": list(names), "label": list(labels), **kw})
    lab = ck.id_terrain + " — " + ck.place_type + " — " + ck.name.fillna("(sans nom)").astype(str)
    govs = sorted(gov_code)
    choices = pd.concat([
        L("gouvernorat", [gov_code[g] for g in govs], govs),
        L("lieux", ck.id_terrain, lab, gouv=ck.governorate.map(gov_code).to_numpy()),
        L("lieux", ["autre"], ["Autre lieu"], gouv=[""]),
        L("operateur", ["tunisie_telecom", "orange", "ooredoo"], ["Tunisie Telecom", "Orange", "Ooredoo"]),
        L("techno", ["aucun", "2g", "3g", "4g", "5g"], ["Aucun signal", "2G / E", "3G / H", "4G / LTE", "5G"]),
        L("oui_non", ["oui", "non"], ["Oui", "Non"]),
        L("emplacement", ["exterieur", "interieur"], ["À l'extérieur", "À l'intérieur"]),
    ], ignore_index=True)
    settings = pd.DataFrame({"form_title": [title], "form_id": [form_id], "version": [version]})
    with pd.ExcelWriter(out_path) as w:
        _survey_rows().to_excel(w, sheet_name="survey", index=False)
        choices.to_excel(w, sheet_name="choices", index=False)
        settings.to_excel(w, sheet_name="settings", index=False)
    return out_path
