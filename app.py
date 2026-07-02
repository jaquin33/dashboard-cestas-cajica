import re
from io import BytesIO

import folium
import pandas as pd
import plotly.express as px
import streamlit as st
from folium.plugins import MarkerCluster
from streamlit_folium import st_folium

st.set_page_config(
    page_title="Dashboard Cestas Públicas - Cajicá",
    page_icon="🗑️",
    layout="wide"
)

EXCEL_PATH = "data/dashboard CESTAS PÚBLICAS CAJICA.xlsx"

st.markdown("""
<style>
.main-title {font-size: 2.2rem; font-weight: 800; color: #1f2937; margin-bottom: 0.2rem;}
.subtitle {font-size: 1rem; color: #4b5563; margin-bottom: 1rem;}
.kpi-box {background: #F3F7F5; border-radius: 14px; padding: 18px; border: 1px solid #DDEBE5;}
.small-note {color:#6b7280; font-size:0.9rem;}
</style>
""", unsafe_allow_html=True)

st.markdown('<div class="main-title">🗑️ Dashboard de Cestas Públicas - Cajicá</div>', unsafe_allow_html=True)
st.markdown('<div class="subtitle">Mapa interactivo, filtros, indicadores y tabla de seguimiento.</div>', unsafe_allow_html=True)

@st.cache_data(show_spinner="Cargando archivo Excel...")
def cargar_datos(path: str) -> pd.DataFrame:
    df = pd.read_excel(path)
    df.columns = df.columns.astype(str).str.strip()
    df = df.loc[:, ~df.columns.str.contains(r"^Sin nombre", case=False, regex=True)]

    # Normalizar nombres esperados
    columnas = {c.lower().strip(): c for c in df.columns}
    coord_col = columnas.get("coordenadas")
    if not coord_col:
        raise ValueError("No se encontró la columna 'Coordenadas'.")

    def extraer_coord(valor):
        if pd.isna(valor):
            return pd.Series([None, None])
        texto = str(valor).strip()
        # Captura números decimales positivos/negativos con punto o coma.
        numeros = re.findall(r"-?\d+(?:[\.,]\d+)?", texto)
        if len(numeros) < 2:
            return pd.Series([None, None])
        lat = float(numeros[0].replace(",", "."))
        lon = float(numeros[1].replace(",", "."))
        return pd.Series([lat, lon])

    df[["Latitud", "Longitud"]] = df[coord_col].apply(extraer_coord)
    df["Latitud"] = pd.to_numeric(df["Latitud"], errors="coerce")
    df["Longitud"] = pd.to_numeric(df["Longitud"], errors="coerce")

    # Mantener solo coordenadas razonables para Cajicá / Sabana de Bogotá
    df_validas = df.dropna(subset=["Latitud", "Longitud"]).copy()
    df_validas = df_validas[
        df_validas["Latitud"].between(4.0, 5.5) &
        df_validas["Longitud"].between(-75.0, -73.0)
    ].copy()

    for col in ["°N", "Sector", "Estado actual", "Observaciones de mantenimiento", "Uso", "Fotografía"]:
        if col not in df_validas.columns:
            df_validas[col] = ""
        df_validas[col] = df_validas[col].fillna("Sin información").astype(str)

    return df_validas

try:
    df = cargar_datos(EXCEL_PATH)
except Exception as e:
    st.error(f"No fue posible cargar el Excel: {e}")
    st.stop()

with st.sidebar:
    st.header("🔎 Filtros")
    sectores = sorted(df["Sector"].dropna().unique().tolist())
    estados = sorted(df["Estado actual"].dropna().unique().tolist())
    usos = sorted(df["Uso"].dropna().unique().tolist())

    sector_sel = st.multiselect("Sector", sectores, default=sectores)
    estado_sel = st.multiselect("Estado actual", estados, default=estados)
    uso_sel = st.multiselect("Uso", usos, default=usos)
    busqueda = st.text_input("Buscar por número, sector o texto")

filtrado = df[
    df["Sector"].isin(sector_sel) &
    df["Estado actual"].isin(estado_sel) &
    df["Uso"].isin(uso_sel)
].copy()

