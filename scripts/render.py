"""NaviFamily - rendu des tuiles raster (MBTiles WebP) + images d'aperçu.

Usage :
  render.py tiles   DOSSIER_ZONE VARIANTE ZMIN ZMAX SORTIE.mbtiles  OUEST SUD EST NORD
  render.py preview DOSSIER_ZONE VARIANTE ZOOM LAT LON SORTIE.png [LARGEUR HAUTEUR] [trace.geojson]
"""
import io
import math
import os
import sqlite3
import sys

import mapnik
from PIL import Image

mapnik.register_fonts('/usr/share/fonts/')
TS = int(os.environ.get('TILE', '512'))       # taille des tuiles en pixels
SF = TS / 256.0                                # facteur d'échelle (512 => écran HD)
R = 6378137.0
ORIG = math.pi * R
MERC = '+proj=merc +a=6378137 +b=6378137 +lat_ts=0 +lon_0=0 +x_0=0 +y_0=0 +k=1 +units=m +nadgrids=@null +wktext +no_defs'
LL = '+proj=longlat +datum=WGS84 +no_defs'


def denom(z):
    return 559082264.028 / (2 ** z)


def zr(zmin=None, zmax=None):
    """Bornes d'échelle Mapnik pour une règle visible de zmin à zmax (convention tuiles 256)."""
    s = ''
    if zmin is not None:
        s += '<MaxScaleDenominator>%d</MaxScaleDenominator>' % (denom(zmin) * 1.3)
    if zmax is not None:
        s += '<MinScaleDenominator>%d</MinScaleDenominator>' % (denom(zmax + 1) * 1.3)
    return s


FONT = '''<FontSet name="gras"><Font face-name="DejaVu Sans Bold"/><Font face-name="Noto Sans Arabic Bold"/><Font face-name="Noto Sans Tifinagh Regular"/></FontSet>
<FontSet name="normal"><Font face-name="DejaVu Sans Book"/><Font face-name="Noto Sans Arabic Regular"/><Font face-name="Noto Sans Tifinagh Regular"/></FontSet>
<FontSet name="italique"><Font face-name="DejaVu Sans Oblique"/><Font face-name="Noto Sans Arabic Regular"/><Font face-name="Noto Sans Tifinagh Regular"/></FontSet>'''


def gj(path):
    return ('<Datasource><Parameter name="type">geojson</Parameter><Parameter name="file">%s</Parameter></Datasource>' % path)


def ogr(gpkg, layer):
    return ('<Datasource><Parameter name="type">ogr</Parameter><Parameter name="file">%s</Parameter>'
            '<Parameter name="layer">%s</Parameter></Datasource>' % (gpkg, layer))


RZ = int(os.environ.get('ROUTES_ZMAX', '11'))   # v5.4 : au-delà, routes / pistes / oueds dessinés en vecteur par l'appli (traits fins)


