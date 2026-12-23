from io import BytesIO
from pathlib import Path

from PIL import Image
from reportlab import rl_config
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

root = Path(__file__).resolve().parent.parent
files = sorted((root / '设计图').glob('*.png'), key=lambda x: int(x.stem.split('-')[0]))
if not files or [int(x.stem.split('-')[0]) for x in files] != list(range(1, len(files) + 1)):
    raise ValueError('请检查设计图编号是否从 01 开始连续且无重复')

output = root / 'Lullomi-UI设计图册.pdf'
rl_config.useA85 = False
book = canvas.Canvas(str(output), pagesize=(1440, 960), pageCompression=1)
book.setTitle('Lullomi · UI 设计图册')
book.setAuthor('Lullomi')
for image in files:
    with Image.open(image) as picture, BytesIO() as stream:
        if picture.size != (1800, 1200):
            raise ValueError(f'{image.name} 的尺寸应为 1800 × 1200')
        # 仅压缩图册副本，保留彩色小字的完整色度分辨率。
        picture.convert('RGB').save(stream, 'JPEG', quality=94, subsampling=0, optimize=True)
        stream.seek(0)
        key = image.stem.split('-')[0]
        book.bookmarkPage(key)
        book.addOutlineEntry(image.stem.replace('-', '  ', 1), key)
        book.drawImage(ImageReader(stream), 0, 0, 1440, 960)
    book.showPage()
book.save()
