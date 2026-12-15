"""NaviFamily v5.4 - routes, pistes et oueds en VECTEUR dans le MBTiles (table « voies »).

Pourquoi : une tuile raster agrandie au-delà de son zoom fait des pistes larges et floues.
Les voies sont donc gardées en lignes (coordonnées), dessinées FINES par l'appli à tous les zooms,
et servent aussi au roadbook hors ligne (pistes non prises, traversées d'oued).

Table voies (x, y, d) : une ligne par tuile z12 (schéma XYZ), d = JSON compressé zlib :
  [[classe, x0, y0, dx1, dy1, dx2, dy2, ...], ...]  coordonnées entières 0..4096 dans la tuile
  (≈ 2,4 m), en différences successives ; un morceau de ligne déborde d'un point sur la tuile voisine.
Table reperes (lat, lon, k) : arbres, palmiers, puits, sources, mosquées, roches, stations.
"""
import json
import math
import zlib

R = 6378137.0
ORIG = math.pi * R
Z = 12
N = 2 ** Z
TSZ = 2 * ORIG / N          # taille d'une tuile z12 en mètres (3857)
EXT = 4096                  # résolution dans la tuile

# classes (lues par l'appli : même numérotation dans app.js)
MAJ, SEC, LOC, SRV, TRK, PTH, RAIL, RIV, RIVI, STR = 1, 2, 3, 4, 5, 6, 7, 8, 9, 10
# v5.8 : zones (contours fermés, découpés proprement par tuile) : forêt, zone humide, palmeraie, sable, village
ZONES = {'foret': 20, 'humide': 21, 'palmeraie': 22, 'sable': 23, 'village': 24,
         'plage': 25, 'herbe': 26, 'brousse': 27}   # v6.0 : plage / estran, herbacées, broussailles
# v6.0 : 11 = piste principale (route non revêtue, piste grade 1-2) ; 3 = route locale revêtue
PP = 11
NONREV = ('unpaved', 'dirt', 'gravel', 'fine_gravel', 'compacted', 'ground', 'earth', 'sand', 'mud', 'pebblestone', 'rock', 'grass', 'salt')
REV = ('paved', 'asphalt', 'concrete', 'concrete:plates', 'paving_stones', 'sett', 'chipseal')


def classe_route(hw, rw, tt=None, sf=None):
    hw = (hw or '').replace('_link', '')
    sf = (sf or '').split(';')[0]
    nonrev = sf in NONREV
    if hw in ('motorway', 'trunk', 'primary'):
        return PP if nonrev else MAJ
    if hw in ('secondary', 'tertiary'):
        return PP if nonrev else SEC
    if hw in ('unclassified', 'road'):
        # Maroc : une « unclassified » sans revêtement indiqué est presque toujours une piste
        return LOC if sf in REV else PP
    if hw in ('residential', 'living_street'):
        return PP if nonrev else LOC
    if hw == 'service':
        return PP if nonrev else SRV
    if hw == 'track':
        if sf in REV:
            return LOC
        return PP if tt in ('grade1', 'grade2') else TRK
    if hw in ('path', 'footway', 'bridleway', 'cycleway'):
        return PTH
    if rw == 'rail':
        return RAIL
    return 0


def classe_eau(ww, inter):
    if ww == 'river':
        return RIVI if inter == 'yes' else RIV
    if ww in ('stream', 'wadi', 'canal', 'ditch', 'drain'):
        return STR
    return 0


