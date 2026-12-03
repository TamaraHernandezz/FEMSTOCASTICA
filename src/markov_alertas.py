#!/usr/bin/env python3
"""
Cadena de Markov de las alertas de antigüedad — Reto FEMSA, inventarios Chile.

Lee las tablas que ya generó Script-PowerBi.py (output/detalle/*.csv), sigue a
cada SKU mes con mes y estima las probabilidades de transición entre alertas.

Dos modelos:
  - "colores": estados VERDE / ÁMBAR / ROJO / SIN EXISTENCIA (lo que pidió el profe)
  - "meses":   estados 0, 1, ..., 12, 13+ meses de antigüedad / SIN EXISTENCIA.
               Este sí cumple la propiedad de Markov: cada mes el SKU suma 1,
               regresa a 0 si se recompra, o sale del inventario. Los colores
               salen de agrupar estados.

Uso (desde la raíz del repo, después de correr src/Script-PowerBi.py):
    python src/markov_alertas.py

Salidas (output/markov/):
    transiciones.csv          conteos y probabilidades origen -> destino
                              (por modelo, política y par de meses o "TODOS")
    pronostico_estados.csv    P(estar en ROJO en k meses) por estado de origen
    absorcion.csv             P(llegar a ROJO antes de salir) y tiempo esperado
    predicciones_sku.csv      riesgo de cada SKU del último mes
    estabilidad.csv           qué tanto cambia la matriz de un par de meses a otro
    backtest.csv              predicción del último mes vs. lo que pasó
    propiedades.csv           irreducible, aperiódica, ergódica, clases, |lambda_2|
    estacionaria.csv          distribución estacionaria pi y tiempos de recurrencia
    resumen.csv               datos de la corrida (trazabilidad)
"""
from __future__ import annotations

import argparse
import glob
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

# Raíz del repo: este script vive en src/
RAIZ = Path(__file__).resolve().parent.parent
CARPETA_SCRIPT = RAIZ

# =============================================================================
# CONFIGURACIÓN
# =============================================================================
CONFIG = {
    "carpeta_detalle": RAIZ / "data" / "processed" / "output" / "detalle",
    "carpeta_salida": RAIZ / "data" / "processed" / "output" / "markov",

    # Mismos umbrales que Script-PowerBi.py: ÁMBAR si meses > 6, ROJO si meses > 12
    "umbral_ambar": 6,
    "umbral_rojo": 12,

    # Horizontes de pronóstico (meses)
    "horizontes": [1, 3, 6],

    # Los SKUs con fecha de compra posterior al periodo salen con 0 meses de forma
    # artificial; con True no se usan para estimar (sus transiciones se descartan)
    "excluir_fecha_posterior": True,

    # Mínimo de transiciones para estimar una matriz propia de una política
    "min_transiciones_grupo": 500,

    # Mínimo de observaciones de un estado para medir su estabilidad
    "min_obs_estabilidad": 30,
}

FUERA = "SIN EXISTENCIA"
SIN_FECHA = "SIN FECHA"
ORDEN_COLORES = ["VERDE", "ÁMBAR", "ROJO", SIN_FECHA, FUERA]


def etiqueta_meses(m) -> str:
    """0..12 -> "0".."12"; 13 o más -> "13+"."""
    tope = CONFIG["umbral_rojo"] + 1
    if pd.isna(m):
        return SIN_FECHA
    m = int(m)
    return f"{tope}+" if m >= tope else str(m)


def color_de_meses(etiqueta: str) -> str:
    """Agrupa un estado del modelo de meses en su color."""
    if etiqueta in (FUERA, SIN_FECHA):
        return etiqueta
    m = int(etiqueta.rstrip("+"))
    if m > CONFIG["umbral_rojo"]:
        return "ROJO"
    if m > CONFIG["umbral_ambar"]:
        return "ÁMBAR"
    return "VERDE"