def style_xml(zone, variante, trace=None):
    g = os.path.abspath(os.path.join(zone, 'zone.gpkg'))
    base = os.path.abspath(os.path.join(zone, 'base_%s.tif' % variante))
    L = []   # (nom_style, xml_style, xml_datasource)

    # --- fond relief ---
    L.append(('relief', '<Rule><RasterSymbolizer scaling="bilinear"/></Rule>',
              '<Datasource><Parameter name="type">gdal</Parameter><Parameter name="file">%s</Parameter></Datasource>' % base))

    # --- surfaces ---
    L.append(('surfaces', '''
<Rule><Filter>[kind]='sable'</Filter>%s<PolygonSymbolizer fill="#f3d79c" fill-opacity="0.45"/></Rule>
<Rule><Filter>[kind]='eau' and not ([intermittent]='yes')</Filter>%s<PolygonSymbolizer fill="#8fbcd6"/><LineSymbolizer stroke="#5f93b3" stroke-width="0.6"/></Rule>
<Rule><Filter>[kind]='eau' and [intermittent]='yes'</Filter>%s<PolygonSymbolizer fill="#8fbcd6" fill-opacity="0.35"/><LineSymbolizer stroke="#5f93b3" stroke-width="0.6" stroke-dasharray="4,3"/></Rule>
<Rule><Filter>[kind]='culture'</Filter>%s<PolygonSymbolizer fill="#9fbf86" fill-opacity="0.35"/></Rule>
<Rule><Filter>[kind]='bati'</Filter>%s<PolygonSymbolizer fill="#b9b2aa" fill-opacity="0.45"/></Rule>
''' % (zr(9), zr(8), zr(8), zr(11), zr(11)), ogr(g, 'areas')))

    # --- oueds / rivières ---
    L.append(('eau', '''
<Rule><Filter>[waterway]='river' and not ([intermittent]='yes')</Filter>%s<LineSymbolizer stroke="#4f86ad" stroke-width="1.6"/></Rule>
<Rule><Filter>[waterway]='river' and [intermittent]='yes'</Filter>%s<LineSymbolizer stroke="#6f9dbd" stroke-width="1.3" stroke-dasharray="6,3"/></Rule>
<Rule><Filter>[waterway]='stream' or [waterway]='wadi' or [waterway]='canal' or [waterway]='ditch'</Filter>%s<LineSymbolizer stroke="#7fa8c6" stroke-width="0.8" stroke-dasharray="4,3"/></Rule>
''' % (zr(9, RZ), zr(9, RZ), zr(12, RZ)), ogr(g, 'wlines')))

    # --- frontière ---
    L.append(('frontiere', '<Rule>%s<LineSymbolizer stroke="#7a4f7a" stroke-width="1.4" stroke-dasharray="8,4,2,4" stroke-opacity="0.7"/></Rule>' % zr(5),
              ogr(g, 'borders')))

    # --- routes et pistes ---
    maj = "[highway]='motorway' or [highway]='trunk' or [highway]='primary' or [highway]='motorway_link' or [highway]='trunk_link' or [highway]='primary_link'"
    sec = "[highway]='secondary' or [highway]='tertiary' or [highway]='secondary_link' or [highway]='tertiary_link'"
    loc = "[highway]='unclassified' or [highway]='residential' or [highway]='service' or [highway]='living_street' or [highway]='road'"
    L.append(('routes_bord', '''
<Rule><Filter>%s</Filter>%s<LineSymbolizer stroke="#ffffff" stroke-width="6.4" stroke-linecap="round" stroke-linejoin="round"/></Rule>
<Rule><Filter>%s</Filter>%s<LineSymbolizer stroke="#ffffff" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/></Rule>
''' % (maj, zr(8, RZ), sec, zr(10, RZ)), ogr(g, 'roads')))
    L.append(('routes', '''
<Rule><Filter>[highway]='track'</Filter>%s<LineSymbolizer stroke="#ffffff" stroke-width="3.4" stroke-opacity="0.75" stroke-linecap="round"/><LineSymbolizer stroke="#5a3a1e" stroke-width="1.9" stroke-dasharray="6,3" stroke-linecap="butt"/></Rule>
<Rule><Filter>[highway]='path' or [highway]='footway' or [highway]='bridleway' or [highway]='cycleway'</Filter>%s<LineSymbolizer stroke="#5a3a1e" stroke-width="1.2" stroke-dasharray="1.5,2.5"/></Rule>
<Rule><Filter>%s</Filter>%s<LineSymbolizer stroke="#ffffff" stroke-width="3.6" stroke-linecap="round"/><LineSymbolizer stroke="#5c5c5c" stroke-width="2" stroke-linecap="round"/></Rule>
<Rule><Filter>%s</Filter>%s<LineSymbolizer stroke="#3a3a3a" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/></Rule>
<Rule><Filter>%s</Filter>%s<LineSymbolizer stroke="#1c1c1c" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/></Rule>
<Rule><Filter>[railway]='rail'</Filter>%s<LineSymbolizer stroke="#444444" stroke-width="1.6"/><LineSymbolizer stroke="#ffffff" stroke-width="0.9" stroke-dasharray="5,5"/></Rule>
''' % (zr(11, RZ), zr(13, RZ), loc, zr(12, RZ), sec, zr(10, RZ), maj, zr(8, RZ), zr(11, RZ)), ogr(g, 'roads')))

    # --- trace exemple (aperçu seulement) ---
    if trace:
        L.append(('trace', '<Rule><LineSymbolizer stroke="#ffffff" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/>'
                           '<LineSymbolizer stroke="#ff6a00" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"/></Rule>',
                  '<Datasource><Parameter name="type">geojson</Parameter><Parameter name="file">%s</Parameter></Datasource>' % os.path.abspath(trace)))

    NOL = os.environ.get('NOLABELS') == '1'   # v4.2 : noms affichés par l'appli (taille réglable)
    # --- sommets ---
    L.append(('sommets', '''
<Rule><Filter>[natural]='peak' or [natural]='volcano'</Filter>%s
<TextSymbolizer fontset-name="italique" size="11" fill="#4a3424" halo-fill="rgba(255,255,255,0.85)" halo-radius="1.6" dy="-8" placement-type="simple" placements="N,S,E,W">'▲ ' + [label] + ' ' + [ele]</TextSymbolizer></Rule>
''' % zr(12), gj(os.path.join(os.path.dirname(g), 'peaks.geojson')))) if not NOL else None

    # --- localités ---
    def place(f, size, z, font='gras', col='#111111', tr='none'):
        return ('<Rule><Filter>%s</Filter>%s<TextSymbolizer fontset-name="%s" size="%s" fill="%s" halo-fill="rgba(255,255,255,0.92)" '
                'halo-radius="2.2" wrap-width="90" text-transform="%s" minimum-padding="6">[label]</TextSymbolizer></Rule>') % (f, zr(z), font, size, col, tr)
    L.append(('localites', ''.join([
        place("[place]='city'", 19, 5, tr='uppercase'),
        place("[place]='town'", 16, 7),
        place("[place]='village' or [place]='suburb'", 14, 10),
        place("[place]='hamlet'", 12.5, 12, font='normal', col='#222222'),
        place("[place]='locality' or [place]='isolated_dwelling'", 11.5, 13, font='italique', col='#3b2b1e'),
    ]), gj(os.path.join(os.path.dirname(g), 'places.geojson')))) if not NOL else None

    # --- noms de routes ---
    L.append(('noms_routes', '''
<Rule><Filter>[ref].match('^[A-Z]{1,3} ?[0-9]{1,4}$') and ([highway]='trunk' or [highway]='primary' or [highway]='secondary' or [highway]='motorway')</Filter>%s
<ShieldSymbolizer fontset-name="gras" size="9.5" fill="#ffffff" placement="line" spacing="400" minimum-distance="120" file="%s" unlock-image="true">[ref]</ShieldSymbolizer></Rule>
''' % (zr(10, RZ), SHIELD), ogr(g, 'roads')))

    L = [x for x in L if x]
    styles = ''.join('<Style name="%s">%s</Style>' % (n, s) for n, s, _ in L)
    layers = ''.join('<Layer name="%s" srs="%s"><StyleName>%s</StyleName>%s</Layer>' % (n, LL if n == 'trace' else MERC, n, d) for n, _, d in L)
    return ('<?xml version="1.0" encoding="utf-8"?><Map srs="' + MERC + '" background-color="#ece8de" buffer-size="160">'
            + FONT + styles + layers + '</Map>')


