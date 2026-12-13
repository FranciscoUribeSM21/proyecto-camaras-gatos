from pathlib import Path
from PyQt6.QtCore import QRect, Qt
from PyQt6.QtGui import QImage, QPainter, QColor, QFont, QGuiApplication
app=QGuiApplication([])
root=Path('/Users/franciscouribe/Desktop/Proyecto camaras/fotos editadas/revisar sin detección')
items=[(p.name,f) for p in sorted(root.iterdir()) if p.is_dir() for f in sorted(p.glob('*.jpg'))]
Path('work/listado_pendientes.txt').write_text('\n'.join(str(f) for _,f in items),encoding='utf-8')
for start in range(0,len(items),12):
 sheet=QImage(1800,1560,QImage.Format.Format_RGB32); sheet.fill(QColor('white'))
 painter=QPainter(sheet); painter.setFont(QFont('Arial',19))
 for i,(name,path) in enumerate(items[start:start+12]):
  x=(i%3)*600; y=(i//3)*390
  painter.drawImage(QRect(x,y+30,600,337),QImage(str(path)))
  painter.setPen(QColor('black')); painter.drawText(x+6,y+24,f'{start+i:02d}  {name}')
 painter.end(); sheet.save(f'work/pendientes_{start//12}.jpg','JPEG',85)
print(len(items))
