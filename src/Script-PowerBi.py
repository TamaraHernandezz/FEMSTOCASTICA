#!/usr/bin/env python3
"""
Pipeline de alertas de inventario (Kárdex vs. Balanza) — Reto FEMSA, caso Chile.

Usa las mismas funciones y nombres de columnas del notebook; aquí solo se
encadenan y se escriben tablas (CSV, una por mes) para Power BI.

Uso (desde la raíz del repo):
    python src/Script-PowerBi.py --mes 202607 --validar

    # o con rutas explícitas (las que FEMSA cambie por las suyas):
    python src/Script-PowerBi.py --kardex data/raw/Kardex/INV_Kardex_202607.xlsx \
                             --balanza data/raw/Balanza/202607_Balanza.xlsx

Opciones:
    --tc 0.0195              tipo de cambio CLP -> MXN del mes
    --fecha-ref 2026-10-31   fecha contra la que se mide la antigüedad (default: PERIODO)
    --validar                compara contra las columnas que ya trae el Excel
    --salida output          carpeta de salida (default: output/ junto al script)

Salidas:
    output/conciliacion/conciliacion_YYYY-MM.csv   1 fila = 1 mes
    output/detalle/detalle_YYYY-MM.csv             1 fila = 1 SKU en el mes
    output/calidad/calidad_YYYY-MM.csv             1 fila = 1 hallazgo de calidad
    output/ejecuciones/ejecuciones_YYYY-MM.csv     1 fila = 1 corrida (trazabilidad)
    output/validacion/validacion_YYYY-MM.csv       solo con --validar
"""
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

# Raíz del repo: este script vive en src/
RAIZ = Path(__file__).resolve().parent.parent
CARPETA_SCRIPT = RAIZ

# =============================================================================
# CONFIGURACIÓN — todo lo que FEMSA podría querer cambiar vive aquí
# =============================================================================
VERSION_REGLAS = "v0.1"

CONFIG = {
    # Rutas por convención cuando se usa --mes (relativas a la carpeta del script)
    "patron_kardex": "data/raw/Kardex/INV_Kardex_{mes}.xlsx",
    "patron_balanza": "data/raw/Balanza/{mes}_Balanza.xlsx",

    # Hojas de los archivos
    "hoja_kardex": "DETALLE KARDEX",
    "hoja_td": "TD DETA",
    "hoja_balanza": "FCV",

    # Recetario capturado a mano para meses cuyo Kárdex no trae la hoja TD DETA.
    # Formato {"AAAA-MM": monto_en_CLP}. Queda registrado en ejecuciones (fuente_recetario).
    # Ej.: {"2026-07": 520502056}
    "recetarios_manuales": {},

    # Cuenta de existencias (con datos reales: la que termina en 184)
    "cuenta_gl": "CTA_000184",

    # Conciliación: "absoluta" (pesos chilenos) o "relativa" (fracción del saldoGL;
    # el notebook usaba relativa 0.001 = 0.1 %, unos 117 millones de CLP en julio)
    "conciliacion_tolerancia_tipo": "absoluta",
    "conciliacion_tolerancia": 1.0,

    # Variación mensual del saldoGL contra el mes anterior
    "umbral_variacion": 0.05,

    # =ABS(K)>1 en la fórmula de ESTADO GENERAL del Excel
    "tolerancia_dif_valorizacion": 1.0,

    # Antigüedad en meses: (ÁMBAR si es mayor que, ROJO si es mayor que)
    # TODO: confirmar con el Excel de reglas si P0 y P1 llevan rangos distintos
    "rangos_antiguedad": {
        "P0": (6, 12),
        "P1": (6, 12),
        "default": (6, 12),
    },
}

# Columnas que FEMSA ya calculó en su Excel -> columna del notebook equivalente
MAPEO_VALIDACION = {
    "MESES ANTIG.": "Meses antiguedad",
    "ALERTA ANTIG.": "Alerta antiguedad",
    "DIF. VALORIZACIÓN": "Diferencia valorizacion",
    "ALERTA STOCK": "Alerta stock",
    "ALERTA COSTO": "Alerta costo",
    "ALERTA CONVERSIÓN": "Alerta conversion",
    "ALERTA DUPLICADO*": "Alerta duplicado",
    "ESTADO GENERAL": "Estado general",
}
COLUMNAS_NUMERICAS_VALIDACION = {"MESES ANTIG.", "DIF. VALORIZACIÓN"}


