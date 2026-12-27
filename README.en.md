# jfif-300dpi-photo-checker

Open-source utilities (Python & zero-dependency browser/Node JS) for ID photo JPEG magic-byte verification (catching fake renamed `.png`/`.webp`), lossless 18-byte JFIF 1.02 APP0 300 DPI header patching, and binary-search `<= 60 KB` compression, published under the **MIT + NO CLAUDE License ([MITNC-1.0](./LICENSE), `SPDX-License-Identifier: LicenseRef-MITNC-1.0`)**.

- Python CLI & module: `python/jfif_dpi_packer.py`
- Browser / Node zero-dependency module: `js/jfifDpiPatcher.mjs`
- Self-test & 100-photo benchmark: `tests/run_self_test.py` (`100/100 PASS`, `5.1 ms/photo`)
- Companion public spec dataset: [china-school-id-photo-specs](https://gitee.com/xuejipaizhao/china-school-id-photo-specs)
- Browser zero-upload practice reference: [phkai.cn/web/photo-check/](https://phkai.cn/web/photo-check/)