def tile_of(x, y):
    return int((x + ORIG) // TSZ), int((ORIG - y) // TSZ)


def densify(pts, step=1500.0):
    out = [pts[0]]
    for a, b in zip(pts, pts[1:]):
        d = math.hypot(b[0] - a[0], b[1] - a[1])
        n = int(d // step)
        for k in range(1, n + 1):
            t = k / (n + 1)
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
        out.append(b)
    return out


def cut(pts):
    """Découpe une ligne (coordonnées 3857) en morceaux par tuile z12 ; chaque morceau garde
    le point suivant / précédent hors tuile pour que le trait traverse la bordure sans trou."""
    pts = densify(pts)
    runs = []
    cur_t, run = None, []
    for i, p in enumerate(pts):
        t = tile_of(*p)
        if t != cur_t:
            if run:
                run.append(p)                       # le point qui passe la bordure
                runs.append((cur_t, run))
            run = [pts[i - 1]] if i > 0 else []     # le point d'avant, de l'autre côté
            cur_t = t
        run.append(p)
    if len(run) >= 2:
        runs.append((cur_t, run))
    return [(t, r) for t, r in runs if len(r) >= 2]


def quant(t, run):
    x0 = -ORIG + t[0] * TSZ
    y1 = ORIG - t[1] * TSZ
    q = [(int(round((x - x0) / TSZ * EXT)), int(round((y1 - y) / TSZ * EXT))) for x, y in run]
    out = [q[0]]
    for p in q[1:]:
        if p != out[-1]:
            out.append(p)
    return out


class Voies:
    def __init__(self, w, s, e, n):
        def tx(lon):
            return int((lon + 180) / 360 * N)

        def ty(lat):
            la = math.radians(lat)
            return int((1 - math.log(math.tan(la) + 1 / math.cos(la)) / math.pi) / 2 * N)
        self.box = (tx(w), ty(n), tx(e), ty(s))
        self.tiles = {}

    def add(self, cls, pts):
        if not cls or len(pts) < 2:
            return
        x0, y0, x1, y1 = self.box
        for t, run in cut(pts):
            if not (x0 <= t[0] <= x1 and y0 <= t[1] <= y1):
                continue
            q = quant(t, run)
            if len(q) < 2:
                continue
            flat = [cls, q[0][0], q[0][1]]
            for a, b in zip(q, q[1:]):
                flat += [b[0] - a[0], b[1] - a[1]]
            self.tiles.setdefault(t, []).append(flat)

    def add_ring(self, cls, t, ring):
        q = quant(t, ring)
        if len(q) < 4:
            return
        flat = [cls, q[0][0], q[0][1]]
        for a, b in zip(q, q[1:]):
            flat += [b[0] - a[0], b[1] - a[1]]
        self.tiles.setdefault(t, []).append(flat)

    def rows(self):
        for (x, y), lines in self.tiles.items():
            lines.sort(key=lambda l: l[0])
            yield x, y, zlib.compress(json.dumps(lines, separators=(',', ':')).encode(), 9)


def ecrire(db, voies, reperes):
    db.executescript('''CREATE TABLE IF NOT EXISTS voies (x integer, y integer, d blob); DELETE FROM voies;
        CREATE TABLE IF NOT EXISTS reperes (lat real, lon real, k text); DELETE FROM reperes;''')
    n = taille = 0
    for x, y, d in voies.rows():
        db.execute('INSERT INTO voies VALUES (?,?,?)', (x, y, d))
        n += 1
        taille += len(d)
    db.execute('CREATE UNIQUE INDEX IF NOT EXISTS voies_i ON voies (x, y)')
    db.executemany('INSERT INTO reperes VALUES (?,?,?)', reperes)
    db.execute('CREATE INDEX IF NOT EXISTS reperes_i ON reperes (lat, lon)')
    db.execute("INSERT OR REPLACE INTO metadata VALUES ('voies', '%d')" % Z)
    db.commit()
    print('  voies : %d tuiles z%d, %.1f Mo ; repères : %d' % (n, Z, taille / 1e6, len(reperes)), flush=True)


def repere_k(natural, man_made, amenity, genus, leaf):
    natural, man_made, amenity = natural or '', man_made or '', amenity or ''
    if natural == 'tree':
        return 'palmier' if ('phoenix' in (genus or '').lower() or 'palm' in (leaf or '').lower()) else 'arbre'
    if man_made in ('water_well', 'water_tap', 'water_tower') or natural == 'spring' or amenity == 'drinking_water':
        return 'puits'
    if amenity == 'place_of_worship':
        return 'mosquee'
    if natural in ('rock', 'stone'):
        return 'roches'
    if amenity == 'fuel':
        return 'essence'
    return None


def depuis_gpkg(db, gpkg, w, s, e, n):
    """Lecture du GeoPackage de la zone (fait par prep.sh, EPSG:3857) et écriture des tables."""
    from osgeo import ogr
    ds = ogr.Open(gpkg)
    V = Voies(w, s, e, n)
    W_, S_ = w * ORIG / 180, math.log(math.tan(math.pi / 4 + math.radians(s) / 2)) * R
    E_, N_ = e * ORIG / 180, math.log(math.tan(math.pi / 4 + math.radians(n) / 2)) * R
    marge = 500

    def lignes(g):
        if g is None:
            return
        g = g.SimplifyPreserveTopology(1.5)
        if g is None:
            return
        nm = g.GetGeometryName()
        parts = [g.GetGeometryRef(i) for i in range(g.GetGeometryCount())] if nm.startswith('MULTI') else [g]
        for p in parts:
            yield [(p.GetX(i), p.GetY(i)) for i in range(p.GetPointCount())]

    for nom, fn in (('roads', lambda f: classe_route(f.GetField('highway'), f.GetField('railway'), f.GetField('tracktype'), f.GetField('surface'))),
                    ('wlines', lambda f: classe_eau(f.GetField('waterway'), f.GetField('intermittent')))):
        L = ds.GetLayerByName(nom)
        if L is None:
            continue
        L.SetSpatialFilterRect(W_ - marge, S_ - marge, E_ + marge, N_ + marge)
        for f in L:
            c = fn(f)
            if not c:
                continue
            for pts in lignes(f.GetGeometryRef()):
                V.add(c, pts)
    # zones : chaque polygone est coupé sur les tuiles z12 qu'il touche (contours fermés)
    L = ds.GetLayerByName('zones')
    nz = 0
    if L is not None:
        L.SetSpatialFilterRect(W_ - marge, S_ - marge, E_ + marge, N_ + marge)
        x0t, y0t, x1t, y1t = V.box
        for f in L:
            cls = ZONES.get(f.GetField('kind'))
            g = f.GetGeometryRef()
            if not cls or g is None:
                continue
            g = g.SimplifyPreserveTopology(8)
            if g is None or g.IsEmpty() or g.GetArea() < 15000:
                continue
            ex = g.GetEnvelope()  # minx, maxx, miny, maxy
            ta = tile_of(ex[0], ex[3])
            tb = tile_of(ex[1], ex[2])
            for tx in range(max(ta[0], x0t), min(tb[0], x1t) + 1):
                for ty in range(max(ta[1], y0t), min(tb[1], y1t) + 1):
                    bx0 = -ORIG + tx * TSZ
                    by1 = ORIG - ty * TSZ
                    ring = ogr.Geometry(ogr.wkbLinearRing)
                    for px, py in ((bx0, by1), (bx0 + TSZ, by1), (bx0 + TSZ, by1 - TSZ), (bx0, by1 - TSZ), (bx0, by1)):
                        ring.AddPoint_2D(px, py)
                    box = ogr.Geometry(ogr.wkbPolygon)
                    box.AddGeometry(ring)
                    try:
                        part = g.Intersection(box)
                    except Exception:
                        continue
                    if part is None or part.IsEmpty():
                        continue
                    polys = [part.GetGeometryRef(i) for i in range(part.GetGeometryCount())] if part.GetGeometryName() in ('MULTIPOLYGON', 'GEOMETRYCOLLECTION') else [part]
                    for pg in polys:
                        if pg is None or pg.GetGeometryName() != 'POLYGON' or pg.GetArea() < 5000:
                            continue
                        r = pg.GetGeometryRef(0)
                        V.add_ring(cls, (tx, ty), [(r.GetX(i), r.GetY(i)) for i in range(r.GetPointCount())])
                        nz += 1
    print('  zones : %d morceaux' % nz, flush=True)
    rep = []
    L = ds.GetLayerByName('places')   # v5.8 : villages, hameaux, villes (repères « village »)
    if L is not None:
        for f in L:
            if f.GetField('place') not in ('village', 'hamlet', 'town', 'city', 'locality'):
                continue
            g = f.GetGeometryRef()
            if g is None:
                continue
            lon = g.GetX() * 180.0 / ORIG
            lat = math.degrees(2 * math.atan(math.exp(g.GetY() / R)) - math.pi / 2)
            if w <= lon <= e and s <= lat <= n:
                rep.append((round(lat, 6), round(lon, 6), 'village'))
    L = ds.GetLayerByName('reperes')
    if L is not None:
        for f in L:
            k = repere_k(*(f.GetField(x) if f.GetFieldIndex(x) >= 0 else None for x in ('natural', 'man_made', 'amenity', 'genus', 'leaf_type')))
            g = f.GetGeometryRef()
            if not k or g is None:
                continue
            lon = g.GetX() * 180.0 / ORIG
            lat = math.degrees(2 * math.atan(math.exp(g.GetY() / R)) - math.pi / 2)
            if w <= lon <= e and s <= lat <= n:
                rep.append((round(lat, 6), round(lon, 6), k))
    ecrire(db, V, rep)
