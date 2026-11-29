"""Construit catalogue.json : liste des cartes publiées (lu par l'application)."""
import json, subprocess
R = 'WALDHOUSSAINI/navifamily-cartes'
Z = json.load(open('zones.json'))
rel = json.loads(subprocess.check_output(['gh', 'api', '--paginate', 'repos/%s/releases' % R]))
packs = []
for r in rel:
    tag = r['tag_name']
    if not tag.startswith('zone-'):
        continue
    nom = tag[5:]
    z = Z.get(nom)
    if not z or z.get('type') not in ('base', 'detail'):
        continue
    for a in r['assets']:
        if a['name'].endswith('.mbtiles'):
            packs.append(dict(id=nom, titre=z['titre'], type=z['type'], ordre=z.get('ordre', 99),
                              bbox=z['bbox'], zmin=z['zmin'], zmax=z['zmax'], taille=a['size'],
                              url=a['browser_download_url'], date=a['updated_at']))
packs.sort(key=lambda p: p['ordre'])
json.dump(dict(version=1, packs=packs), open('catalogue.json', 'w'), ensure_ascii=False, indent=1)
print(len(packs), 'cartes au catalogue')
