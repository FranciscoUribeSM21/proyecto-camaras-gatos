from pathlib import Path
import csv, shutil
from PyQt6.QtGui import QImage

root=Path('/Users/franciscouribe/Desktop/Proyecto camaras/fotos editadas')
items=[Path(line) for line in Path('work/listado_pendientes.txt').read_text(encoding='utf-8').splitlines()]
# Coordinates were inspected on scaled 600×337 contact sheets.
boxes={
0:(260,125,360,255),1:(42,190,158,309),
3:(108,218,260,293),4:(100,212,257,292),
7:(370,170,410,228),8:(365,183,410,247),
10:(462,190,505,260),11:(462,188,508,265),
12:(140,200,282,308),13:(180,192,325,303),
14:(200,186,310,282),15:(192,190,290,268),16:(198,186,285,265),17:(215,210,280,290),
19:(445,205,510,281),20:(445,207,515,275),21:(446,197,510,270),
24:(160,235,315,334),25:(240,7,320,123),26:(246,7,320,121),
27:(331,49,410,114),28:(390,142,480,242),29:(425,93,493,182),
30:(418,100,480,160),31:(415,100,485,163),32:(417,100,482,163),33:(410,102,480,164),34:(412,102,480,164),35:(400,102,480,168),
36:(190,118,254,180),37:(262,208,331,335),38:(72,133,160,250),39:(164,169,230,238),40:(170,136,232,234),
44:(453,158,515,240),45:(458,168,512,240),46:(454,177,510,250),47:(450,174,512,250)
}
review=root/'revisión'
for name in ('Pheobe','Kobe','María elsa','varios'):
 (review/name).mkdir(parents=True,exist_ok=True)
rows=[]
for index,path in enumerate(items):
 name=path.parent.name
 if index not in boxes:
  target=review/name/path.name
  if not target.exists(): shutil.copy2(path,target)
  rows.append((name,path.name,'revisión','',''))
  continue
 image=QImage(str(path)); x1,y1,x2,y2=boxes[index]
 left=max(0,round(x1*image.width()/600)); right=min(image.width(),round(x2*image.width()/600))
 top=max(0,round(y1*image.height()/337)); bottom=min(image.height(),round(y2*image.height()/337))
 if image.isNull() or right<=left or bottom<=top: raise RuntimeError(f'Invalid crop {index}')
 target=root/name/f'{path.stem}_manual.jpg'
 if not image.copy(left,top,right-left,bottom-top).save(str(target),'JPEG',95): raise RuntimeError(f'Cannot write {target}')
 rows.append((name,path.name,'recorte revisado',target.name,f'{left},{top},{right},{bottom}'))
with (root/'resumen revisión manual.csv').open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.writer(f); w.writerow(('gato','original','resultado','recorte','coordenadas')); w.writerows(rows)
print('Recortes nuevos',sum(1 for r in rows if r[2]=='recorte revisado'))
print('Para revisión',sum(1 for r in rows if r[2]=='revisión'))