def columna_politica(df: pd.DataFrame) -> str | None:
    """La columna de política cambia de nombre cada mes ("POLITICA CJE AL 30SEP")."""
    return next((c for c in df.columns if str(c).upper().startswith("POLITICA")), None)


# =============================================================================
# LIMPIEZA DE DATOS
# =============================================================================
def limpieza_balanza(df):
    df = df.drop([0, 1, 2, 3, 4, 5])
    df = df.rename(columns={"Unnamed: 0": "Cuenta", "Unnamed: 1": "Descripción",
                            "Informe Balance de Comprobación de 8 Columnas": "Altas (débito)",
                            "Unnamed: 3": "Altas (crédito)", "Unnamed: 4": "Balance (débito)",
                            "Unnamed: 5": "Balance (crédito)", "Unnamed: 6": "Inventario (débito)",
                            "Unnamed: 7": "Inventario (crédito)", "Unnamed: 8": "Pérdida/ganancia (débito)",
                            "Unnamed: 9": "Pérdida/ganancia (crédito)", "Unnamed: 10": "Movimiento del mes"})
    df["Cuenta"] = df["Cuenta"].astype("string").str.strip()
    df = df.set_index("Cuenta")
    return df


def leer_kardex(ruta):
    """Lee la hoja de CONFIG["hoja_kardex"]. Si ese mes la hoja se llama distinto
    (espacios, mayúsculas u otro nombre), busca la hoja que tenga las columnas del Kárdex."""
    requeridas = {"PERIODO", "CODIGO", "STOCK", "COSTO", "VALORIZACION", "FULCOM"}
    hojas = pd.ExcelFile(ruta).sheet_names
    objetivo = CONFIG["hoja_kardex"].strip().upper()
    exactas = [h for h in hojas if " ".join(h.split()).upper() == objetivo]
    candidatas = exactas + [h for h in hojas if h not in exactas]
    for hoja in candidatas:
        df = pd.read_excel(ruta, sheet_name=hoja)
        df.columns = [str(c).strip() for c in df.columns]
        if requeridas.issubset(df.columns):
            if hoja not in exactas:
                print(f"[aviso] {Path(ruta).name}: no hay hoja '{CONFIG['hoja_kardex']}', se usó '{hoja}'")
            return df
    raise ValueError(
        f"{Path(ruta).name}: ninguna hoja tiene las columnas del Kárdex {sorted(requeridas)}. "
        f"Hojas en el archivo: {hojas}"
    )


def leer_balanza(ruta):
    """Lee la hoja de CONFIG["hoja_balanza"]. Si ese mes la hoja se llama distinto,
    busca en todas las hojas la que contenga la cuenta de existencias."""
    hojas = pd.ExcelFile(ruta).sheet_names
    # Primero las hojas que se llaman igual ignorando espacios y mayúsculas ("FCV " en enero)
    objetivo = CONFIG["hoja_balanza"].strip().upper()
    exactas = [h for h in hojas if h.strip().upper() == objetivo]
    candidatas = exactas + [h for h in hojas if h not in exactas]
    for hoja in candidatas:
        try:
            balanza = limpieza_balanza(pd.read_excel(ruta, sheet_name=hoja))
        except (KeyError, ValueError):
            continue
        if CONFIG["cuenta_gl"] in balanza.index and "Balance (débito)" in balanza.columns:
            if hoja.strip().upper() != objetivo:
                print(f"[aviso] {Path(ruta).name}: no hay hoja '{CONFIG['hoja_balanza']}', se usó '{hoja}'")
            return balanza
    raise ValueError(
        f"{Path(ruta).name}: ninguna hoja tiene la cuenta {CONFIG['cuenta_gl']} con el formato esperado. "
        f"Hojas en el archivo: {hojas}"
    )


