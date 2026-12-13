from pathlib import Path
from PyQt6.QtCore import QRect,Qt
from PyQt6.QtGui import QImage,QPainter,QColor,QFont,QGuiApplication
app=QGuiApplication([])
root=Path('/Users/franciscouribe/Desktop/Proyecto camaras/fotos editadas')
items=[p for name in ('Kobe','María elsa','Pheobe','varios') for p in sorted((root/name).glob('*.jpg'))]
Path('work/listado_recortes.txt').write_text('\n'.join(str(p) for p in items))
for start in range(0,len(items),24):
 sheet=QImage(1800,1440,QImage.Format.Format_RGB32);sheet.fill(QColor('#eeeeee'));q=QPainter(sheet);q.setFont(QFont('Arial',17))
 for i,p in enumerate(items[start:start+24]):
  x=i%6*300;y=i//6*360
  img=QImage(str(p)).scaled(294,325,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation)
  q.drawImage(x+(300-img.width())//2,y+30,img);q.setPen(QColor('black'));q.drawText(x+4,y+22,f'{start+i} {p.parent.name}')
 q.end();sheet.save(f'work/recortes_hoja{start//24}.jpg','JPEG',85)
print(len(items))
