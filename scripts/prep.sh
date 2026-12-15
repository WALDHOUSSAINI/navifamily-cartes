#!/usr/bin/env bash
# Prépare les données d'une zone : OSM (Geofabrik) + relief (Copernicus DEM 30 m)
# Usage : prep.sh NOM OUEST SUD EST NORD   (degrés décimaux)
set -euo pipefail
NOM=$1; W=$2; S=$3; E=$4; N=$5
HERE=$(cd "$(dirname "$0")" && pwd)
OUT=${OUT:-work/$NOM}
mkdir -p "$OUT" cache/dem
PY=${PY:-python3}

# ---------- 1. OSM ----------
PBF=${PBF:-cache/morocco-latest.osm.pbf}
if [ ! -s "$PBF" ]; then
  echo "== Téléchargement OSM Maroc"
  get() { curl -sSfL --retry 4 --retry-delay 30 --retry-all-errors --connect-timeout 30 -o "$1" "$2"; }
  get "$PBF" https://download.geofabrik.de/africa/morocco-latest.osm.pbf \
   || get "$PBF" https://download.openstreetmap.fr/extracts/africa/morocco-latest.osm.pbf \
   || { echo "OSM indisponible"; exit 7; }
fi
echo "== Découpe OSM $W,$S,$E,$N"
osmium extract -s smart -b "$W,$S,$E,$N" --overwrite -o "$OUT/zone.osm.pbf" "$PBF"

G="$OUT/zone.gpkg"; rm -f "$G"
OPT=(-dialect SQLite -oo CONFIG_FILE="$HERE/osmconf.ini" -t_srs EPSG:3857 -lco SPATIAL_INDEX=YES)
LBL="COALESCE(NULLIF(name_fr,''),NULLIF(name_en,''),name) AS label, geometry"
ogr2ogr -f GPKG "$G" "$OUT/zone.osm.pbf" "${OPT[@]}" -nln roads  -sql "SELECT $LBL, highway, tracktype, surface, ref, railway FROM lines WHERE highway IS NOT NULL OR railway='rail'"
ogr2ogr -update "$G" "$OUT/zone.osm.pbf" "${OPT[@]}" -nln wlines -sql "SELECT $LBL, waterway, intermittent FROM lines WHERE waterway IS NOT NULL"
ogr2ogr -update "$G" "$OUT/zone.osm.pbf" "${OPT[@]}" -nln areas  -sql "SELECT $LBL, CASE WHEN natural='sand' THEN 'sable' WHEN natural IN ('bare_rock','scree') THEN 'roche' WHEN natural IN ('water','wetland') OR landuse IN ('reservoir','basin') OR water IS NOT NULL THEN 'eau' WHEN landuse IN ('farmland','orchard') THEN 'culture' WHEN landuse='residential' THEN 'bati' ELSE 'autre' END AS kind, intermittent FROM multipolygons WHERE natural IN ('water','sand','bare_rock','scree','wetland') OR landuse IN ('reservoir','basin','farmland','orchard','residential') OR water IS NOT NULL"
ogr2ogr -update "$G" "$OUT/zone.osm.pbf" "${OPT[@]}" -nln places -sql "SELECT $LBL, place FROM points WHERE place IN ('city','town','village','hamlet','locality','isolated_dwelling','suburb')"
ogr2ogr -update "$G" "$OUT/zone.osm.pbf" "${OPT[@]}" -nln peaks  -sql "SELECT $LBL, natural, ele FROM points WHERE natural IN ('peak','volcano','saddle')"
ogr2ogr -update "$G" "$OUT/zone.osm.pbf" "${OPT[@]}" -nln borders -sql "SELECT boundary, admin_level, geometry FROM multipolygons WHERE boundary='administrative' AND admin_level='2'" -nlt MULTIPOLYGON || true

# v5.4 : repères pour les croquis du roadbook (arbres, puits, sources, mosquées, roches, stations…)
ogr2ogr -update "$G" "$OUT/zone.osm.pbf" "${OPT[@]}" -nln reperes -sql "SELECT natural, man_made, amenity, genus, leaf_type, geometry FROM points WHERE natural IN ('tree','spring','rock','stone') OR man_made IN ('water_well','water_tap','water_tower') OR amenity IN ('place_of_worship','drinking_water','fuel')" || true

