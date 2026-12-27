# jfif-300dpi-photo-checker

> 证件照 **JPEG 魔数验真（拦截改后缀假 JPG）**、**JFIF APP0 300DPI 无损二进制写入** 与 **≤60KB 二分压缩** 开源通用脚本（Python / JavaScript）。

[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-blue.svg)](LICENSE)

## 为什么做这个工具？

在对接全国中小学学籍网 2.0、各地中考、高职单招、高考及教资报名等证件照上传接口时，开发者和学校信息老师最常遇到三类高频报错：

1. **「文件格式不合法 / 无法解析」**：用户直接把 `.png`、`.webp` 或微信原图改后缀成 `.jpg`，表面扩展名是 `.jpg`，实际文件头魔数仍是 `89 50 4E 47`（PNG）；
2. **「分辨率不符合 300DPI 要求」**：浏览器 `canvas.toBlob("image/jpeg")`、部分手机系统相册或只带 EXIF APP1 的相机原图，**缺失标准 JFIF APP0 段**或单位为 `0`（无单位）/`72 DPI`，导致仅校验 JFIF 头部的报名系统直接拒收；
3. **「照片大小超限（>60KB）或多次压糊」**：反复对同一张 JPG 落盘降质重编码会产生严重色块与文字锯齿；采用**单次内存源图 + 二分查找最高可用 `quality`**，可在 6 步以内精准逼近 `≤60KB` 上限并保留最高清晰度。

## 目录结构

```text
jfif-300dpi-photo-checker/
├── LICENSE
├── README.md
├── python/
│   └── jfif_dpi_packer.py      # 命令行批处理工具（魔数验真 + EXIF矫正 + 二分压缩 + JFIF 300DPI + CSV 报告）
├── js/
│   └── jfifDpiPatcher.mjs      # 浏览器 / Node 零依赖 Uint8Array JFIF 300DPI 无损写入模块
└── tests/
    └── run_self_test.py        # 零外部依赖一键自检与 100 张批处理基准测试
```

## 快速上手

### 1. Python 批处理（依赖 Pillow）

```bash
pip install Pillow
python3 python/jfif_dpi_packer.py ./raw_photos ./fixed_photos \
  --width 358 --height 441 --dpi 300 --max-kb 60 \
  --report ./check_report.csv
```

若仅需**无损修正 300DPI 而不重编码像素**，可直接调用模块函数 `patch_jfif_dpi(jpeg_bytes, dpi=300)`。

### 2. 浏览器 / Node 纯前端零上传写入 300DPI

```javascript
import { detectRealFormat, patchJfifDpi, readJfifDpi } from "./js/jfifDpiPatcher.mjs";

const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.9));
const rawBytes = new Uint8Array(await blob.arrayBuffer());
const patched = patchJfifDpi(rawBytes, 300);
console.log(readJfifDpi(patched)); // { xdpi: 300, ydpi: 300 }
```

### 3. 一键自检与基准实测

```bash
python3 tests/run_self_test.py
```

实测结果（macOS / Python 3 / Pillow）：
- 改后缀假 JPG（PNG 伪装 `.jpg`）拦截率：`20 / 20 (100%)`
- 无 JFIF 头裸 JPEG 注入 18 字节标准 APP0 段：`+18 Bytes`，像素零重编码，`read_jfif_dpi` 返回 `(300, 300)`
- `480×640` 高频大图（原始 `756.5 KB`）二分压缩：`≤60KB` 命中 `56.1 KB (q=94)`；`≤35KB` 命中 `34.2 KB (q=87)`
- 100 张 `716×882` 混合样本批处理耗时：`0.510s`（平均 **`5.1 ms/张`**），通过率 **`100/100`**

## 配套公开规范与工程参考

- 各省学籍网 / 中考 / 高考 / 教资公开规格 JSON 与防丢零 Excel 示范模板（MITNC-1.0 许可证）：  
  [china-school-id-photo-specs](https://gitee.com/xuejipaizhao/china-school-id-photo-specs)
- 面向一线老师与学校教务的免安装浏览器纯本地 0 上传自检工具实践参考：  
  [学籍拍照助手 · 照片合规自检与批量改尺寸（phkai.cn）](https://phkai.cn/web/photo-check/)

> 免责声明：各省市学籍、招生与考务系统每年度要求可能微调，具体像素、底色与文件大小上限请以当地当年官方通知为准。本仓库仅包含基于公开 ISO/JFIF 标准的通用校验与格式封装脚本，采用 **MIT + NO CLAUDE License ([MITNC-1.0](./LICENSE), `SPDX-License-Identifier: LicenseRef-MITNC-1.0`)** 协议发布。
