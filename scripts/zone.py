"""Lit zones.json et pilote prep + rendu d'une zone.  Usage : zone.py NOM"""
import json, os, subprocess, sys
from PIL import Image, ImageDraw, ImageFont
nom = sys.argv[1]
Z = json.load(open('zones.json'))[nom]
W, S, E, N = Z['bbox']
H = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
out = 'work/' + nom
os.makedirs('sortie', exist_ok=True)
os.makedirs('apercus/' + nom, exist_ok=True)
os.environ['WEBPQ'] = str(Z.get('q', 65))
os.environ.setdefault('NOLABELS', '1')  # v4.2 : noms dessinés par l'appli (taille réglable)
env = dict(os.environ)
if Z.get('dem') == 90:
    env['DEM90'] = '1'
if Z.get('demres'):
    env['DEMRES'] = str(Z['demres'])
subprocess.run(['bash', H + '/prep.sh', nom, str(W), str(S), str(E), str(N)], check=True, env=env)
imgs = []
for (lib, var, z, lat, lon) in Z.get('apercus', []):
    p = 'apercus/%s/%s_%s_z%d.png' % (nom, lib, var, z)
    subprocess.run([PY, H + '/render.py', 'preview', out, var, str(z), str(lat), str(lon), p, '1080', '1500', H + '/trace_exemple.geojson'], check=True)
    im = Image.open(p).convert('RGB'); im.save(p[:-4] + '.jpg', quality=88); os.remove(p)
    imgs.append((p[:-4] + '.jpg', '%s · %s · zoom %d' % (lib, var, z)))
# planche comparative doux / couleur au même endroit
pairs = {}
for f, t in imgs:
    k = f.split('/')[-1].replace('_doux', '').replace('_couleur', '')
    pairs.setdefault(k, []).append((f, t))
font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 40)
for k, v in pairs.items():
    if len(v) < 2:
        continue
    a, b = Image.open(v[0][0]), Image.open(v[1][0])
    c = Image.new('RGB', (a.width * 2 + 30, a.height + 80), 'white')
    c.paste(a, (0, 80)); c.paste(b, (a.width + 30, 80))
    d = ImageDraw.Draw(c)
    d.text((20, 18), 'A - ' + v[0][1], fill='black', font=font)
    d.text((a.width + 50, 18), 'B - ' + v[1][1], fill='black', font=font)
    c.save('apercus/%s/COMPARE_%s' % (nom, k), quality=85)
if os.environ.get('SANS_TUILES') != '1':
    for var in os.environ.get('VARIANTES', 'doux').split(','):
        subprocess.run([PY, H + '/render.py', 'tiles', out, var, str(Z['zmin']), str(Z['zmax']),
                        ('sortie/navifamily-%s.mbtiles' % nom if var == 'doux' else 'sortie/navifamily-%s-%s.mbtiles' % (nom, var)), str(W), str(S), str(E), str(N)], check=True)
