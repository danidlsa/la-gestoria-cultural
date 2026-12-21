#!/bin/bash
# Programa que el equipo se despierte solo unos minutos antes de la corrida local, para poder dejarlo
# dormido (y sin cargar) cuando nadie lo usa. Necesita la contraseña del equipo:
#
#   sudo bash scripts/local/despertar.sh          # de hoy a 45 días
#   sudo bash scripts/local/despertar.sh 60       # de hoy a 60 días
#   sudo bash scripts/local/despertar.sh borrar   # deja de despertarlo
#
# Los días de semana se despierta a las 10:57 todos los días (la corrida es a las 11). Los fines de
# semana la corrida es a las 12, y pmset admite un solo horario fijo, así que esos días van uno por uno
# a las 11:57, hasta la fecha que se pida. Después de la corrida vuelve a dormirse solo.
# Para ver lo programado: pmset -g sched

set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "Hace falta sudo: sudo bash $0 ${1:-}"
  exit 1
fi

# Borra los despertares de fin de semana que programó este script (los demás, de macOS, no se tocan).
borrar_fines_de_semana() {
  pmset -g sched | grep -E "wake at .* by 'pmset'" | sed -E 's/.*wake at ([0-9/]+ [0-9:]+).*/\1/' |
    while read -r fecha hora; do
      pmset schedule cancel wake "$fecha $hora" 2> /dev/null || true
    done
}

if [ "${1:-}" = "borrar" ]; then
  pmset repeat cancel
  borrar_fines_de_semana
  echo "Listo: ya no se despierta solo."
  exit 0
fi

DIAS="${1:-45}"
pmset repeat wakeorpoweron MTWRF 10:57:00
borrar_fines_de_semana
for i in $(seq 0 "$DIAS"); do
  dia=$(date -v+"${i}"d '+%u')   # 6 es sábado, 7 domingo
  if [ "$dia" -ge 6 ]; then
    fecha=$(date -v+"${i}"d '+%m/%d/%Y')
    pmset schedule wake "$fecha 11:57:00"
  fi
done

echo "Listo: se despierta los días de semana a las 10:57 y los fines de semana a las 11:57,"
echo "hasta el $(date -v+"${DIAS}"d '+%d/%m/%Y'). Lo programado:"
pmset -g sched