def saldo_cuenta_gl(balanza, cuenta):
    """saldoGL = Balance (débito) - Balance (crédito) de la cuenta de existencias.

    La columna "Movimiento del mes" (K) solo viene llena en algunos meses
    (enero y julio); de febrero a junio está vacía. Por eso el saldo se calcula
    siempre igual, y la columna K, cuando existe, sirve como comprobación.
    Regresa (saldoGL, valor_columna_K).
    """
    debito = pd.to_numeric(balanza.at[cuenta, "Balance (débito)"], errors="coerce")
    credito = pd.to_numeric(balanza.at[cuenta, "Balance (crédito)"], errors="coerce")
    if pd.isna(debito) and pd.isna(credito):
        saldoGL = np.nan
    else:
        saldoGL = float((0 if pd.isna(debito) else debito) - (0 if pd.isna(credito) else credito))
    columna_K = (pd.to_numeric(balanza.at[cuenta, "Movimiento del mes"], errors="coerce")
                 if "Movimiento del mes" in balanza.columns else np.nan)
    return saldoGL, float(columna_K) if pd.notna(columna_K) else np.nan


def limpieza_td_deta(td_deta):
    td_deta = td_deta.drop(columns=[f"Unnamed: {i}" for i in range(7, 16)], errors="ignore")
    td_deta = td_deta.rename(columns={"Unnamed: 0": "PERIODO", "Unnamed: 1": "ÁMBAR", "Unnamed: 2": "ROJO",
                                      "Unnamed: 3": "VERDE", "Unnamed: 4": "Total generado",
                                      "Unnamed: 5": "RECETARIO", "Unnamed: 6": "EXISTENCIA"})
    # En lugar de borrar las filas 0-2 a mano, nos quedamos con las que tienen fecha
    td_deta["PERIODO"] = pd.to_datetime(td_deta["PERIODO"], errors="coerce", format="mixed")
    td_deta = td_deta[td_deta["PERIODO"].notna()].reset_index(drop=True)
    return td_deta


def limpieza_kardex(kardex):
    """Tipos de dato y separación de la fila de total que trae el archivo de julio."""
    kardex.columns = [str(c).strip() for c in kardex.columns]
    kardex["CODIGO"] = kardex["CODIGO"].astype("string").str.strip().replace("", pd.NA)
    kardex["PERIODO"] = pd.to_datetime(kardex["PERIODO"], errors="coerce")
    kardex["FULCOM"] = pd.to_datetime(kardex["FULCOM"], errors="coerce")
    for col in ["STOCK", "COSTO", "VALORIZACION", "UNID CONV"]:
        kardex[col] = pd.to_numeric(kardex[col], errors="coerce")

    es_detalle = kardex["CODIGO"].notna() & kardex["PERIODO"].notna()
    return kardex.loc[es_detalle].reset_index(drop=True), kardex.loc[~es_detalle]


# =============================================================================
# CREACIÓN DE VARIABLES KARDEX  (mismas funciones del notebook)
# =============================================================================
def meses_antiguedad(df, fecha_ref=None):
    # Con fecha_ref=None se mide contra PERIODO, como en el notebook
    ref = df["PERIODO"] if fecha_ref is None else pd.Series(pd.Timestamp(fecha_ref), index=df.index)
    month_diff = (ref.dt.year - df["FULCOM"].dt.year) * 12 + (ref.dt.month - df["FULCOM"].dt.month)

    df["Meses antiguedad"] = month_diff.clip(lower=0).where(df["FULCOM"].notna())

    # Compras con fecha posterior al cierre del mes de referencia: dato raro
    df["Fecha compra posterior"] = df["FULCOM"] > (ref + pd.offsets.MonthEnd(0))
    return df


def alerta_antiguedad(df):
    # Los rangos dependen de la política de canje (P0 / P1)
    rangos = CONFIG["rangos_antiguedad"]
    col_pol = columna_politica(df)
    politica = df[col_pol].astype("object") if col_pol else pd.Series(None, index=df.index, dtype="object")
    limites = politica.map(lambda p: rangos.get(str(p).strip(), rangos["default"]) if pd.notna(p) else rangos["default"])
    lim = pd.DataFrame(limites.tolist(), index=df.index, columns=["ambar", "rojo"])

    conditions = [df["FULCOM"].isna(), df["Meses antiguedad"] > lim["rojo"], df["Meses antiguedad"] > lim["ambar"]]
    choices = ["SIN FECHA", "ROJO", "ÁMBAR"]

    df["Alerta antiguedad"] = np.select(conditions, choices, default="VERDE")
    return df