SHIELD = '/tmp/nf_shield.png'


def make_shield():
    from PIL import ImageDraw
    im = Image.new('RGBA', (52, 18), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, 51, 17), radius=4, fill=(60, 60, 60, 255), outline=(255, 255, 255, 255), width=2)
    im.save(SHIELD)


def merc(lon, lat):
    x = lon * ORIG / 180.0
    y = math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)) * R
    return x, y


def tile_range(z, w, s, e, n):
    def tx(lon):
        return int((lon + 180) / 360 * 2 ** z)

    def ty(lat):
        la = math.radians(lat)
        return int((1 - math.log(math.tan(la) + 1 / math.cos(la)) / math.pi) / 2 * 2 ** z)
    return tx(w), ty(n), tx(e), ty(s)


def tile_bounds(z, x, y):
    size = 2 * ORIG / 2 ** z
    x0 = -ORIG + x * size
    y1 = ORIG - y * size
    return x0, y1 - size, x0 + size, y1


def build_map(zone, variante, w, h, trace=None):
    make_shield()
    m = mapnik.Map(w, h)
    mapnik.load_map_from_string(m, style_xml(zone, variante, trace))
    return m


_M = None


def _init(zone, variante):
    global _M
    _M = build_map(zone, variante, TS, TS)


def _meta(job):
    z, mx, my, k, x1, y1 = job
    m = _M
    m.resize(TS * k, TS * k)
    a = tile_bounds(z, mx, my + k - 1)
    b = tile_bounds(z, mx + k - 1, my)
    m.zoom_to_box(mapnik.Box2d(a[0], a[1], b[2], b[3]))
    im = mapnik.Image(TS * k, TS * k)
    mapnik.render(m, im, SF)
    big = Image.open(io.BytesIO(im.tostring('png32'))).convert('RGB')
    rows = []
    for i in range(k):
        for j in range(k):
            tx, ty = mx + i, my + j
            if tx > x1 or ty > y1:
                continue
            t = big.crop((i * TS, j * TS, (i + 1) * TS, (j + 1) * TS))
            buf = io.BytesIO()
            t.save(buf, 'WEBP', quality=int(os.environ.get('WEBPQ', '78')), method=4)
            rows.append((z, tx, (2 ** z - 1) - ty, buf.getvalue()))
    return rows