def estados_modelo(modelo: str, presentes: set[str]) -> list[str]:
    if modelo == "colores":
        return [e for e in ORDEN_COLORES if e in presentes or e in ("VERDE", "ÁMBAR", "ROJO", FUERA)]
    tope = CONFIG["umbral_rojo"] + 1
    base = [str(i) for i in range(tope)] + [f"{tope}+"]
    extra = [SIN_FECHA] if SIN_FECHA in presentes else []
    return base + extra + [FUERA]


def estados_rojos(modelo: str, estados: list[str]) -> list[str]:
    return [e for e in estados if (e == "ROJO" if modelo == "colores" else color_de_meses(e) == "ROJO")]


# =============================================================================
# CARGA: panel SKU x mes
# =============================================================================
def cargar_detalle(carpeta: Path) -> tuple[pd.DataFrame, dict]:
    archivos = sorted(glob.glob(str(carpeta / "detalle_*.csv")))
    if len(archivos) < 2:
        raise ValueError(f"Se necesitan al menos 2 meses en {carpeta}; hay {len(archivos)}.")

    partes = []
    for f in archivos:
        df = pd.read_csv(f, dtype={"CODIGO": "string"})
        col_pol = next((c for c in df.columns if str(c).upper().startswith("POLITICA")), None)
        df["POLITICA"] = df[col_pol] if col_pol else pd.NA
        if "Fecha compra posterior" not in df.columns:
            df["Fecha compra posterior"] = False
        partes.append(df[["mes", "CODIGO", "DESCRIPTOR", "VALORIZACION", "POLITICA",
                          "Meses antiguedad", "Alerta antiguedad", "Fecha compra posterior"]])
    detalle = pd.concat(partes, ignore_index=True)
    detalle["CODIGO"] = detalle["CODIGO"].str.strip()
    detalle["POLITICA"] = detalle["POLITICA"].astype("string").str.strip()
    detalle["Fecha compra posterior"] = detalle["Fecha compra posterior"].astype(str).str.lower() == "true"

    # Duplicados de CODIGO dentro de un mes: nos quedamos con el más antiguo (conservador)
    n_antes = len(detalle)
    detalle = (detalle.sort_values("Meses antiguedad", ascending=False, na_position="last")
                      .drop_duplicates(["mes", "CODIGO"]))
    info = {"archivos": len(archivos), "duplicados_eliminados": n_antes - len(detalle),
            "filas_fecha_posterior": int(detalle["Fecha compra posterior"].sum())}
    return detalle, info


def construir_panel(detalle: pd.DataFrame) -> pd.DataFrame:
    """Una fila por SKU del universo y por mes. Si el SKU no está en el Kárdex de
    ese mes, su estado es SIN EXISTENCIA."""
    meses = sorted(detalle["mes"].unique())
    universo = sorted(detalle["CODIGO"].unique())
    grid = pd.MultiIndex.from_product([meses, universo], names=["mes", "CODIGO"]).to_frame(index=False)
    panel = grid.merge(detalle, on=["mes", "CODIGO"], how="left")

    presente = panel["Alerta antiguedad"].notna() | panel["VALORIZACION"].notna()
    panel["estado_colores"] = np.where(presente, panel["Alerta antiguedad"].fillna(SIN_FECHA), FUERA)
    panel["estado_meses"] = np.where(presente, panel["Meses antiguedad"].map(etiqueta_meses), FUERA)

    # Estados artificiales: no se usan para estimar
    if CONFIG["excluir_fecha_posterior"]:
        malo = panel["Fecha compra posterior"].astype("boolean").fillna(False).astype(bool)
        panel.loc[malo, ["estado_colores", "estado_meses"]] = pd.NA

    # Política de cada SKU: la más reciente conocida
    politica = (detalle.sort_values("mes").dropna(subset=["POLITICA"])
                       .groupby("CODIGO")["POLITICA"].last())
    panel["POLITICA_SKU"] = panel["CODIGO"].map(politica).fillna("SIN POLÍTICA")
    return panel


