#!/usr/bin/env bash
#
# encrypt_all.sh
#
# Cifra con `age` todos los datos del reto y los registra en DVC:
#   - data/raw/        Excel de Kárdex, Balanza y Consulta_TC
#   - data/processed/  CSV generados por src/Script-PowerBi.py y src/markov_alertas.py
#
# Los archivos en claro NUNCA se suben (están en .gitignore); solo los .age vía DVC.
#
# Uso (desde la raíz del repo):
#   ./scripts/encrypt_all.sh
#
# Nota: age cifra distinto cada vez, así que solo vuelve a correrlo cuando cambien los datos.
set -e

cd "$(dirname "$0")/.."

if ! command -v age &> /dev/null; then
  echo "ERROR: 'age' no está instalado (macOS: brew install age)."
  exit 1
fi
if [ ! -f ".age/recipients.txt" ]; then
  echo "ERROR: No se encontró .age/recipients.txt."
  exit 1
fi

ARCHIVOS=()
while IFS= read -r -d '' F; do
  age -R .age/recipients.txt -o "${F}.age" "$F"
  echo "  cifrado: ${F}.age"
  ARCHIVOS+=("${F}.age")
done < <(find data/raw data/processed -type f \( -name "*.xlsx" -o -name "*.csv" \) -print0)

if [ "${#ARCHIVOS[@]}" -eq 0 ]; then
  echo "No se encontraron .xlsx ni .csv en data/."
  exit 1
fi

echo ""
echo "Registrando ${#ARCHIVOS[@]} archivo(s) cifrado(s) en DVC..."
uv run dvc add "${ARCHIVOS[@]}"

echo ""
echo "Listo. Siguientes pasos:"
echo "  uv run dvc push"
echo "  git add data scripts src notebooks reports README.md .gitignore pyproject.toml uv.lock"
echo "  git status   # revisa que NO aparezca ningún .xlsx, .csv ni .age"