def cmd_tiles(zone, variante, zmin, zmax, out, w, s, e, n):
    zmin, zmax = int(zmin), int(zmax)
    w, s, e, n = map(float, (w, s, e, n))
    if os.path.exists(out):
        os.remove(out)
    db = sqlite3.connect(out)
    db.executescript('''CREATE TABLE metadata (name text, value text);
        CREATE TABLE tiles (zoom_level integer, tile_column integer, tile_row integer, tile_data blob);
        CREATE UNIQUE INDEX tile_index on tiles (zoom_level, tile_column, tile_row);''')
    meta = dict(name='NaviFamily ' + os.path.basename(out), format='webp', type='baselayer', version='1',
                minzoom=str(zmin), maxzoom=str(zmax), bounds='%s,%s,%s,%s' % (w, s, e, n),
                center='%s,%s,%d' % ((w + e) / 2, (s + n) / 2, zmin + 2), tilesize=str(TS),
                attribution='© OpenStreetMap contributors (ODbL) · relief Copernicus DEM GLO-30 © DLR/ESA',
                description='NaviFamily - style %s' % variante)
    db.executemany('INSERT INTO metadata VALUES (?,?)', meta.items())
    M = 8
    jobs_all = []
    for z in range(zmin, zmax + 1):
        x0, y0, x1, y1 = tile_range(z, w, s, e, n)
        k = max(1, min(M, x1 - x0 + 1, y1 - y0 + 1, 2 ** z))
        jobs_all.append((z, [(z, mx, my, k, x1, y1) for mx in range(x0, x1 + 1, k) for my in range(y0, y1 + 1, k)]))
    import multiprocessing as mp
    total = 0
    with mp.Pool(int(os.environ.get('CPU', str(os.cpu_count() or 2))), initializer=_init, initargs=(zone, variante)) as pool:
        for z, jobs in jobs_all:
            for rows in pool.imap_unordered(_meta, jobs, chunksize=1):
                db.executemany('INSERT OR REPLACE INTO tiles VALUES (?,?,?,?)', rows)
                total += len(rows)
            db.commit()
            print('  z%d ok (%d tuiles au total)' % (z, total), flush=True)
    add_noms(db, zone, w, s, e, n)
    if os.environ.get('VOIES', '1') == '1':   # v5.4 : voies en vecteur + repères
        import voies
        voies.depuis_gpkg(db, os.path.abspath(os.path.join(zone, 'zone.gpkg')), w, s, e, n)
    db.execute('VACUUM')
    db.close()
    print('MBTiles: %s  %.1f Mo  %d tuiles' % (out, os.path.getsize(out) / 1e6, total))


NOMS_Z = {'city': 5, 'town': 7, 'village': 10, 'suburb': 11, 'hamlet': 12, 'locality': 13, 'isolated_dwelling': 14, 'peak': 11, 'volcano': 11}


def add_noms(db, zone, w, s, e, n):
    """v4.2 : noms de lieux et sommets dans le MBTiles (table noms), dessinés par l'appli à la taille choisie."""
    import json as _j
    db.executescript('CREATE TABLE IF NOT EXISTS noms (lat real, lon real, k text, z integer, nom text, ele text); DELETE FROM noms;')
    rows = []
    for f, key in (('places.geojson', 'place'), ('peaks.geojson', 'natural')):
        try:
            gj_ = _j.load(open(os.path.join(zone, f)))
        except Exception:
            continue
        for ft in gj_.get('features', []):
            pr, gm = ft.get('properties') or {}, ft.get('geometry') or {}
            nom = (pr.get('label') or '').strip()
            if not nom or gm.get('type') != 'Point':
                continue
            x, y = gm['coordinates'][:2]
            lon = x * 180.0 / ORIG
            lat = math.degrees(2 * math.atan(math.exp(y / R)) - math.pi / 2)
            if not (w <= lon <= e and s <= lat <= n):
                continue
            k = pr.get(key) or ''
            rows.append((lat, lon, k, NOMS_Z.get(k, 14), nom, str(pr.get('ele') or '')))
    db.executemany('INSERT INTO noms VALUES (?,?,?,?,?,?)', rows)
    db.execute('CREATE INDEX IF NOT EXISTS noms_i ON noms (lat, lon)')
    db.commit()
    print('  noms : %d' % len(rows))


def cmd_preview(zone, variante, z, lat, lon, out, W=1080, H=1500, trace=None):
    z = float(z)
    W, H = int(W), int(H)
    cx, cy = merc(float(lon), float(lat))
    res = 2 * ORIG / (256 * 2 ** z) / SF     # mètres par pixel (écran HD)
    m = build_map(zone, variante, W, H, trace)
    m.zoom_to_box(mapnik.Box2d(cx - W / 2 * res, cy - H / 2 * res, cx + W / 2 * res, cy + H / 2 * res))
    im = mapnik.Image(W, H)
    mapnik.render(m, im, SF)
    im.save(out, 'png32')
    print('aperçu', out)


if __name__ == '__main__':
    c = sys.argv[1]
    if c == 'tiles':
        cmd_tiles(*sys.argv[2:])
    elif c == 'preview':
        cmd_preview(*sys.argv[2:])
    elif c == 'xml':
        print(style_xml(sys.argv[2], sys.argv[3]))