def construir_transiciones(panel: pd.DataFrame) -> pd.DataFrame:
    meses = sorted(panel["mes"].unique())
    pares = []
    for a, b in zip(meses, meses[1:]):
        ta = panel.loc[panel["mes"] == a, ["CODIGO", "POLITICA_SKU", "estado_colores", "estado_meses"]]
        tb = panel.loc[panel["mes"] == b, ["CODIGO", "estado_colores", "estado_meses"]]
        t = ta.merge(tb, on="CODIGO", suffixes=("_origen", "_destino"))
        t["periodo"] = f"{a} → {b}"
        pares.append(t)
    return pd.concat(pares, ignore_index=True)


# =============================================================================
# ESTIMACIÓN
# =============================================================================
def matriz_conteos(t: pd.DataFrame, modelo: str, estados: list[str]) -> pd.DataFrame:
    o, d = f"estado_{modelo}_origen", f"estado_{modelo}_destino"
    t = t.dropna(subset=[o, d])
    return pd.crosstab(t[o], t[d]).reindex(index=estados, columns=estados, fill_value=0)


def a_probabilidades(conteos: pd.DataFrame) -> pd.DataFrame:
    """Normaliza por fila. Un estado sin observaciones se queda en sí mismo
    (fila identidad) para que la matriz siga siendo estocástica."""
    totales = conteos.sum(axis=1)
    P = conteos.div(totales.replace(0, np.nan), axis=0)
    for e in P.index[totales == 0]:
        P.loc[e] = 0.0
        P.loc[e, e] = 1.0
    return P


def matrices_por_grupo(t: pd.DataFrame, modelo: str, estados: list[str]) -> dict[str, pd.DataFrame]:
    grupos = {"TODOS": t}
    for pol in sorted(t["POLITICA_SKU"].dropna().unique()):
        sub = t[t["POLITICA_SKU"] == pol]
        if len(sub) >= CONFIG["min_transiciones_grupo"]:
            grupos[pol] = sub
    return {g: a_probabilidades(matriz_conteos(sub, modelo, estados)) for g, sub in grupos.items()}


def tabla_transiciones(t: pd.DataFrame, modelo: str, estados: list[str]) -> pd.DataFrame:
    filas = []
    grupos = {"TODOS": t, **{p: t[t["POLITICA_SKU"] == p] for p in t["POLITICA_SKU"].unique()}}
    for grupo, sub in grupos.items():
        periodos = [("TODOS", sub)] + [(p, sub[sub["periodo"] == p]) for p in sorted(sub["periodo"].unique())]
        for periodo, s in periodos:
            C = matriz_conteos(s, modelo, estados)
            tot = C.sum(axis=1)
            larga = C.stack().rename("conteo").reset_index()
            larga.columns = ["origen", "destino", "conteo"]
            larga["total_origen"] = larga["origen"].map(tot)
            larga["probabilidad"] = larga["conteo"] / larga["total_origen"].replace(0, np.nan)
            larga.insert(0, "periodo", periodo)
            larga.insert(0, "grupo", grupo)
            larga.insert(0, "modelo", modelo)
            filas.append(larga)
    return pd.concat(filas, ignore_index=True)


def pronostico_estados(P: pd.DataFrame, modelo: str, grupo: str) -> pd.DataFrame:
    """P^k: probabilidad de estar en ROJO / SIN EXISTENCIA dentro de k meses."""
    rojos = estados_rojos(modelo, list(P.index))
    filas = []
    for k in range(1, max(CONFIG["horizontes"]) + 1):
        Pk = np.linalg.matrix_power(P.to_numpy(), k)
        Pk = pd.DataFrame(Pk, index=P.index, columns=P.columns)
        for e in P.index:
            filas.append({"modelo": modelo, "grupo": grupo, "origen": e, "k": k,
                          "prob_rojo": Pk.loc[e, rojos].sum(),
                          "prob_sin_existencia": Pk.loc[e, FUERA]})
    return pd.DataFrame(filas)


