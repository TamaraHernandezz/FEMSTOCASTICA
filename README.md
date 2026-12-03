# Reto FEMSA · Alertas de inventario (Kárdex vs. Balanza)

Pipeline en Python que automatiza la revisión mensual de inventarios de Auditoría Interna
(FEMSA Salud, caso Chile): concilia la cuenta de existencias contra el Kárdex, calcula las
alertas por SKU y genera las tablas que alimentan el tablero de Power BI. Incluye además un
modelo de cadenas de Markov para anticipar qué productos llegarán a alerta roja.

**Componentes principales:**

| Script | Qué hace | Lee | Escribe |
|---|---|---|---|
| `src/Script-PowerBi.py` | Pipeline mensual: limpieza, conciliación y alertas por SKU | `data/raw/Kardex/`, `data/raw/Balanza/` | `data/processed/output/conciliacion`, `detalle`, `calidad`, `ejecuciones` |
| `src/markov_alertas.py` | Cadena de Markov sobre las alertas de antigüedad | `data/processed/output/detalle/` | `data/processed/output/markov/` |

El tablero de Power BI se incluye como plantilla `.pbit` (sin datos) y se conecta a `data/processed/output/`.

> **¿Eres usuario de FEMSA?** La guía paso a paso para operar la herramienta cada mes está en [`GUIA_DE_USO.md`](GUIA_DE_USO.md).

> Los datos de FEMSA son confidenciales y **no** forman parte de este repositorio.

---

## Guía rápida: lo que se hizo

| Etapa | Qué se hizo | Resultado |
|---|---|---|
| **Kick-off y juntas con FEMSA** | Definición del caso de Inventarios: conciliación de la cuenta 184 contra el Kárdex, antigüedad con semáforo, política de canje (P0/P1), variación mensual y vista en CLP y MXN | Requerimientos y reglas de negocio |
| **Entregable 1** | Ingeniería inversa del Excel de FEMSA: cada fórmula se tradujo a una función de Python y se validó contra el mes de ejemplo | `notebooks/femsa_entregable_1.ipynb` |
| **Pipeline** | El notebook se convirtió en un script que procesa cualquier mes con un solo comando, tolera variaciones en los archivos y deja trazabilidad | `src/Script-PowerBi.py` → `data/processed/output/` |
| **Tablero Power BI** | Tablero conectado a `data/processed/output/` con un parámetro de ruta: Resumen, Antigüedad, Estado general, Calidad de datos y Markov | `reports/Tablero_Inventarios_FEMSA.pbit` |
| **Cadenas de Markov** | Probabilidades de transición entre alertas, pronóstico a k meses, cadena absorbente, riesgo por SKU, propiedades y validación | `src/markov_alertas.py` → `data/processed/output/markov/` |
| **Reporte** | Estimación, propiedades, ejemplos, conclusiones, limitaciones y estrategias de negocio | Documento en Overleaf |

---

## Estructura del repositorio

```
FEMSTOCASTICA/
├── data/
│   ├── raw/
│   │   ├── Kardex/INV_Kardex_AAAAMM.xlsx.age     Kárdex mensual (cifrado, vía DVC)
│   │   ├── Balanza/AAAAMM_Balanza.xlsx.age        Balanza mensual (cifrado, vía DVC)
│   │   └── Consulta_TC.xlsx.age                   Tipos de cambio MXN/CLP (Banxico, SF57773)
│   └── processed/output/                          Salidas cifradas (vía DVC)
│       ├── conciliacion/   1 fila por mes
│       ├── detalle/        1 fila por SKU en el mes
│       ├── calidad/        1 fila por hallazgo de calidad
│       ├── ejecuciones/    1 fila por corrida (trazabilidad)
│       └── markov/         tablas del modelo de Markov
├── src/
│   ├── Script-PowerBi.py        Pipeline mensual de alertas
│   └── markov_alertas.py        Modelo de cadenas de Markov
├── notebooks/femsa_entregable_1.ipynb   Entregable 1 (fórmulas del Excel en Python)
├── reports/Tablero_Inventarios_FEMSA.pbit  Plantilla del tablero (sin datos)
├── scripts/
│   ├── setup_dvc_remote.sh      Configura las credenciales de DAGsHub desde .env
│   ├── encrypt_all.sh           Cifra todos los datos y los registra en DVC
│   ├── dvc_encrypt.sh           Cifra un archivo
│   └── dvc_decrypt.sh           Descifra todos los .age de data/
├── .age/recipients.txt          Llave pública del equipo (la privada key.txt NO se sube)
├── pyproject.toml, uv.lock      Entorno reproducible con uv
└── README.md
```