def dif_valor(df):
    df["Diferencia valorizacion"] = (df["VALORIZACION"] - (df["STOCK"] * df["COSTO"])).round(2)
    return df


def alertaStock(df):
    s = df["STOCK"]
    df["Alerta stock"] = np.select([s.isna(), s < 0, s == 0],
                                   ["DATOS INCOMPLETOS", "NEGATIVO", "CERO"], default="OK")
    return df


def alertaCosto(df):
    c = df["COSTO"]
    df["Alerta costo"] = np.select([c.isna(), c <= 0], ["DATOS INCOMPLETOS", "INVALIDO"], default="OK")
    return df


def alertaConversion(df):
    u = df["UNID CONV"]
    df["Alerta conversion"] = np.select([u.isna() | (u <= 0), u != 1], ["INVÁLIDA", "REVISAR"], default="OK")
    return df


def alerta_duplicado(df):
    """
    Si hay más de un codigo unico entonces es duplicado, de lo contrario ok.
    keep=False marca TODAS las apariciones (como CONTAR.SI > 1 en Excel).
    """
    df["Alerta duplicado"] = np.where(df["CODIGO"].duplicated(keep=False), "DUPLICADO", "OK")
    return df


def estado_general(df):
    """
    =SI(O(J="ROJO",L<>"OK",M<>"OK",ABS(K)>1,N<>"OK",O<>"OK"),"REVISAR",SI(J="ÁMBAR","MONITOREAR","OK"))
    J=ALERTA ANTIG., K=DIF. VALORIZACIÓN, L=ALERTA STOCK, M=ALERTA COSTO,
    N=ALERTA CONVERSIÓN, O=ALERTA DUPLICADO
    """
    cond_revisar = (
        (df["Alerta antiguedad"] == "ROJO")
        | (df["Alerta stock"] != "OK")
        | (df["Alerta costo"] != "OK")
        | (df["Diferencia valorizacion"].abs() > CONFIG["tolerancia_dif_valorizacion"])
        | (df["Alerta conversion"] != "OK")
        | (df["Alerta duplicado"] != "OK")
    )
    cond_monitorear = df["Alerta antiguedad"] == "ÁMBAR"

    condiciones = [cond_revisar, cond_monitorear]
    resultados = ["REVISAR", "MONITOREAR"]

    df["Estado general"] = np.select(condiciones, resultados, default="OK")
    return df


def convertir_mxn(df, tc=None):
    df["Tipo de cambio"] = tc if tc is not None else np.nan
    df["VALORIZACION MXN"] = df["VALORIZACION"] * df["Tipo de cambio"]
    return df


# =============================================================================
# DASHBOARD — tablas de salida
# =============================================================================
def leer_saldo_anterior(carpeta_salida, periodo):
    """saldoGL del mes anterior, leído de la salida ya generada.
    Si se reprocesa un mes, hay que volver a correr también el siguiente."""
    mes_ant = (periodo - pd.DateOffset(months=1)).strftime("%Y-%m")
    ruta = carpeta_salida / "conciliacion" / f"conciliacion_{mes_ant}.csv"
    if not ruta.exists():
        return np.nan
    return float(pd.read_csv(ruta)["saldoGL"].iloc[0])