def absorcion(P: pd.DataFrame, modelo: str, grupo: str) -> pd.DataFrame:
    """Cadena absorbente: ROJO y SIN EXISTENCIA se vuelven absorbentes.
    Responde: desde cada estado, ¿qué tan probable es llegar a ROJO antes de salir
    del inventario, y cuántos meses tarda en promedio en pasar una de las dos?
    (Q = transitorios, R = transitorios -> absorbentes, N = (I - Q)^-1)"""
    rojos = estados_rojos(modelo, list(P.index))
    absorbentes = rojos + [FUERA]
    transitorios = [e for e in P.index if e not in absorbentes]
    Q = P.loc[transitorios, transitorios].to_numpy()
    R = P.loc[transitorios, absorbentes].to_numpy()
    try:
        N = np.linalg.inv(np.eye(len(transitorios)) - Q)
        B = N @ R
        t = N.sum(axis=1)
    except np.linalg.LinAlgError:
        B = np.full((len(transitorios), len(absorbentes)), np.nan)
        t = np.full(len(transitorios), np.nan)
    return pd.DataFrame({
        "modelo": modelo, "grupo": grupo, "origen": transitorios,
        "prob_llegar_rojo": B[:, :len(rojos)].sum(axis=1),
        "prob_salir_antes": B[:, -1],
        "meses_esperados_hasta_absorcion": t,
    })


def matriz_para(matrices: dict, politica: str) -> tuple[pd.DataFrame, str]:
    return (matrices[politica], politica) if politica in matrices else (matrices["TODOS"], "TODOS")


def predicciones_sku(panel: pd.DataFrame, matrices: dict[str, dict]) -> pd.DataFrame:
    ultimo = panel["mes"].max()
    act = panel[(panel["mes"] == ultimo) & (panel["estado_meses"] != FUERA)].copy()
    act = act.dropna(subset=["estado_meses", "estado_colores"])

    for modelo in ("meses", "colores"):
        col = f"estado_{modelo}"
        cache = {}
        for k in CONFIG["horizontes"]:
            probs, grupos = [], []
            for estado, pol in zip(act[col], act["POLITICA_SKU"]):
                P, g = matriz_para(matrices[modelo], pol)
                clave = (g, k)
                if clave not in cache:
                    Pk = pd.DataFrame(np.linalg.matrix_power(P.to_numpy(), k), index=P.index, columns=P.columns)
                    cache[clave] = Pk[estados_rojos(modelo, list(P.index))].sum(axis=1)
                probs.append(cache[clave].get(estado, np.nan))
                grupos.append(g)
            sufijo = "" if modelo == "meses" else "_colores"
            act[f"prob_rojo_{k}m{sufijo}"] = probs
            if modelo == "meses":
                act["matriz_usada"] = grupos

    for k in CONFIG["horizontes"]:
        act[f"valor_en_riesgo_{k}m"] = act["VALORIZACION"] * act[f"prob_rojo_{k}m"]

    columnas = (["mes", "CODIGO", "DESCRIPTOR", "POLITICA_SKU", "Meses antiguedad", "estado_meses",
                 "estado_colores", "VALORIZACION", "matriz_usada"]
                + [f"prob_rojo_{k}m" for k in CONFIG["horizontes"]]
                + [f"prob_rojo_{k}m_colores" for k in CONFIG["horizontes"]]
                + [f"valor_en_riesgo_{k}m" for k in CONFIG["horizontes"]])
    k_orden = f"prob_rojo_{CONFIG['horizontes'][1] if len(CONFIG['horizontes']) > 1 else CONFIG['horizontes'][0]}m"
    return (act[columnas].rename(columns={"POLITICA_SKU": "POLITICA"})
               .sort_values([k_orden, "VALORIZACION"], ascending=False))


