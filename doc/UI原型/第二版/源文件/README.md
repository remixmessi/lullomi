# Lullomi 设计稿源文件

直接打开[离线审核页](../index.html)即可查看设计图和记录意见。浏览时请保留同级的[设计图目录](../设计图/)。移动文件或更换浏览器前，建议先导出审核记录的 JSON 备份。

## 文件说明

- `build.cjs` 定义页面、组件、流程和可点击区域。请保持既有编号，以便恢复审核意见。新增页面按顺序追加。
- `additions.cjs` 定义第 102～142 页，复用现有画布、插图与组件。审核页的 `#new` 筛选本次新增，`#updated` 列出含增补入口的原页。
- `style.css` 控制画布、主题、排版和插画裁切。参考环境为 macOS，使用宋体（Songti SC）、Baskerville、苹方（PingFang SC）和 Avenir Next。在其他字体环境重新出图时，需复查换行与点击区域。
- `harbor.png` 为《雾港》灯塔水彩，`covers.png` 包含六幅封面画，`people.png` 包含四幅人物肖像。图标许可见 [Lucide-LICENSE.txt](./Lucide-LICENSE.txt)。
- `review.html` 是审核工具模板，生成时写入图册元数据。
- `album.py` 按编号生成带中文书签的 PDF。Pillow 在内存中以质量 94、4∶4∶4 色度采样编码 JPEG，ReportLab 将其嵌入 PDF。1800 × 1200 的 PNG 原图保持不变。

## 重新生成

在项目根目录运行下列命令。完整构建会覆盖生成的文件，手工修改请保存在源文件中。

```sh
cd doc/UI原型/第二版/源文件
npm install
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install reportlab==5.1.3 Pillow==13.0.0
npm run build
```

默认调用 Chrome。使用其他 Chromium 可执行文件时，通过环境变量 `CHROME_PATH` 指定路径。仅调整审核工具时，在本目录用 `node build.cjs --reuse` 沿用已有 PNG，重建审核页和清单。仅重新生成 PDF 时运行 `python3 album.py`。布局改变后须重新计算可点击区域。重新命名画面后，将旧名称的 PNG 移出设计图目录再生成 PDF。