def tabla_conciliacion(kardex, mes, saldoGL, recetario, saldoGL_anterior, tc):
    sum_kardex = kardex["VALORIZACION"].sum()
    hay_recetario = not np.isnan(recetario)
    total_kardex = sum_kardex + (recetario if hay_recetario else 0.0)
    diferencia = total_kardex - saldoGL

    if CONFIG["conciliacion_tolerancia_tipo"] == "relativa":
        tolerancia = abs(saldoGL) * CONFIG["conciliacion_tolerancia"]
    else:
        tolerancia = CONFIG["conciliacion_tolerancia"]

    if not hay_recetario:
        conciliacion = "SIN RECETARIO"
    elif abs(diferencia) <= tolerancia:
        conciliacion = "CONCILIADO"
    else:
        conciliacion = "DIFERENCIA"

    if np.isnan(saldoGL_anterior) or saldoGL_anterior == 0:
        variacion = np.nan
        alerta_variacion = "SIN MES ANTERIOR"
    else:
        variacion = (saldoGL - saldoGL_anterior) / abs(saldoGL_anterior)
        alerta_variacion = "VARIACIÓN > UMBRAL" if abs(variacion) > CONFIG["umbral_variacion"] else "OK"

    sku_unique = kardex["CODIGO"].unique()

    return pd.DataFrame([{
        "mes": mes,
        "saldoGL": saldoGL,
        "sum_kardex": sum_kardex,
        "recetario": recetario,
        "total_kardex": total_kardex,
        "diferencia": diferencia,
        "diferencia_pct": diferencia / saldoGL if saldoGL else np.nan,
        "tolerancia": tolerancia,
        "conciliacion": conciliacion,
        "saldoGL_mes_anterior": saldoGL_anterior,
        "variacion_mes_anterior": variacion,
        "alerta_variacion": alerta_variacion,
        "tipo_cambio": tc if tc is not None else np.nan,
        "saldoGL_mxn": saldoGL * tc if tc is not None else np.nan,
        "total_kardex_mxn": total_kardex * tc if tc is not None else np.nan,
        "n_registros": len(kardex),
        "sku_unicos": len(sku_unique),
    }])


def tabla_calidad(kardex, mes):
    """Formato largo: una fila por hallazgo (SKU + tipo de problema)."""
    reglas = {
        "Alerta stock": (kardex["Alerta stock"] != "OK", kardex["Alerta stock"]),
        "Alerta costo": (kardex["Alerta costo"] != "OK", kardex["Alerta costo"]),
        "Alerta conversion": (kardex["Alerta conversion"] != "OK", kardex["Alerta conversion"]),
        "Alerta duplicado": (kardex["Alerta duplicado"] != "OK", kardex["Alerta duplicado"]),
        "Sin fecha de compra": (kardex["Alerta antiguedad"] == "SIN FECHA", kardex["Alerta antiguedad"]),
        "Diferencia valorizacion": (
            kardex["Diferencia valorizacion"].abs() > CONFIG["tolerancia_dif_valorizacion"],
            kardex["Diferencia valorizacion"].astype(str),
        ),
        "Fecha compra posterior": (kardex["Fecha compra posterior"], kardex["FULCOM"].dt.strftime("%Y-%m-%d")),
    }
    partes = [
        pd.DataFrame({"mes": mes, "CODIGO": kardex.loc[m, "CODIGO"], "tipo": tipo, "valor": valor[m]})
        for tipo, (m, valor) in reglas.items() if m.any()
    ]
    if not partes:
        return pd.DataFrame(columns=["mes", "CODIGO", "tipo", "valor"])
    return pd.concat(partes, ignore_index=True)


def validar_contra_excel(kardex, mes):
    """Compara columna por columna nuestras variables contra las del Excel de FEMSA."""
    filas = []
    for col_excel, col_nuestra in MAPEO_VALIDACION.items():
        if col_excel not in kardex.columns:
            continue
        a, b = kardex[col_excel], kardex[col_nuestra]
        if col_excel in COLUMNAS_NUMERICAS_VALIDACION:
            iguales = np.isclose(pd.to_numeric(a, errors="coerce"), pd.to_numeric(b, errors="coerce"),
                                 atol=0.01, equal_nan=True)
        else:
            iguales = (a.astype("string").str.strip().fillna("")
                       == b.astype("string").fillna("")).fillna(False).to_numpy(dtype=bool)
        n_no = int((~iguales).sum())
        filas.append({
            "mes": mes,
            "columna_excel": col_excel,
            "columna_notebook": col_nuestra,
            "coinciden": len(kardex) - n_no,
            "no_coinciden": n_no,
            "pct_coincidencia": round(100 * (len(kardex) - n_no) / len(kardex), 2) if len(kardex) else np.nan,
        })
    return pd.DataFrame(filas)


def escribir(df, carpeta_salida, nombre, mes):
    """Un archivo por mes y por tabla: reprocesar un mes sobrescribe, no duplica."""
    carpeta = carpeta_salida / nombre
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / f"{nombre}_{mes}.csv"
    df.to_csv(ruta, index=False, encoding="utf-8-sig", date_format="%Y-%m-%d")
    return ruta