En Git solo viven el código, los punteros `.dvc` y la llave pública. Los datos viven cifrados en
DAGsHub; en claro solo existen en la computadora de quien tenga la llave privada.

---

## Requisitos

- [uv](https://docs.astral.sh/uv/) (entorno y dependencias; Python 3.13).
- [age](https://github.com/FiloSottile/age) para cifrar y descifrar (`brew install age` en macOS).
- Acceso al repositorio de DAGsHub del equipo y un token personal.
- La llave privada del equipo (`.age/key.txt`), entregada por un canal privado.
- Power BI Desktop (Windows) para abrir el tablero.

## Reproducir desde cero

```bash
git clone https://github.com/TamaraHernandezz/FEMSTOCASTICA.git
cd FEMSTOCASTICA
uv sync                                   # instala el entorno exacto de uv.lock
uv run nbstripout --install               # evita subir outputs de notebooks
```

1. **Credenciales de DAGsHub.** Crear un archivo `.env` en la raíz (nunca se sube):
   ```
   DVC_DAGSHUB_TOKEN=tu-token-de-dagshub
   ```
   y configurar DVC:
   ```bash
   ./scripts/setup_dvc_remote.sh
   ```
2. **Llave privada.** Colocar `key.txt` en `.age/key.txt`.
3. **Bajar y descifrar los datos:**
   ```bash
   uv run dvc pull
   ./scripts/dvc_decrypt.sh
   ```
4. **Regenerar las salidas** (sección *Uso mensual*) o usar las que ya vienen descifradas en `data/processed/output/`.
5. **Abrir el tablero:** abrir `reports/Tablero_Inventarios_FEMSA.pbit` y, cuando lo pida, indicar en
   `RutaBase` la ruta completa de `data/processed/output` (sin comillas).

---

## Uso mensual

Desde la carpeta del proyecto.

**1. Procesar un mes**

```bash
uv run python src/Script-PowerBi.py --mes 202607 --tc 0.01872
```

**2. Procesar varios meses** (en orden cronológico, porque la variación mensual lee el mes anterior)

macOS / Linux:
```bash
for par in 202601:0.0201 202602:0.01963 202603:0.01926 202604:0.01944 202605:0.01943 202606:0.01887 202607:0.01872; do
  m=${par%%:*}; tc=${par##*:}
  uv run python src/Script-PowerBi.py --mes $m --tc $tc
done
```

Windows (PowerShell):
```powershell
$tc = @{202601=0.0201; 202602=0.01963; 202603=0.01926; 202604=0.01944; 202605=0.01943; 202606=0.01887; 202607=0.01872}
foreach ($m in ($tc.Keys | Sort-Object)) { uv run python src/Script-PowerBi.py --mes $m --tc $tc[$m] }
```

**3. Si un Kárdex no trae la hoja TD DETA** (de donde sale el RECETARIO), se vuelve a correr ese mes con el monto:

```bash
uv run python src/Script-PowerBi.py --mes 202607 --tc 0.01872 --recetario <MONTO_CLP>
```

**4. Actualizar el modelo de Markov**

```bash
uv run python src/markov_alertas.py
```

**5. Cifrar y subir los datos nuevos:**

```bash
./scripts/encrypt_all.sh
uv run dvc push
```

**6. Actualizar Power BI:** *Inicio → Actualizar*. El parámetro `RutaBase` apunta a `data/processed/output`.

### Opciones de `Script-PowerBi.py`

| Opción | Qué hace |
|---|---|
| `--mes AAAAMM` | Arma las rutas con los patrones de `CONFIG` |
| `--kardex RUTA`, `--balanza RUTA` | Rutas explícitas (tienen prioridad sobre `--mes`) |
| `--tc NUM` | Tipo de cambio del mes (MXN por 1 CLP). Sin él, las columnas MXN quedan vacías |
| `--recetario NUM` | RECETARIO del mes en CLP, si el Kárdex no trae la hoja TD DETA |
| `--fecha-ref AAAA-MM-DD` | Fecha contra la que se mide la antigüedad (por defecto, el PERIODO del Kárdex) |
| `--validar` | Compara las alertas contra las columnas que ya trae el Excel de FEMSA |
| `--salida RUTA` | Carpeta de salida (por defecto `data/processed/output/`) |

---

## Cómo funciona `Script-PowerBi.py`

### 0. Configuración (`CONFIG`)

Todo lo que el negocio podría cambiar está en un solo bloque al inicio del script:

| Clave | Valor | Significado |
|---|---|---|
| `patron_kardex`, `patron_balanza` | `data/raw/Kardex/INV_Kardex_{mes}.xlsx`, `data/raw/Balanza/{mes}_Balanza.xlsx` | Nombres esperados de los archivos |
| `hoja_kardex`, `hoja_td`, `hoja_balanza` | `DETALLE KARDEX`, `TD DETA`, `FCV` | Hojas que se leen |
| `cuenta_gl` | `CTA_000184` | Cuenta de existencias que se concilia |
| `conciliacion_tolerancia_tipo` | `absoluta` | `absoluta` (en CLP) o `relativa` (fracción del saldo) |
| `conciliacion_tolerancia` | `1.0` | Diferencia permitida: 1 CLP (solo redondeo) |
| `umbral_variacion` | `0.05` | Alerta si el saldo varía más de 5 % contra el mes anterior |
| `tolerancia_dif_valorizacion` | `1.0` | `ABS(K)>1` de la fórmula de Estado general |
| `rangos_antiguedad` | `(6, 12)` para P0, P1 y default | ÁMBAR si más de 6 meses, ROJO si más de 12 |
| `recetarios_manuales` | `{}` | `{"AAAA-MM": monto}` para meses sin TD DETA |

### 1. Lectura tolerante

- **`leer_kardex`**: busca la hoja del Kárdex ignorando espacios y mayúsculas. Si no la encuentra, usa la hoja que tenga las columnas `PERIODO, CODIGO, STOCK, COSTO, VALORIZACION, FULCOM` y avisa cuál usó.
- **`leer_balanza`**: igual para la hoja `FCV`. Ignora hojas de caché del sistema.
- Si ninguna hoja sirve, el script se detiene con un mensaje que indica el archivo y las hojas que contiene. **Nunca adivina en silencio.**

### 2. Limpieza

- **`limpieza_kardex`**: corrige tipos (fechas, números, `CODIGO` como texto) y **separa la fila de total** que el Excel trae al final del detalle. Sin esto, la suma de valorización saldría al doble.
- **`limpieza_balanza`**: quita las filas de encabezado y nombra las columnas.
- **`limpieza_td_deta`**: lee la tabla dinámica y toma el RECETARIO del mes **buscándolo por fecha**, no por número de fila.

### 3. Saldo contable

- **`saldo_cuenta_gl`**: `saldoGL = Balance (débito) − Balance (crédito)` de la cuenta 184.
- La columna "Movimiento del mes" no se usa como fuente porque viene vacía en varios meses. Cuando sí viene llena, se usa como **comprobación** (`cuadra_columna_K`).

### 4. Alertas por SKU

| Función | Columna | Regla |
|---|---|---|
| `meses_antiguedad` | `Meses antiguedad`, `Fecha compra posterior` | Meses entre PERIODO (o `--fecha-ref`) y FULCOM. Marca compras con fecha posterior al mes |
| `alerta_antiguedad` | `Alerta antiguedad` | SIN FECHA / ROJO (> 12) / ÁMBAR (> 6) / VERDE, según la política del SKU |
| `dif_valor` | `Diferencia valorizacion` | VALORIZACION − STOCK × COSTO |
| `alertaStock` | `Alerta stock` | DATOS INCOMPLETOS / NEGATIVO / CERO / OK |
| `alertaCosto` | `Alerta costo` | DATOS INCOMPLETOS / INVALIDO (≤ 0) / OK |
| `alertaConversion` | `Alerta conversion` | INVÁLIDA (vacía o ≤ 0) / REVISAR (≠ 1) / OK |
| `alerta_duplicado` | `Alerta duplicado` | DUPLICADO en **todas** las apariciones de un código repetido |
| `estado_general` | `Estado general` | Fórmula del Excel de FEMSA (abajo) |
| `convertir_mxn` | `Tipo de cambio`, `VALORIZACION MXN` | VALORIZACION × tipo de cambio del mes |

**Estado general** (traducción de `=SI(O(J="ROJO",L<>"OK",M<>"OK",ABS(K)>1,N<>"OK",O<>"OK"),"REVISAR",SI(J="ÁMBAR","MONITOREAR","OK"))`):

- **REVISAR**: antigüedad ROJO, o alguna alerta de stock, costo, conversión o duplicado distinta de OK, o |diferencia de valorización| > 1.
- **MONITOREAR**: antigüedad ÁMBAR, si no aplica REVISAR.
- **OK**: todo lo demás.

### 5. Conciliación (`tabla_conciliacion`)

```
total_kardex = suma de VALORIZACION + RECETARIO
diferencia   = total_kardex − saldoGL
```

| Estado | Condición |
|---|---|
| CONCILIADO | \|diferencia\| ≤ tolerancia |
| DIFERENCIA | \|diferencia\| > tolerancia |
| SIN RECETARIO | el mes no tiene RECETARIO (ni en TD DETA ni capturado a mano) |

**Variación mensual**: `(saldoGL − saldoGL del mes anterior) / |saldoGL del mes anterior|`. El saldo anterior se lee del CSV de conciliación del mes previo (`leer_saldo_anterior`), por eso los meses se corren en orden. El primer mes sale como `SIN MES ANTERIOR`.

### 6. Escritura (`escribir`)

Un archivo **por mes y por tabla**, en UTF-8 con fechas ISO. Reprocesar un mes sobrescribe su archivo, sin duplicar. La columna de política se escribe siempre como `POLITICA`, aunque en el Excel cambie de nombre cada mes.

---

## Tablas de salida

### `data/processed/output/conciliacion/conciliacion_AAAA-MM.csv` (1 fila = 1 mes)

`mes, saldoGL, sum_kardex, recetario, total_kardex, diferencia, diferencia_pct, tolerancia, conciliacion, saldoGL_mes_anterior, variacion_mes_anterior, alerta_variacion, tipo_cambio, saldoGL_mxn, total_kardex_mxn, n_registros, sku_unicos`

### `data/processed/output/detalle/detalle_AAAA-MM.csv` (1 fila = 1 SKU en el mes)

`mes, PERIODO, CODIGO, DESCRIPTOR, STOCK, COSTO, VALORIZACION, FULCOM, UNID CONV, LINEA, NOMBRE LINEA, POLITICA, Meses antiguedad, Fecha compra posterior, Alerta antiguedad, Diferencia valorizacion, Alerta stock, Alerta costo, Alerta conversion, Alerta duplicado, Estado general, Tipo de cambio, VALORIZACION MXN`

### `data/processed/output/calidad/calidad_AAAA-MM.csv` (1 fila = 1 hallazgo)

`mes, CODIGO, tipo, valor`. Tipos: alerta de stock, costo, conversión o duplicado; sin fecha de compra; diferencia de valorización; fecha de compra posterior.

### `data/processed/output/ejecuciones/ejecuciones_AAAA-MM.csv` (1 fila = 1 corrida)

Trazabilidad de cada mes:

| Columna | Para qué |
|---|---|
| `fecha_ejecucion`, `segundos` | Cuándo se corrió y cuánto tardó |
| `archivo_kardex`, `archivo_balanza` | Archivos exactos que se usaron |
| `version_reglas`, `fecha_ref_antiguedad` | Con qué reglas se calculó |
| `n_registros`, `n_filas_descartadas` | SKUs procesados y filas separadas (p. ej., la fila de total) |
| `total_fila_excel`, `sum_kardex`, `cuadra_con_total_excel` | La suma del detalle cuadra con el total del propio Excel |
| `recetario_disponible`, `fuente_recetario` | De dónde salió el RECETARIO: `TD DETA`, `MANUAL (--recetario)`, `MANUAL (CONFIG)` o `NO DISPONIBLE` |
| `saldoGL_columna_K`, `cuadra_columna_K` | Comprobación contra la columna "Movimiento del mes" |
| `columna_politica_original` | Nombre original de la columna de política en el Excel |

### `data/processed/output/validacion/` (solo con `--validar`)

Por columna: cuántos SKUs coinciden con lo que ya calculaba el Excel de FEMSA y el porcentaje de coincidencia.

---

## Cómo funciona `markov_alertas.py`

Modela cómo envejece el inventario: si un SKU hoy está en VERDE, ÁMBAR o ROJO, qué tan probable
es que el próximo mes cambie de alerta. No vuelve a leer los Excel; usa lo que ya generó
`Script-PowerBi.py` en `data/processed/output/detalle/`.

```bash
uv run python src/markov_alertas.py                          # usa data/processed/output/detalle y escribe .../markov
uv run python src/markov_alertas.py --detalle RUTA --salida RUTA
```

Se corre **después** del pipeline, cada vez que se agrega o reprocesa un mes. Necesita al menos dos meses.

### 0. Configuración (`CONFIG`)

| Clave | Valor | Significado |
|---|---|---|
| `carpeta_detalle`, `carpeta_salida` | `data/processed/output/detalle`, `data/processed/output/markov` | De dónde lee y dónde escribe |
| `umbral_ambar`, `umbral_rojo` | `6`, `12` | Mismos umbrales del semáforo: ÁMBAR > 6 meses, ROJO > 12 |
| `horizontes` | `[1, 3, 6]` | Meses a los que se pronostica el riesgo por SKU |
| `excluir_fecha_posterior` | `True` | No usar para estimar los SKUs con fecha de compra posterior al periodo (su antigüedad de 0 es artificial) |
| `min_transiciones_grupo` | `500` | Mínimo de transiciones para estimar una matriz propia de una política (P0 / P1) |
| `min_obs_estabilidad` | `30` | Mínimo de SKUs en un estado para medir su estabilidad entre meses |

### 1. Espacio de estados

Se estiman dos cadenas:

| Modelo | Estados | Para qué |
|---|---|---|
| **Colores** | VERDE, ÁMBAR, ROJO, SIN EXISTENCIA (y SIN FECHA si aparece) | Es el criterio con el que opera el negocio |
| **Meses** | 0, 1, …, 12, 13+, SIN EXISTENCIA | Cumple la propiedad de Markov: cada mes el SKU suma un mes, regresa a 0 si se recompra o sale del inventario |

- **SIN EXISTENCIA**: el SKU no aparece en el Kárdex de ese mes. Sin este estado las filas de la matriz no sumarían 1. No equivale a "vendido": hay SKUs que salen y regresan.
- **Por qué dos modelos**: todos los SKUs en ÁMBAR (7–12 meses) comparten color, pero uno de 12 meses está a un paso de ROJO y uno de 7 no. El color no resume la información relevante del pasado, por lo que la cadena de colores **viola** la propiedad de Markov; la de meses la cumple. Los colores se obtienen agrupando los estados de meses (`color_de_meses`).

Funciones auxiliares: `etiqueta_meses` (meses → estado `0`…`13+`), `color_de_meses` (estado → color), `estados_modelo` (lista ordenada de estados), `estados_rojos` (qué estados cuentan como ROJO: `ROJO` o `13+`).

### 2. Carga (`cargar_detalle`)

1. Junta todos los `data/processed/output/detalle/detalle_*.csv`.
2. Si un `CODIGO` aparece más de una vez en un mes, conserva el registro de **mayor antigüedad** (criterio conservador: es preferible alertar de más). Los duplicados ya se reportan en el tablero con `Alerta duplicado`.
3. Registra cuántos duplicados quitó y cuántas filas tienen fecha de compra posterior (van a `resumen.csv`).

### 3. Panel SKU × mes (`construir_panel`)

- **Universo**: todos los códigos que aparecieron en algún mes.
- Se arma una fila por cada combinación (mes, SKU). Si el SKU no está en el Kárdex de ese mes → `SIN EXISTENCIA`.
- Se calculan `estado_colores` (la `Alerta antiguedad`) y `estado_meses` (la antigüedad en meses).
- Los registros con fecha de compra posterior quedan vacíos y **no** se usan para estimar.
- A cada SKU se le asigna su política (P0 / P1) más reciente, para que no cambie de grupo a mitad de la cadena.

### 4. Transiciones (`construir_transiciones`)

Para cada par de meses consecutivos (ene→feb, …, jun→jul) se pega el estado de cada SKU en el mes *t* con su estado en *t+1*. Una fila = un SKU moviéndose un mes.

### 5. Estimación de la matriz

- **`matriz_conteos`**: cuenta cuántos SKUs pasaron de cada estado *i* a cada estado *j* (`n_ij`).
- **`a_probabilidades`**: estimador de máxima verosimilitud

  $$\hat p_{ij} = \frac{n_{ij}}{\sum_k n_{ik}}$$

  Un estado sin observaciones se deja como fila identidad (se queda en sí mismo) para que la matriz siga siendo estocástica.
- **`matrices_por_grupo`**: una matriz **global** (todos los pares de meses juntos, supuesto de cadena homogénea) y una por **política** si tiene al menos `min_transiciones_grupo` transiciones.
- **No se estima una matriz por SKU**: con pocas transiciones por producto la estimación no es confiable. La probabilidad de cada SKU se toma de la fila de la matriz que corresponde a su estado actual.

### 6. Pronóstico (`pronostico_estados`)

Por Chapman–Kolmogorov, la matriz de *k* pasos es $P^k$. Para cada estado de origen y *k* = 1…6 se calcula la probabilidad de **estar** en ROJO y en SIN EXISTENCIA dentro de *k* meses.

### 7. Cadena absorbente (`absorcion`)

Responde: *desde cada estado, ¿qué tan probable es llegar a ROJO antes de salir del inventario, y en cuántos meses?*
ROJO y SIN EXISTENCIA se tratan como absorbentes; con $Q$ (transitorios → transitorios) y $R$ (transitorios → absorbentes):

$$N = (I - Q)^{-1}, \qquad B = N R, \qquad t = N\mathbf{1}$$

$B$ da las probabilidades de absorción y $t$ los meses esperados. Si $(I-Q)$ no es invertible, el resultado queda vacío en lugar de fallar.

### 8. Riesgo por SKU (`predicciones_sku`, `matriz_para`)

Para cada SKU presente en el **último mes**:
1. Se toma la matriz de su política (o la global si su política no tiene matriz propia).
2. Se calcula $P^k$ para *k* en `horizontes` y se lee la fila de su estado actual.
3. Se obtiene P(estar en ROJO en 1, 3 y 6 meses) con los dos modelos (`prob_rojo_km` con meses, `prob_rojo_km_colores` con colores).
4. **Valor en riesgo** = VALORIZACION × P(ROJO en *k* meses), usando el modelo de meses. Es una prioridad de revisión, no una pérdida contable.

La tabla sale ordenada de mayor a menor probabilidad a 3 meses.

### 9. Propiedades (`propiedades`)

Para cada matriz (modelo × política):
- **Clases de comunicación** y si son cerradas o transitorias (alcanzabilidad sobre el grafo de $P > 0$).
- **Irreducible** (una sola clase), **periodo** (mcd de los *k* con $(P^k)_{ii} > 0$), **aperiódica** y **ergódica** (irreducible y aperiódica).
- **Estados absorbentes** ($p_{ii} = 1$) y **casi absorbentes** ($p_{ii} \ge 0.9$).
- **Distribución estacionaria** $\pi$ resolviendo $\pi P = \pi$, $\sum \pi_i = 1$, y **tiempo medio de recurrencia** $m_i = 1/\pi_i$.
- **Segundo valor propio** $|\lambda_2|$ y meses aproximados para "olvidar" el estado inicial: $\ln(0.01)/\ln|\lambda_2|$.

### 10. Validación

- **`estabilidad`**: compara la fila de cada par de meses contra la fila global con la distancia de variación total $d_i = \tfrac12\sum_j |\hat p^{(t)}_{ij} - \hat p_{ij}|$ (0 = igual, 1 = completamente distinta). Valores bajos y parejos apoyan el supuesto de homogeneidad.
- **`backtest`**: estima con todos los pares de meses menos el último y predice el último.
  - Compara la distribución predicha por color contra la observada.
  - Calcula el **Brier score** de "el SKU estará en ROJO el mes siguiente" (menor es mejor) para ambos modelos y para la referencia **persistencia** ("el SKU se queda en su color"). Si el modelo no supera a la persistencia, no aporta.

### 11. Salidas (`data/processed/output/markov/`)

| Archivo | Una fila es… | Columnas |
|---|---|---|
| `transiciones.csv` | una celda de una matriz | `modelo, grupo, periodo, origen, destino, conteo, total_origen, probabilidad` (`periodo = TODOS` es la matriz global) |
| `pronostico_estados.csv` | un estado de origen a *k* meses | `modelo, grupo, origen, k, prob_rojo, prob_sin_existencia` |
| `absorcion.csv` | un estado transitorio | `modelo, grupo, origen, prob_llegar_rojo, prob_salir_antes, meses_esperados_hasta_absorcion` |
| `predicciones_sku.csv` | un SKU del último mes | `mes, CODIGO, DESCRIPTOR, POLITICA, Meses antiguedad, estado_meses, estado_colores, VALORIZACION, matriz_usada, prob_rojo_{1,3,6}m, prob_rojo_{1,3,6}m_colores, valor_en_riesgo_{1,3,6}m` |
| `estabilidad.csv` | un estado en un par de meses | `modelo, periodo, origen, n, distancia_vt` |
| `backtest.csv` | un color en el mes predicho | `modelo, periodo_predicho, estado, predicho, real` |
| `backtest_metricas.csv` | un modelo | `modelo, brier_rojo, n` |
| `propiedades.csv` | una matriz (modelo × política) | `irreducible, n_clases, clases, periodo, aperiodica, ergodica, estacionaria_unica, estados_absorbentes, casi_absorbentes_p_ii_mayor_90, segundo_valor_propio, meses_para_olvidar_estado_inicial_99` |
| `estacionaria.csv` | un estado | `modelo, grupo, estado, pi, tiempo_medio_recurrencia_meses` |
| `resumen.csv` | la corrida | `fecha_ejecucion, meses, n_meses, n_pares_de_meses, skus_universo, transiciones_usadas_colores, duplicados_eliminados, filas_fecha_posterior, excluir_fecha_posterior, matrices_por_politica, umbral_ambar, umbral_rojo` |

Al terminar imprime en la terminal la matriz de colores global, la tabla de absorción, el backtest, las propiedades y la distribución estacionaria.

### Limitaciones del modelo

- Histórico corto: pocas transiciones por SKU (por eso no hay matrices individuales).
- Supone una matriz constante en el tiempo (homogeneidad); se revisa con `estabilidad.csv`.
- SIN EXISTENCIA agrupa venta total, agotamiento temporal y bajas; la entrada de SKUs nuevos no se modela por separado.
- Los datos están enmascarados.

---

## Decisiones de diseño

| Decisión | Motivo |
|---|---|
| Python procesa, Power BI solo visualiza | Acordado con FEMSA: reglas auditables y versionables, sin lógica de negocio en DAX, portable a Databricks |
| Tolerancia de conciliación de 1 CLP | FEMSA indicó que no debe haber diferencia; 1 CLP absorbe solo el redondeo. La tolerancia relativa de 0.1 % del notebook sigue disponible en `CONFIG` |
| Saldo = débito − crédito | La columna "Movimiento del mes" no viene en todos los meses |
| Antigüedad contra PERIODO | Resultado reproducible: un mes da lo mismo sin importar el día en que se corra. Configurable con `--fecha-ref` |
| No inventar datos | Un insumo faltante se reporta (SIN RECETARIO) y todo dato manual queda registrado en `ejecuciones` |
| Lectura tolerante pero sin adivinar | Acepta variaciones de nombre de hoja; ante ambigüedad se detiene con un mensaje claro |
| Un CSV por mes y por tabla | Agregar un mes es correr el script; reprocesar no duplica; Power BI combina la carpeta |
| Tablas separadas por granularidad | Evita inflar sumas al relacionar el resumen del mes con el detalle por SKU |
| Markov con matriz global y por política, no por SKU | Pocas transiciones por SKU; la matriz agrupada usa la experiencia de todos los SKUs |
| Dos modelos de Markov (colores y meses) | Colores es el lenguaje del negocio; meses cumple la propiedad de Markov y es el que se usa para el riesgo por SKU |
| Duplicados en Markov: se conserva el más antiguo | Un SKU no puede estar en dos estados el mismo mes; ante la duda, se asume el peor caso |

## Problemas de datos manejados

- Hoja de la balanza con espacio al final del nombre (`'FCV '`) y hojas de caché del sistema.
- Columna "Movimiento del mes" vacía en algunos meses.
- Fila de total mezclada con el detalle del Kárdex.
- Columna de política de canje que cambia de nombre cada mes.
- Hoja del Kárdex renombrada entre versiones del dataset.
- Kárdex sin la hoja TD DETA (RECETARIO capturado a mano y registrado).
- Correcciones al notebook original: `estado_general` sobrescribía la alerta de costo y tenía condiciones cruzadas; valores tomados de filas fijas; duplicados marcados solo en la segunda aparición; tolerancia relativa demasiado amplia.

## Pendientes por validar con FEMSA

- Origen y valor del RECETARIO cuando el Kárdex no trae TD DETA.
- Fecha de referencia para medir la antigüedad (el Excel de ejemplo difiere en algunos meses).
- Rangos de antigüedad definitivos para P0 y P1.
- Umbral de materialidad para la conciliación.
- SKUs cuya fecha de compra cambia entre cortes.

## Solución de problemas

| Mensaje | Causa y solución |
|---|---|
| `command not found: python` | El entorno no está activo: `conda activate workspace` |
| `argument --tc: invalid float value` | El tipo de cambio no es un número (p. ej., quedó un texto de ejemplo) |
| `No such file or directory: .../Balanza/AAAAMM_Balanza.xlsx` | El archivo no existe o tiene otro nombre; renombrarlo o usar `--balanza RUTA` |
| `ninguna hoja tiene las columnas…` | El archivo cambió de estructura; revisar las hojas que lista el mensaje |
| La variación sale `SIN MES ANTERIOR` en varios meses | Los meses no se corrieron en orden o falló el mes previo; volver a correr en orden |
| La conciliación sale `SIN RECETARIO` | Falta la hoja TD DETA; correr el mes con `--recetario` |
| `Se necesitan al menos 2 meses` | Correr primero `Script-PowerBi.py` para al menos dos meses |
| No aparecen `propiedades.csv` ni `estacionaria.csv` | Se está usando una versión anterior de `markov_alertas.py` |
| `dvc pull` pide credenciales o da 403 | Falta el `.env` o no se corrió `./scripts/setup_dvc_remote.sh`; revisar que el token tenga acceso al repo de DAGsHub |
| `No se encontró la llave privada` | Falta `.age/key.txt` |