if busqueda.strip():
    q = busqueda.lower().strip()
    filtrado = filtrado[
        filtrado.astype(str).apply(lambda fila: fila.str.lower().str.contains(q, na=False).any(), axis=1)
    ]

col1, col2, col3, col4 = st.columns(4)
col1.metric("Cestas filtradas", len(filtrado))
col2.metric("Total registros válidos", len(df))
col3.metric("Sectores", filtrado["Sector"].nunique())
col4.metric("Estados", filtrado["Estado actual"].nunique())

st.divider()

# Mapa
if filtrado.empty:
    st.warning("No hay registros con los filtros seleccionados.")
else:
    centro = [filtrado["Latitud"].mean(), filtrado["Longitud"].mean()]
    mapa = folium.Map(location=centro, zoom_start=14, control_scale=True, tiles=None)
    folium.TileLayer("OpenStreetMap", name="Calles").add_to(mapa)
    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        attr="Esri World Imagery",
        name="Satélite",
        overlay=False,
        control=True,
    ).add_to(mapa)

    cluster = MarkerCluster(name="Cestas públicas").add_to(mapa)

    def color_estado(estado: str) -> str:
        e = estado.lower()
        if "mal" in e or "deterior" in e or "dañ" in e or "roto" in e:
            return "red"
        if "manten" in e or "regular" in e or "limpieza" in e or "revisión" in e:
            return "orange"
        return "green"

    for _, fila in filtrado.iterrows():
        popup = f"""
        <div style='width:270px'>
        <h4>🗑️ Cesta No. {fila['°N']}</h4>
        <b>Sector:</b> {fila['Sector']}<br>
        <b>Estado:</b> {fila['Estado actual']}<br>
        <b>Mantenimiento:</b> {fila['Observaciones de mantenimiento']}<br>
        <b>Uso:</b> {fila['Uso']}<br>
        <b>Coordenadas:</b> {fila['Latitud']:.6f}, {fila['Longitud']:.6f}
        </div>
        """
        folium.Marker(
            location=[fila["Latitud"], fila["Longitud"]],
            popup=folium.Popup(popup, max_width=320),
            tooltip=f"Cesta {fila['°N']} - {fila['Sector']}",
            icon=folium.Icon(color=color_estado(fila["Estado actual"]), icon="trash", prefix="fa")
        ).add_to(cluster)

    folium.LayerControl().add_to(mapa)
    st.subheader("🗺️ Mapa interactivo")
    st_folium(mapa, width=None, height=620, returned_objects=[])

st.divider()

g1, g2 = st.columns(2)
with g1:
    st.subheader("📊 Cestas por sector")
    conteo_sector = filtrado["Sector"].value_counts().reset_index()
    conteo_sector.columns = ["Sector", "Cantidad"]
    fig_sector = px.bar(conteo_sector, x="Sector", y="Cantidad", text="Cantidad")
    fig_sector.update_layout(xaxis_tickangle=-45, height=420)
    st.plotly_chart(fig_sector, use_container_width=True)

with g2:
    st.subheader("📈 Cestas por estado")
    conteo_estado = filtrado["Estado actual"].value_counts().reset_index()
    conteo_estado.columns = ["Estado actual", "Cantidad"]
    fig_estado = px.pie(conteo_estado, names="Estado actual", values="Cantidad", hole=0.35)
    fig_estado.update_layout(height=420)
    st.plotly_chart(fig_estado, use_container_width=True)

st.subheader("📋 Tabla de registros")
st.dataframe(filtrado, use_container_width=True, height=420)

def convertir_excel(dataframe: pd.DataFrame) -> bytes:
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        dataframe.to_excel(writer, index=False, sheet_name="Cestas_filtradas")
    return output.getvalue()

st.download_button(
    label="⬇️ Descargar registros filtrados en Excel",
    data=convertir_excel(filtrado),
    file_name="cestas_publicas_cajica_filtrado.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)

st.caption("Dashboard construido con Streamlit, Folium y Plotly.")