# =============================================================================
# ORQUESTADOR
# =============================================================================
def main(argv=None):
    p = argparse.ArgumentParser(description="Alertas de inventario: Kárdex vs. Balanza")
    p.add_argument("--mes", help="AAAAMM; arma las rutas con los patrones de CONFIG (ej. 202607)")
    p.add_argument("--kardex", type=Path)
    p.add_argument("--balanza", type=Path)
    p.add_argument("--salida", type=Path, default=RAIZ / "data" / "processed" / "output")
    p.add_argument("--tc", type=float, default=None, help="Tipo de cambio CLP->MXN del mes")
    p.add_argument("--fecha-ref", default=None,
                   help="Fecha contra la que se mide la antigüedad (default: PERIODO)")
    p.add_argument("--recetario", type=float, default=None,
                   help="RECETARIO del mes en CLP, si el Kárdex no trae la hoja TD DETA")
    p.add_argument("--validar", action="store_true",
                   help="Comparar contra las columnas de alertas que ya trae el Excel")
    args = p.parse_args(argv)

    if args.mes:
        args.kardex = args.kardex or CARPETA_SCRIPT / CONFIG["patron_kardex"].format(mes=args.mes)
        args.balanza = args.balanza or CARPETA_SCRIPT / CONFIG["patron_balanza"].format(mes=args.mes)
    if not args.kardex or not args.balanza:
        p.error("Usa --mes AAAAMM o pasa --kardex y --balanza.")

    inicio = datetime.now()

    # 1) Carga y limpieza
    kardex, filas_descartadas = limpieza_kardex(
        leer_kardex(args.kardex))
    periodos = kardex["PERIODO"].unique()
    if len(periodos) != 1:
        raise ValueError(f"El Kárdex trae {len(periodos)} periodos distintos; se espera 1.")
    periodo = pd.Timestamp(periodos[0])
    mes = periodo.strftime("%Y-%m")

    balanza = leer_balanza(args.balanza)
    saldoGL, saldoGL_columna_K = saldo_cuenta_gl(balanza, CONFIG["cuenta_gl"])
    cuadra_columna_K = (np.nan if np.isnan(saldoGL_columna_K)
                        else bool(abs(saldoGL - saldoGL_columna_K) <= 1))
    if cuadra_columna_K is False:
        print(f"[aviso] La columna 'Movimiento del mes' ({saldoGL_columna_K:,.2f}) no cuadra "
              f"con Balance débito - crédito ({saldoGL:,.2f}).")

    try:
        td_deta = limpieza_td_deta(pd.read_excel(args.kardex, sheet_name=CONFIG["hoja_td"]))
        fila = td_deta.loc[td_deta["PERIODO"] == periodo, "RECETARIO"]
        recetario = float(pd.to_numeric(fila.iloc[0])) if len(fila) else np.nan
    except ValueError:  # el archivo no trae la hoja TD DETA
        recetario = np.nan
    fuente_recetario = "TD DETA" if not np.isnan(recetario) else "NO DISPONIBLE"

    # Si no vino en el archivo: primero --recetario, luego CONFIG["recetarios_manuales"]
    if np.isnan(recetario):
        if args.recetario is not None:
            recetario, fuente_recetario = float(args.recetario), "MANUAL (--recetario)"
        elif mes in CONFIG["recetarios_manuales"]:
            recetario, fuente_recetario = float(CONFIG["recetarios_manuales"][mes]), "MANUAL (CONFIG)"
    if fuente_recetario == "NO DISPONIBLE":
        print(f"[aviso] {Path(args.kardex).name}: no trae la hoja '{CONFIG['hoja_td']}' con el RECETARIO de {mes}. "
              f"La conciliación saldrá como SIN RECETARIO. Usa --recetario o CONFIG['recetarios_manuales'].")
    elif fuente_recetario.startswith("MANUAL"):
        print(f"[aviso] RECETARIO de {mes} capturado a mano: {recetario:,.2f} ({fuente_recetario})")

    saldoGL_anterior = leer_saldo_anterior(args.salida, periodo)

    # 2) Creación de variables Kardex
    kardex = (
        kardex.pipe(meses_antiguedad, args.fecha_ref)
              .pipe(alerta_antiguedad)
              .pipe(dif_valor)
              .pipe(alertaStock)
              .pipe(alertaCosto)
              .pipe(alertaConversion)
              .pipe(alerta_duplicado)
              .pipe(estado_general)
              .pipe(convertir_mxn, args.tc)
    )
    kardex.insert(0, "mes", mes)

    # 3) Tablas para el dashboard
    conciliacion = tabla_conciliacion(kardex, mes, saldoGL, recetario, saldoGL_anterior, args.tc)
    calidad = tabla_calidad(kardex, mes)

    # Si el archivo traía fila de total, verificamos que cuadre con nuestra suma
    total_fila_excel = pd.to_numeric(filas_descartadas.get("VALORIZACION"), errors="coerce").dropna()
    total_fila_excel = float(total_fila_excel.iloc[-1]) if len(total_fila_excel) else np.nan
    sum_kardex = conciliacion["sum_kardex"].iloc[0]

    ejecucion = pd.DataFrame([{
        "mes": mes,
        "fecha_ejecucion": inicio.strftime("%Y-%m-%d %H:%M:%S"),
        "archivo_kardex": Path(args.kardex).name,
        "archivo_balanza": Path(args.balanza).name,
        "version_reglas": VERSION_REGLAS,
        "fecha_ref_antiguedad": args.fecha_ref or "PERIODO",
        "n_registros": len(kardex),
        "n_filas_descartadas": len(filas_descartadas),
        "total_fila_excel": total_fila_excel,
        "sum_kardex": sum_kardex,
        "cuadra_con_total_excel": (np.nan if np.isnan(total_fila_excel)
                                   else bool(abs(total_fila_excel - sum_kardex) <= 1)),
        "recetario_disponible": not np.isnan(recetario),
        "fuente_recetario": fuente_recetario,
        "saldoGL_columna_K": saldoGL_columna_K,
        "cuadra_columna_K": cuadra_columna_K,
        "columna_politica_original": columna_politica(kardex) or "NO ENCONTRADA",
        "segundos": round((datetime.now() - inicio).total_seconds(), 2),
    }])

    # 4) Validación (antes de quitar las columnas del Excel)
    validacion = validar_contra_excel(kardex, mes) if args.validar else None

    # El detalle sale sin las columnas que ya calculó FEMSA en su Excel
    detalle = kardex.drop(columns=[c for c in MAPEO_VALIDACION if c in kardex.columns])

    # La columna de política cambia de nombre cada mes ("POLITICA CJE AL 30SEP");
    # en la salida se llama siempre POLITICA para que Power BI pueda juntar los meses
    col_pol = columna_politica(detalle)
    if col_pol is None:
        detalle["POLITICA"] = pd.NA
    elif col_pol != "POLITICA":
        detalle = detalle.rename(columns={col_pol: "POLITICA"})

    # 5) Escritura
    rutas = [
        escribir(conciliacion, args.salida, "conciliacion", mes),
        escribir(detalle, args.salida, "detalle", mes),
        escribir(calidad, args.salida, "calidad", mes),
        escribir(ejecucion, args.salida, "ejecuciones", mes),
    ]
    if validacion is not None:
        rutas.append(escribir(validacion, args.salida, "validacion", mes))

    # 6) Resumen en consola
    c = conciliacion.iloc[0]
    print(f"\n=== Inventarios {mes} ===")
    print(f"Saldo GL {CONFIG['cuenta_gl']}: {c['saldoGL']:,.2f}")
    print(f"Total Kardex:            {c['total_kardex']:,.2f}")
    print(f"Diferencia Kardex - GL:  {c['diferencia']:,.2f}  ->  {c['conciliacion']}")
    print(f"Variación vs. mes ant.:  {c['alerta_variacion']}")
    print(f"SKU Únicos en el Kardex: {c['sku_unicos']:,}  |  Registros: {c['n_registros']:,}")
    print("Estado general:", kardex["Estado general"].value_counts().to_dict())
    if validacion is not None:
        print("\nValidación contra el Excel:")
        print(validacion[["columna_excel", "no_coinciden", "pct_coincidencia"]].to_string(index=False))
    print("\nArchivos escritos:")
    for r in rutas:
        print("  ", r)


if __name__ == "__main__":
    main()
