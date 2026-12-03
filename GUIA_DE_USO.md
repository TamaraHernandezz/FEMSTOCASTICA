# Guía de uso · Alertas de inventario (Kárdex vs. Balanza)

**FEMSA Salud · Auditoría Interna · Caso Inventarios Chile**
Equipo: Oscar Yael Baltazar Reyes, Tamara Hernández Romero, Jun Kee Lee Yang, Daniela Fernanda Velderrain Lamas
(Tecnológico de Monterrey · Optimización Estocástica MA2004B)

Esta guía explica, paso a paso, cómo usar la herramienta cada mes, qué produce y qué se puede ajustar.
No requiere saber programar: basta con copiar los archivos del mes, ejecutar un comando y actualizar Power BI.

---

## 1. ¿Qué hace la herramienta?

```
Kárdex del mes  ─┐
                 ├─►  Script-PowerBi.py  ─►  tablas (CSV)  ─►  Tablero Power BI
Balanza del mes ─┘          │
                            └─►  markov_alertas.py  ─►  pronóstico de antigüedad
```

1. **Concilia** el saldo de la cuenta de existencias (184) de la Balanza contra la suma del Kárdex (más el recetario).
2. **Calcula las alertas por SKU** que hoy se hacen en Excel: antigüedad (semáforo), stock, costo, conversión, duplicados y estado general.
3. **Compara contra el mes anterior** y alerta si el saldo varía más de 5 %.
4. **Registra la trazabilidad** de cada ejecución: qué archivos se usaron, cuándo y si los totales cuadraron.
5. **Pronostica** (cadena de Markov) qué productos tienen mayor probabilidad de llegar a alerta roja.

Todas las reglas viven en Python; el tablero de Power BI solo muestra los resultados.

---

## 2. Qué se necesita

