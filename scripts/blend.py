"""Fusionne la teinte d'altitude (RGBA) et l'ombrage -> base.tif RGB (traitement par bandes)."""
import sys
import numpy as np
from osgeo import gdal
gdal.UseExceptions()
col, hs, out = sys.argv[1:4]
c = gdal.Open(col); h = gdal.Open(hs)
W, H = c.RasterXSize, c.RasterYSize
d = gdal.GetDriverByName('GTiff').Create(out, W, H, 3, gdal.GDT_Byte,
        ['COMPRESS=JPEG', 'JPEG_QUALITY=92', 'PHOTOMETRIC=YCBCR', 'TILED=YES', 'BIGTIFF=IF_SAFER'])
d.SetGeoTransform(c.GetGeoTransform()); d.SetProjection(c.GetProjection())
FLAT = 181.0                      # valeur de l'ombrage sur terrain plat
STEP = 2048
for y in range(0, H, STEP):
    n = min(STEP, H - y)
    rgb = c.ReadAsArray(0, y, W, n)[:3].astype('f4')
    s = h.ReadAsArray(0, y, W, n).astype('f4')
    f = np.clip(s / FLAT, 0.30, 1.25) ** 0.85
    res = np.clip(rgb * f[None], 0, 255).astype('u1')
    for i in range(3):
        d.GetRasterBand(i + 1).WriteArray(res[i], 0, y)
d = None