def propiedades(P: pd.DataFrame, modelo: str, grupo: str) -> tuple[dict, pd.DataFrame]:
    """Clasificación de la cadena: clases de comunicación, irreducibilidad,
    periodo, ergodicidad, distribución estacionaria y velocidad de convergencia."""
    estados = list(P.index)
    M = P.to_numpy()
    n = len(estados)
    A = M > 0

    # Alcanzabilidad: R[i, j] = True si se puede llegar de i a j en 0 o más pasos
    R = A | np.eye(n, dtype=bool)
    for _ in range(n):
        R = R | ((R.astype(int) @ A.astype(int)) > 0)
    comunican = R & R.T

    # Clases de comunicación y cuáles son cerradas (recurrentes en una cadena finita)
    clases, vistos = [], set()
    for i in range(n):
        if i in vistos:
            continue
        clase = [j for j in range(n) if comunican[i, j]]
        vistos.update(clase)
        clases.append(clase)
    cerrada = [not A[np.ix_(c, [j for j in range(n) if j not in c])].any() for c in clases]

    # Periodo de cada clase cerrada: mcd de los k con (P^k)_ii > 0
    def periodo(c):
        i = c[0]
        Ak, g = np.eye(n, dtype=int), 0
        for k in range(1, n * n + 1):
            Ak = ((Ak @ A.astype(int)) > 0).astype(int)
            if Ak[i, i]:
                g = int(np.gcd(g, k))
                if g == 1:
                    break
        return g
    periodos = [periodo(c) for c, ce in zip(clases, cerrada) if ce]

    irreducible = len(clases) == 1
    aperiodica = all(d == 1 for d in periodos)

    # Distribución estacionaria: pi P = pi, sum(pi) = 1
    sistema = np.vstack([M.T - np.eye(n), np.ones(n)])
    lado = np.r_[np.zeros(n), 1.0]
    pi = np.linalg.lstsq(sistema, lado, rcond=None)[0]
    pi = np.clip(pi, 0, None)
    pi = pi / pi.sum() if pi.sum() > 0 else pi

    # |lambda_2| controla qué tan rápido se olvida el estado inicial
    vals = np.sort(np.abs(np.linalg.eigvals(M)))[::-1]
    lam2 = float(vals[1]) if n > 1 else np.nan
    meses_mezcla = float(np.log(0.01) / np.log(lam2)) if 0 < lam2 < 1 else np.nan

    diag = np.diag(M)
    nombres = lambda c: "{" + ", ".join(estados[j] for j in c) + "}"
    info = {
        "modelo": modelo, "grupo": grupo,
        "irreducible": irreducible,
        "n_clases": len(clases),
        "clases": " | ".join(nombres(c) + (" cerrada" if ce else " transitoria") for c, ce in zip(clases, cerrada)),
        "periodo": periodos[0] if len(set(periodos)) == 1 else str(periodos),
        "aperiodica": aperiodica,
        "ergodica": irreducible and aperiodica,
        "estacionaria_unica": irreducible,
        "estados_absorbentes": ", ".join(e for e, d in zip(estados, diag) if d >= 1 - 1e-12) or "ninguno",
        "casi_absorbentes_p_ii_mayor_90": ", ".join(f"{e} ({d:.1%})" for e, d in zip(estados, diag) if 0.9 <= d < 1 - 1e-12) or "ninguno",
        "segundo_valor_propio": lam2,
        "meses_para_olvidar_estado_inicial_99": meses_mezcla,
    }
    est = pd.DataFrame({
        "modelo": modelo, "grupo": grupo, "estado": estados, "pi": pi,
        "tiempo_medio_recurrencia_meses": np.where(pi > 0, 1 / np.where(pi > 0, pi, 1), np.nan),
    })
    return info, est


