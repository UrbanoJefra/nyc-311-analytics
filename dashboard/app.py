"""Tableau de bord NYC 311 avec Streamlit, branché sur les vues PostgreSQL.

Lancement (depuis la racine du projet) :
    streamlit run dashboard/app.py
"""

import os
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from dotenv import load_dotenv
from sqlalchemy import create_engine

RACINE = Path(__file__).resolve().parent.parent
GRIS, ACCENT = "#B0B7C3", "#1F6FEB"

st.set_page_config(page_title="NYC 311 — tableau de bord", layout="wide")


@st.cache_resource
def connexion():
    """Une seule connexion pour toute la session (identifiants lus dans .env)."""
    load_dotenv(RACINE / ".env")
    return create_engine(
        f"postgresql+psycopg2://{os.environ['DB_USER']}:{os.environ['DB_PASSWORD']}"
        f"@{os.environ['DB_HOST']}:{os.environ['DB_PORT']}/{os.environ['DB_NAME']}"
    )


@st.cache_data(ttl=600)
def lire(requete: str) -> pd.DataFrame:
    """Résultat mis en cache 10 minutes : la base n'est pas interrogée à chaque clic."""
    return pd.read_sql(requete, connexion())


volume_mensuel = lire("SELECT * FROM nyc311.v_volume_mensuel ORDER BY mois, categorie")
quotidien = lire("SELECT * FROM nyc311.v_volume_quotidien ORDER BY jour")
delais = lire("SELECT * FROM nyc311.v_delais_resolution ORDER BY delai_median_h DESC")
retards = lire("SELECT * FROM nyc311.v_retards_30j")
top = lire("SELECT * FROM nyc311.v_top_plaintes_arrondissement ORDER BY borough, rang")
bruit = lire("SELECT * FROM nyc311.v_bruit_heure_jour")
qualite = lire("SELECT * FROM nyc311.v_qualite_mensuelle ORDER BY mois")

dernier_mois = volume_mensuel["mois"].max()
du_mois = volume_mensuel[volume_mensuel["mois"] == dernier_mois]

st.title("Demandes 311 de New York")
st.caption(f"Source : NYC Open Data, 311 Service Requests · dernier mois chargé : {dernier_mois:%m/%Y}")

page1, page2, page3, page4 = st.tabs(["Vue d'ensemble", "Où ?", "Quand ?", "Délais et limites"])

# ---------------------------------------------------------------- Page 1
with page1:
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Demandes du mois", f"{int(du_mois['demandes'].sum()):,}".replace(",", " "))
    median = delais["delai_median_h"].median()            # médiane des catégories, pas une somme
    c2.metric("Délai médian (catégories)", f"{median:.1f} h")
    hausse = du_mois[du_mois["categorie"] != "Autre"].dropna(subset=["evolution_pct"]).sort_values("evolution_pct", ascending=False)
    if not hausse.empty:
        c3.metric("Plus forte hausse", hausse.iloc[0]["categorie"], f"{hausse.iloc[0]['evolution_pct']:+.1f} %")
    total_30j = retards["demandes_de_plus_de_30j"].sum()
    if total_30j:
        c4.metric("Ouvertes après 30 jours", f"{100 * retards['encore_ouvertes'].sum() / total_30j:.1f} %")

    principale = du_mois.sort_values("demandes", ascending=False).iloc[0]
    fig = go.Figure()
    fig.add_bar(x=quotidien["jour"], y=quotidien["demandes"], name="par jour", marker_color=GRIS)
    fig.add_scatter(x=quotidien["jour"], y=quotidien["moyenne_mobile_7j"], name="moyenne 7 jours",
                    line=dict(color=ACCENT, width=3))
    fig.update_layout(title="La tendance de fond, lissée sur 7 jours", height=380, legend=dict(orientation="h"))
    st.plotly_chart(fig, width="stretch")

    fig = px.bar(volume_mensuel, x="mois", y="part_du_mois_pct", color="categorie",
                 title=f"{principale['categorie']} : {principale['part_du_mois_pct']:.0f} % des demandes du dernier mois",
                 labels={"part_du_mois_pct": "% des demandes", "mois": ""})
    st.plotly_chart(fig, width="stretch")

# ---------------------------------------------------------------- Page 2
with page2:
    choix = st.selectbox("Arrondissement", sorted(top["borough"].unique()))
    selection = top[top["borough"] == choix]
    fig = px.bar(selection.sort_values("demandes"), x="demandes", y="complaint_type", orientation="h",
                 title=f"{choix} : « {selection.iloc[0]['complaint_type']} » arrive en tête",
                 color_discrete_sequence=[ACCENT], labels={"complaint_type": "", "demandes": "demandes"})
    st.plotly_chart(fig, width="stretch")

# ---------------------------------------------------------------- Page 3
with page3:
    jours = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
    grille = bruit.pivot_table(index="jour_nom", columns="heure", values="demandes", aggfunc="sum").reindex(jours)
    pic = bruit.sort_values("demandes", ascending=False).iloc[0]
    fig = px.imshow(grille, color_continuous_scale="Blues", aspect="auto",
                    labels=dict(x="heure", y="", color="demandes"),
                    title=f"Le bruit culmine le {pic['jour_nom']} à {int(pic['heure'])} h")
    st.plotly_chart(fig, width="stretch")

# ---------------------------------------------------------------- Page 4
with page4:
    long = delais.melt(id_vars="categorie", value_vars=["delai_median_h", "delai_p90_h"],
                       var_name="mesure", value_name="heures")
    long["mesure"] = long["mesure"].map({"delai_median_h": "médiane", "delai_p90_h": "90e centile"})
    lent = delais.iloc[0]
    fig = px.bar(long, x="categorie", y="heures", color="mesure", barmode="group",
                 color_discrete_map={"médiane": ACCENT, "90e centile": GRIS},
                 title=f"« {lent['categorie']} » : {lent['delai_median_h']:.0f} h en médiane pour être résolu",
                 labels={"categorie": ""})
    st.plotly_chart(fig, width="stretch")

    st.subheader("Limites des données")
    st.dataframe(qualite, width="stretch", hide_index=True)
    dernier = qualite.iloc[-1]
    st.info(f"{dernier['sans_arrondissement_pct']:.1f} % des demandes du dernier mois n'ont pas "
            "d'arrondissement et n'apparaissent pas dans l'onglet « Où ? ».")