| Requisito | Detalle |
|---|---|
| Python 3.10 o superior | [python.org/downloads](https://www.python.org/downloads/). En Windows, marcar **"Add Python to PATH"** al instalar |
| Librerías | `pandas`, `numpy`, `openpyxl` (se instalan en el paso 3) |
| Power BI Desktop | Para abrir el tablero (Windows) |
| Archivos del mes | Kárdex y Balanza en Excel, con el formato habitual |
| Tipo de cambio | MXN por cada peso chileno del mes (Banxico, serie SF57773), solo si se quieren montos en MXN |

---

## 3. Instalación (una sola vez)

Abrir una terminal (**PowerShell** en Windows o **Terminal** en macOS) dentro de la carpeta de la herramienta y ejecutar:

**Windows**
```powershell
py -m pip install pandas numpy openpyxl
```

**macOS**
```bash
python3 -m pip install pandas numpy openpyxl
```

> Para abrir una terminal en la carpeta: en el Explorador de Windows, escribir `powershell` en la barra de direcciones y presionar Enter.

---

## 4. Preparar los archivos del mes

Colocar los archivos en estas carpetas, **con estos nombres exactos** (AAAAMM = año y mes, por ejemplo `202608`):

```
data/
└── raw/
    ├── Kardex/   INV_Kardex_AAAAMM.xlsx
    └── Balanza/  AAAAMM_Balanza.xlsx
```

| Archivo | Hoja que se lee | Notas |
|---|---|---|
| Kárdex | `DETALLE KARDEX` | Si la hoja cambia de nombre, la herramienta la busca por sus columnas y avisa cuál usó |
| Kárdex | `TD DETA` | De aquí sale el **RECETARIO** del mes. Si no viene, ver paso 5.3 |
| Balanza | `FCV` | Se aceptan variaciones de espacios y mayúsculas |

**Revise los nombres antes de ejecutar.** Un error de captura (por ejemplo, `Blalanza`) hace que el archivo no se encuentre.

---

## 5. Ejecutar el proceso mensual

Desde la carpeta de la herramienta:

### 5.1 Un mes

**Windows**
```powershell
py src\Script-PowerBi.py --mes 202608 --tc 0.0187
```
**macOS**
```bash
python3 src/Script-PowerBi.py --mes 202608 --tc 0.0187
```

- `--mes`: el mes a procesar (AAAAMM).
- `--tc`: tipo de cambio del mes, en MXN por 1 CLP. Si se omite, todo se calcula en CLP y las columnas en MXN quedan vacías.

Al terminar, la terminal muestra un resumen: saldo de la cuenta, total del Kárdex, diferencia, estado de conciliación, variación contra el mes anterior y conteo de estados.

### 5.2 Varios meses

Se deben procesar **en orden cronológico**, porque la variación mensual compara contra el mes anterior.

**Windows (PowerShell)**
```powershell
$tc = @{202601=0.0201; 202602=0.01963; 202603=0.01926}
foreach ($m in ($tc.Keys | Sort-Object)) { py src\Script-PowerBi.py --mes $m --tc $tc[$m] }
```

### 5.3 Si el Kárdex no trae la hoja TD DETA

La herramienta no inventa el dato: marca el mes como **SIN RECETARIO** y lo avisa. Para capturarlo manualmente, se vuelve a ejecutar ese mes indicando el monto en CLP:

```powershell
py src\Script-PowerBi.py --mes 202608 --tc 0.0187 --recetario 500000000
```

El uso de un valor manual queda registrado en la tabla de trazabilidad (`fuente_recetario`).

### 5.4 Actualizar el pronóstico (Markov)

Después de procesar el mes (se requieren al menos dos meses procesados):

```powershell
py src\markov_alertas.py
```

---

## 6. Ver los resultados en Power BI

**La primera vez**
1. Abrir `reports/Tablero_Inventarios_FEMSA.pbit`.
2. Power BI pedirá el parámetro **RutaBase**: escribir la ruta completa de la carpeta `data\processed\output`, **sin comillas**. Ejemplo: `C:\Auditoria\FEMSTOCASTICA\data\processed\output`
3. Presionar **Cargar**. Guardar el archivo como `.pbix` para uso interno.

**Cada mes**
Ejecutar el proceso (paso 5) y en Power BI presionar **Inicio → Actualizar**.

> El archivo `.pbix` guarda una copia de los datos. No lo comparta fuera del área.

**Páginas del tablero**

| Página | Qué muestra |
|---|---|
| Resumen | Saldo de la cuenta contra el Kárdex, diferencia, estado de conciliación, variación mensual y SKUs únicos |
| Antigüedad | Semáforo VERDE / ÁMBAR / ROJO, separado por política de canje (P0 sin canje, P1 con canje) |
| Estado general | Distribución OK / MONITOREAR / REVISAR y detalle por SKU |
| Calidad de datos | Problemas encontrados en los archivos y trazabilidad de cada ejecución |
| Markov | Probabilidades de cambio de alerta, pronóstico a k meses y SKUs con mayor valor en riesgo |

El botón **CLP / MXN** cambia la moneda de los montos.

---

## 7. Cómo leer las alertas

| Alerta | Valores | Significado |
|---|---|---|
| **Conciliación** | CONCILIADO / DIFERENCIA / SIN RECETARIO | Si Kárdex + recetario cuadra con la cuenta 184 dentro de la tolerancia |
| **Variación mensual** | OK / VARIACIÓN > UMBRAL / SIN MES ANTERIOR | Si el saldo cambió más del umbral contra el mes anterior |
| **Antigüedad** | VERDE / ÁMBAR / ROJO / SIN FECHA | Meses desde la última compra: ÁMBAR > 6, ROJO > 12 |
| **Stock** | OK / CERO / NEGATIVO / DATOS INCOMPLETOS | Existencias inválidas o faltantes |
| **Costo** | OK / INVALIDO / DATOS INCOMPLETOS | Costo cero, negativo o faltante |
| **Conversión** | OK / REVISAR / INVÁLIDA | Unidad de conversión distinta de 1 o inválida |
| **Duplicado** | OK / DUPLICADO | El mismo código aparece más de una vez |
| **Estado general** | OK / MONITOREAR / REVISAR | Misma fórmula del Excel de Auditoría: REVISAR si está en ROJO o tiene alguna alerta de datos; MONITOREAR si está en ÁMBAR |

**Valor en riesgo (Markov):** valorización del SKU × probabilidad de estar en ROJO en 3 meses. Es una **prioridad de revisión**, no una pérdida contable.

---

## 8. Qué se puede modificar

Todos los parámetros de negocio están en un solo bloque, `CONFIG`, al inicio de cada script. Se abren con cualquier editor de texto (Bloc de notas, VS Code). **No es necesario modificar nada más.**

### `src/Script-PowerBi.py`

| Parámetro | Valor actual | Para qué sirve |
|---|---|---|
| `cuenta_gl` | `"CTA_000184"` | Cuenta de existencias que se concilia |
| `conciliacion_tolerancia_tipo` | `"absoluta"` | `"absoluta"` (en CLP) o `"relativa"` (fracción del saldo) |
| `conciliacion_tolerancia` | `1.0` | Diferencia permitida. Con `absoluta`, 1 CLP (absorbe el redondeo). Con `relativa`, `0.001` = 0.1 % del saldo |
| `umbral_variacion` | `0.05` | Variación mensual que dispara la alerta (0.05 = 5 %) |
| `rangos_antiguedad` | `(6, 12)` para P0 y P1 | Meses para ÁMBAR y para ROJO, por política de canje |
| `tolerancia_dif_valorizacion` | `1.0` | Diferencia máxima entre valorización y stock × costo |
| `recetarios_manuales` | `{}` | Recetarios capturados a mano, por ejemplo `{"2026-08": 500000000}` |
| `patron_kardex`, `patron_balanza` | `data/raw/...` | Nombres de archivo esperados |
| `hoja_kardex`, `hoja_td`, `hoja_balanza` | `DETALLE KARDEX`, `TD DETA`, `FCV` | Hojas que se leen |

**Ejemplo:** para que la alerta de variación salte con 3 % en lugar de 5 %, cambiar
`"umbral_variacion": 0.05,` por `"umbral_variacion": 0.03,` y volver a ejecutar los meses en orden.

### `src/markov_alertas.py`

| Parámetro | Valor actual | Para qué sirve |
|---|---|---|
| `umbral_ambar`, `umbral_rojo` | `6`, `12` | Deben coincidir con los rangos de antigüedad del pipeline |
| `horizontes` | `[1, 3, 6]` | Meses a los que se pronostica el riesgo por SKU |
| `min_transiciones_grupo` | `500` | Mínimo de datos para estimar una matriz propia por política |

### Opciones de ejecución (sin tocar el código)

| Opción | Uso |
|---|---|
| `--kardex RUTA --balanza RUTA` | Usar archivos con otro nombre o en otra carpeta |
| `--fecha-ref AAAA-MM-DD` | Medir la antigüedad contra otra fecha (por defecto, el periodo del Kárdex) |
| `--validar` | Comparar las alertas contra las columnas que ya trae el Excel de Auditoría |
| `--salida RUTA` | Guardar los resultados en otra carpeta |

---

## 9. Rutina mensual (lista de verificación)

- [ ] Copiar el Kárdex y la Balanza del mes a `data/raw/` con los nombres correctos.
- [ ] Consultar el tipo de cambio MXN/CLP del mes.
- [ ] Ejecutar `Script-PowerBi.py` para el mes.
- [ ] Revisar el resumen en la terminal y cualquier línea `[aviso]`.
- [ ] Ejecutar `markov_alertas.py`.
- [ ] En Power BI: **Actualizar**.
- [ ] Revisar la página Resumen (conciliación y variación) y la de Calidad de datos.

---

## 10. Problemas comunes

| Mensaje | Qué hacer |
|---|---|
| `'py' no se reconoce` / `command not found: python` | Python no está instalado o no está en el PATH. Reinstalar marcando "Add Python to PATH" |
| `No module named 'pandas'` / `'openpyxl'` | Repetir el paso 3 |
| `No such file or directory: ...Balanza...` | El archivo no está en la carpeta o el nombre no coincide. Revisar el nombre o usar `--balanza RUTA` |
| `ninguna hoja tiene las columnas...` | El archivo cambió de estructura. El mensaje indica qué hojas trae |
| La conciliación dice `SIN RECETARIO` | El Kárdex no trae la hoja TD DETA. Ver paso 5.3 |
| La variación dice `SIN MES ANTERIOR` en varios meses | Los meses no se procesaron en orden. Volver a ejecutarlos en orden |
| Power BI: caracteres no válidos en la ruta | La ruta de `RutaBase` tiene comillas o espacios. Escribirla limpia |
| Power BI: no encuentra una columna | Los resultados se generaron con una versión anterior del script. Volver a ejecutar el proceso |
| Los montos en MXN salen vacíos | El mes se ejecutó sin `--tc` |

---

## 11. Supuestos por validar con Auditoría

- **Tolerancia de conciliación:** 1 CLP, por la indicación de que no debe haber diferencia. Ajustable en `CONFIG`.
- **Recetario:** cuando el Kárdex no trae TD DETA, el valor se captura manualmente y queda registrado.
- **Fecha de referencia de la antigüedad:** se mide contra el periodo del Kárdex para que el resultado sea reproducible.
- **Rangos de antigüedad por política (P0 / P1):** hoy son iguales; ajustables en `CONFIG`.
- **Duplicados en el modelo de Markov:** se toma el registro de mayor antigüedad (criterio conservador); en el tablero se reportan todos.