# v5.8 : zones pour le roadbook (forêts, zones humides, palmeraies / oasis, sable, villages)
ogr2ogr -update "$G" "$OUT/zone.osm.pbf" "${OPT[@]}" -nln zones -nlt MULTIPOLYGON -sql "SELECT CASE WHEN natural='beach' OR natural='shoal' OR (natural='wetland' AND wetland IN ('tidalflat','saltern')) THEN 'plage' WHEN (landuse IN ('orchard','plantation','farmland') AND trees LIKE '%palm%') OR (natural='wood' AND leaf_type='palmate') THEN 'palmeraie' WHEN landuse='forest' OR natural='wood' THEN 'foret' WHEN natural='wetland' THEN 'humide' WHEN natural IN ('sand','dune') THEN 'sable' WHEN natural='scrub' THEN 'brousse' WHEN natural IN ('grassland','heath') OR landuse IN ('meadow','grass') THEN 'herbe' WHEN landuse='residential' OR place IN ('village','hamlet','town','city','neighbourhood') THEN 'village' ELSE NULL END AS kind, geometry FROM multipolygons WHERE landuse IN ('forest','residential','orchard','plantation','farmland','meadow','grass') OR natural IN ('wood','wetland','sand','dune','beach','shoal','scrub','grassland','heath') OR place IN ('village','hamlet','town','city','neighbourhood')" || true

# points en GeoJSON (le greffon OGR de Mapnik ne dessine pas les points GPKG)
for L in places peaks; do rm -f "$OUT/$L.geojson"; ogr2ogr -f GeoJSON "$OUT/$L.geojson" "$G" $L; done

# ---------- 2. Relief ----------
echo "== Relief Copernicus GLO-30"
TILES=()
fl() { echo "$1" | awk '{x=$1; i=int(x); if (x<0 && x!=i) i=i-1; print i}'; }
for lat in $(seq $(fl "$S") $(fl "$N")); do
  for lon in $(seq $(fl "$W") $(fl "$E")); do
    if [ "$lat" -ge 0 ]; then LA=$(printf 'N%02d' "$lat"); else LA=$(printf 'S%02d' $((-lat))); fi
    if [ "$lon" -ge 0 ]; then LO=$(printf 'E%03d' "$lon"); else LO=$(printf 'W%03d' $((-lon))); fi
    if [ "${DEM90:-0}" = 1 ]; then NM="Copernicus_DSM_COG_30_${LA}_00_${LO}_00_DEM"; BK=copernicus-dem-90m; else NM="Copernicus_DSM_COG_10_${LA}_00_${LO}_00_DEM"; BK=copernicus-dem-30m; fi
    F="cache/dem/$NM.tif"
    if [ ! -s "$F" ]; then
      curl -sSfL --retry 5 --retry-delay 20 --connect-timeout 30 -o "$F" "https://$BK.s3.amazonaws.com/$NM/$NM.tif" || { rm -f "$F"; echo "  (pas de dalle $NM : mer ?)"; continue; }
    fi
    TILES+=("$F")
  done
done
gdalbuildvrt -q "$OUT/dem.vrt" "${TILES[@]}"
# emprise en 3857 avec marge
read X0 Y0 X1 Y1 < <(echo "$W $S $E $N" | awk '{pi=3.14159265358979;R=6378137;
  m=0.02; x0=($1-m)*pi/180*R; x1=($3+m)*pi/180*R;
  y0=R*log(sin(pi/4+($2-m)*pi/360)/cos(pi/4+($2-m)*pi/360)); y1=R*log(sin(pi/4+($4+m)*pi/360)/cos(pi/4+($4+m)*pi/360));
  printf "%.0f %.0f %.0f %.0f\n",x0,y0,x1,y1}')
RES=${DEMRES:-25}
gdalwarp -q -overwrite -t_srs EPSG:3857 -te $X0 $Y0 $X1 $Y1 -tr $RES $RES -r cubic -dstnodata -9999 -co COMPRESS=DEFLATE -co TILED=YES "$OUT/dem.vrt" "$OUT/dem.tif"
gdaldem hillshade -q "$OUT/dem.tif" "$OUT/hs.tif" -multidirectional -z ${RELIEF_Z:-1.6} -compute_edges -co COMPRESS=DEFLATE -co TILED=YES
for V in ${VARIANTES:-doux}; do
  P="$HERE/palette_$V.txt"
  gdaldem color-relief -q "$OUT/dem.tif" "$P" "$OUT/color_$V.tif" -co COMPRESS=DEFLATE -co TILED=YES
  $PY "$HERE/blend.py" "$OUT/color_$V.tif" "$OUT/hs.tif" "$OUT/base_$V.tif"
  gdaladdo -q -r average "$OUT/base_$V.tif" 2 4 8 16 32
done
echo "== Zone $NOM prête dans $OUT"