def estabilidad(t: pd.DataFrame, P_global: pd.DataFrame, modelo: str, estados: list[str]) -> pd.DataFrame:
    """Distancia de variación total entre la fila de cada par de meses y la fila
    de la matriz global: 0 = idéntica, 1 = completamente distinta."""
    filas = []
    for periodo in sorted(t["periodo"].unique()):
        C = matriz_conteos(t[t["periodo"] == periodo], modelo, estados)
        tot = C.sum(axis=1)
        P = a_probabilidades(C)
        for e in estados:
            if tot[e] < CONFIG["min_obs_estabilidad"]:
                continue
            filas.append({"modelo": modelo, "periodo": periodo, "origen": e, "n": int(tot[e]),
                          "distancia_vt": 0.5 * float((P.loc[e] - P_global.loc[e]).abs().sum())})
    return pd.DataFrame(filas)


def backtest(t: pd.DataFrame, estados_por_modelo: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Estima con todos los pares menos el último y predice el último mes."""
    periodos = sorted(t["periodo"].unique())
    if len(periodos) < 2:
        return pd.DataFrame(), pd.DataFrame()
    entrena, prueba = t[t["periodo"] != periodos[-1]], t[t["periodo"] == periodos[-1]]

    agregados, metricas = [], []
    for modelo, estados in estados_por_modelo.items():
        o, d = f"estado_{modelo}_origen", f"estado_{modelo}_destino"
        P = a_probabilidades(matriz_conteos(entrena, modelo, estados))
        rojos = estados_rojos(modelo, estados)
        pr = prueba.dropna(subset=[o, d])

        # Distribución agregada del último mes, en colores para comparar modelos
        dist = P.loc[pr[o]].to_numpy().sum(axis=0)
        pred = pd.Series(dist, index=P.columns)
        real = pr[d].value_counts().reindex(P.columns, fill_value=0)
        if modelo == "meses":
            pred = pred.groupby(color_de_meses).sum()
            real = real.groupby(color_de_meses).sum()
        for e in pred.index:
            agregados.append({"modelo": modelo, "periodo_predicho": periodos[-1], "estado": e,
                              "predicho": round(float(pred[e]), 1), "real": int(real.get(e, 0))})

        # Brier score para "estará en ROJO el siguiente mes" (más bajo = mejor)
        p = P.loc[pr[o], rojos].sum(axis=1).to_numpy()
        y = pr[d].isin(rojos).to_numpy().astype(float)
        metricas.append({"modelo": modelo, "brier_rojo": float(np.mean((p - y) ** 2)), "n": len(y)})

    # Referencia: "el SKU sigue en el mismo color" (si no le ganamos a esto, el modelo no aporta)
    pr = prueba.dropna(subset=["estado_colores_origen", "estado_colores_destino"])
    p = (pr["estado_colores_origen"] == "ROJO").to_numpy().astype(float)
    y = (pr["estado_colores_destino"] == "ROJO").to_numpy().astype(float)
    metricas.append({"modelo": "persistencia (referencia)", "brier_rojo": float(np.mean((p - y) ** 2)), "n": len(y)})
    return pd.DataFrame(agregados), pd.DataFrame(metricas)


# =============================================================================
# ORQUESTADOR
# =============================================================================
def main(argv=None):
    p = argparse.ArgumentParser(description="Cadena de Markov de alertas de antigüedad")
    p.add_argument("--detalle", type=Path, default=CONFIG["carpeta_detalle"])
    p.add_argument("--salida", type=Path, default=CONFIG["carpeta_salida"])
    args = p.parse_args(argv)
    inicio = datetime.now()

    detalle, info = cargar_detalle(args.detalle)
    panel = construir_panel(detalle)
    t = construir_transiciones(panel)

    presentes = {"colores": set(panel["estado_colores"].dropna()), "meses": set(panel["estado_meses"].dropna())}
    estados = {m: estados_modelo(m, presentes[m]) for m in ("colores", "meses")}
    matrices = {m: matrices_por_grupo(t, m, estados[m]) for m in estados}

    trans = pd.concat([tabla_transiciones(t, m, estados[m]) for m in estados], ignore_index=True)
    pron = pd.concat([pronostico_estados(P, m, g) for m in matrices for g, P in matrices[m].items()],
                     ignore_index=True)
    absor = pd.concat([absorcion(P, m, g) for m in matrices for g, P in matrices[m].items()],
                      ignore_index=True)
    pred = predicciones_sku(panel, matrices)
    estab = pd.concat([estabilidad(t, matrices[m]["TODOS"], m, estados[m]) for m in estados], ignore_index=True)
    bt_agr, bt_met = backtest(t, estados)
    props = [propiedades(P, m, g) for m in matrices for g, P in matrices[m].items()]
    tabla_props = pd.DataFrame([x[0] for x in props])
    tabla_estacionaria = pd.concat([x[1] for x in props], ignore_index=True)

    meses = sorted(panel["mes"].unique())
    resumen = pd.DataFrame([{
        "fecha_ejecucion": inicio.strftime("%Y-%m-%d %H:%M:%S"),
        "meses": f"{meses[0]} a {meses[-1]}",
        "n_meses": len(meses),
        "n_pares_de_meses": len(meses) - 1,
        "skus_universo": panel["CODIGO"].nunique(),
        "transiciones_usadas_colores": int(t[["estado_colores_origen", "estado_colores_destino"]].notna().all(axis=1).sum()),
        "duplicados_eliminados": info["duplicados_eliminados"],
        "filas_fecha_posterior": info["filas_fecha_posterior"],
        "excluir_fecha_posterior": CONFIG["excluir_fecha_posterior"],
        "matrices_por_politica": ", ".join(g for g in matrices["colores"] if g != "TODOS") or "ninguna",
        "umbral_ambar": CONFIG["umbral_ambar"],
        "umbral_rojo": CONFIG["umbral_rojo"],
    }])

    args.salida.mkdir(parents=True, exist_ok=True)
    salidas = {
        "transiciones": trans, "pronostico_estados": pron, "absorcion": absor,
        "predicciones_sku": pred, "estabilidad": estab, "backtest": bt_agr,
        "backtest_metricas": bt_met, "resumen": resumen,
        "propiedades": tabla_props, "estacionaria": tabla_estacionaria,
    }
    for nombre, df in salidas.items():
        df.to_csv(args.salida / f"{nombre}.csv", index=False, encoding="utf-8-sig")

    # Resumen en consola
    P = matrices["colores"]["TODOS"]
    print(f"\n=== Cadena de Markov: {meses[0]} a {meses[-1]} ({len(meses) - 1} transiciones por SKU) ===")
    print("\nMatriz de transición (colores, todas las políticas):")
    print(P.round(3).to_string())
    print("\nP(llegar a ROJO antes de salir del inventario):")
    print(absor[(absor["modelo"] == "colores") & (absor["grupo"] == "TODOS")]
          [["origen", "prob_llegar_rojo", "meses_esperados_hasta_absorcion"]].round(3).to_string(index=False))
    if not bt_met.empty:
        print("\nBacktest (Brier, más bajo = mejor):")
        print(bt_met.round(4).to_string(index=False))
    pc = tabla_props[(tabla_props["modelo"] == "colores") & (tabla_props["grupo"] == "TODOS")].iloc[0]
    print("\nPropiedades (colores, TODOS):")
    print(f"  Irreducible: {pc['irreducible']} | Aperiódica: {pc['aperiodica']} | Ergódica: {pc['ergodica']}")
    print(f"  Clases: {pc['clases']}")
    print(f"  Casi absorbentes: {pc['casi_absorbentes_p_ii_mayor_90']}")
    print(f"  |lambda_2| = {pc['segundo_valor_propio']:.4f} (~{pc['meses_para_olvidar_estado_inicial_99']:.0f} meses para olvidar el estado inicial)")
    ec = tabla_estacionaria[(tabla_estacionaria["modelo"] == "colores") & (tabla_estacionaria["grupo"] == "TODOS")]
    print("\nDistribución estacionaria (colores, TODOS):")
    print(ec[["estado", "pi", "tiempo_medio_recurrencia_meses"]].round(4).to_string(index=False))
    print(f"\nArchivos en {args.salida}")


if __name__ == "__main__":
    main()
