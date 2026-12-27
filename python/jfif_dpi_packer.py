#!/usr/bin/env python3
"""
jfif_dpi_packer.py — 证件照 JPEG 魔数校验、JFIF APP0 300DPI 二进制写入与 ≤60KB 二分压缩工具

完全遵循公开的 ISO/IEC 10918-1 (JPEG) 与 JFIF 1.02 规范，仅依赖 Python 标准库与 Pillow，
适用于学籍网 2.0、中考、高职单招、教资报名等常见证件照批量预检与规格归一化。

MIT + NO CLAUDE License (MITNC-1.0) — https://gitee.com/xuejipaizhao/jfif-300dpi-photo-checker
"""

from __future__ import annotations

import argparse
import csv
import io
import os
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple

from PIL import Image, ImageOps


# 常见图像文件魔数（用于拦截“把 .png/.webp 直接改后缀为 .jpg”的假 JPG）
MAGIC_SIGNATURES = (
    (b"\xff\xd8\xff", "JPEG"),
    (b"\x89PNG\r\n\x1a\n", "PNG"),
    (b"RIFF", "WEBP_OR_RIFF"),
    (b"GIF87a", "GIF"),
    (b"GIF89a", "GIF"),
    (b"BM", "BMP"),
)


def detect_real_format(data: bytes) -> str:
    """仅通过文件头部魔数判断真实编码格式，不信任文件扩展名。"""
    if len(data) < 12:
        return "UNKNOWN"
    for sig, fmt in MAGIC_SIGNATURES:
        if data.startswith(sig):
            if fmt == "WEBP_OR_RIFF":
                return "WEBP" if data[8:12] == b"WEBP" else "RIFF"
            return fmt
    if data[4:8] == b"ftyp":
        return "HEIF_OR_AVIF"
    return "UNKNOWN"


def build_jfif_app0_segment(xdpi: int = 300, ydpi: int = 300) -> bytes:
    """
    构造标准 18 字节 JFIF 1.02 APP0 段（无缩略图）：
      FF E0        Marker: APP0
      00 10        Length: 16 bytes (含长度自身 2 字节)
      4A 46 49 46 00  Identifier: "JFIF\\0"
      01 02        Version: 1.02
      01           Units: 1 = pixels per inch (DPI)
      01 2C        Xdensity: 300 (big-endian uint16)
      01 2C        Ydensity: 300 (big-endian uint16)
      00 00        Xthumbnail=0, Ythumbnail=0
    """
    if not (1 <= xdpi <= 65535 and 1 <= ydpi <= 65535):
        raise ValueError(f"DPI 必须在 1..65535 之间，当前: {xdpi}x{ydpi}")
    return struct.pack(
        ">2sH5sBBBHHBB",
        b"\xff\xe0",
        16,
        b"JFIF\x00",
        1,
        2,
        1,
        xdpi,
        ydpi,
        0,
        0,
    )


def read_jfif_dpi(jpeg_bytes: bytes) -> Optional[Tuple[int, int]]:
    """
    从 JPEG 二进制流解析 JFIF APP0 中的 (xdpi, ydpi)。
    若不存在 JFIF APP0 或单位不是 DPI/DPCM，返回 None。
    """
    if len(jpeg_bytes) < 20 or jpeg_bytes[:2] != b"\xff\xd8":
        return None
    pos = 2
    n = len(jpeg_bytes)
    while pos + 4 <= n:
        if jpeg_bytes[pos] != 0xFF:
            break
        marker = jpeg_bytes[pos + 1]
        # 跳过填充字节 0xFF
        while marker == 0xFF and pos + 2 < n:
            pos += 1
            marker = jpeg_bytes[pos + 1]
        if marker in (0xDA, 0xD9):  # SOS / EOI
            break
        seg_len = struct.unpack(">H", jpeg_bytes[pos + 2 : pos + 4])[0]
        seg_end = pos + 2 + seg_len
        if seg_end > n:
            break
        if marker == 0xE0 and seg_len >= 16:
            payload = jpeg_bytes[pos + 4 : seg_end]
            if payload[:5] == b"JFIF\x00":
                units = payload[7]
                xd, yd = struct.unpack(">HH", payload[8:12])
                if units == 1:
                    return (xd, yd)
                if units == 2:  # dots per cm -> dots per inch
                    return (round(xd * 2.54), round(yd * 2.54))
                return None
        pos = seg_end
    return None


def patch_jfif_dpi(jpeg_bytes: bytes, dpi: int = 300) -> bytes:
    """
    无损修补 JPEG 的 JFIF APP0 DPI 信息（不重编码像素！）：
    - 若紧跟 SOI (FF D8) 后已有 JFIF APP0 段，原地覆写 Units=1 与 X/Ydensity=dpi；
    - 若 JPEG 只有 EXIF APP1 (FF E1) 或裸量化表 (FF DB)，在 SOI 后直接插入标准 18 字节 JFIF APP0。
    """
    if len(jpeg_bytes) < 4 or jpeg_bytes[:2] != b"\xff\xd8":
        raise ValueError("输入不是合法 JPEG 二进制流（缺少 SOI FF D8）")

    # 检查 SOI 后第一个段是否已经是 JFIF APP0
    if (
        len(jpeg_bytes) >= 20
        and jpeg_bytes[2:4] == b"\xff\xe0"
        and jpeg_bytes[6:11] == b"JFIF\x00"
    ):
        patched = bytearray(jpeg_bytes)
        patched[13] = 1  # Units: DPI
        patched[14:16] = struct.pack(">H", dpi)
        patched[16:18] = struct.pack(">H", dpi)
        return bytes(patched)

    # 否则在 SOI (FF D8) 之后直接注入标准 18 字节 JFIF APP0
    return jpeg_bytes[:2] + build_jfif_app0_segment(dpi, dpi) + jpeg_bytes[2:]


@dataclass
class PackResult:
    source_path: str
    real_format: str
    is_fake_jpg: bool
    orig_size_bytes: int
    orig_wh: Tuple[int, int]
    orig_jfif_dpi: Optional[Tuple[int, int]]
    out_size_bytes: int
    out_wh: Tuple[int, int]
    out_jfif_dpi: Optional[Tuple[int, int]]
    chosen_quality: int
    status: str


def compress_to_target_kb(
    img: Image.Image,
    max_bytes: int = 60 * 1024,
    min_bytes: int = 0,
    dpi: int = 300,
    q_min: int = 35,
    q_max: int = 96,
) -> Tuple[bytes, int]:
    """
    使用二分查找在 [q_min, q_max] 内寻找不超过 max_bytes 的最高 JPEG 质量，
    并在输出字节流上强制确保标准 JFIF APP0 DPI。
    只从内存 RGB 图像编码，避免磁盘二次反复有损劣化。
    """
    rgb = img.convert("RGB")

    def encode(q: int) -> bytes:
        buf = io.BytesIO()
        rgb.save(
            buf,
            format="JPEG",
            quality=q,
            subsampling="4:2:0",
            optimize=True,
            dpi=(dpi, dpi),
        )
        return patch_jfif_dpi(buf.getvalue(), dpi=dpi)

    # 快速通道：最高画质已满足体积上限
    hi_data = encode(q_max)
    if len(hi_data) <= max_bytes:
        return hi_data, q_max

    lo, hi = q_min, q_max
    best_data: Optional[bytes] = None
    best_q = q_min

    while lo <= hi:
        mid = (lo + hi) // 2
        candidate = encode(mid)
        if len(candidate) <= max_bytes:
            best_data = candidate
            best_q = mid
            lo = mid + 1  # 继续尝试更高画质
        else:
            hi = mid - 1

    if best_data is None:
        # 极端复杂纹理兜底
        best_data = encode(q_min)
        best_q = q_min

    if min_bytes > 0 and len(best_data) < min_bytes:
        # 若有下限要求（如某些考务要求 ≥10KB），不额外做无意义膨胀，由上层告警
        pass

    return best_data, best_q


def normalize_id_photo(
    src_path: Path,
    dst_path: Path,
    target_wh: Optional[Tuple[int, int]] = (358, 441),
    dpi: int = 300,
    max_kb: int = 60,
    min_kb: int = 0,
) -> PackResult:
    """单张照片规范化：魔数验真 -> EXIF 方向矫正 -> 可选尺寸裁切缩放 -> 二分压体积 + JFIF 300DPI。"""
    raw = src_path.read_bytes()
    real_fmt = detect_real_format(raw)
    ext = src_path.suffix.lower()
    is_fake_jpg = ext in (".jpg", ".jpeg") and real_fmt != "JPEG"
    orig_dpi = read_jfif_dpi(raw) if real_fmt == "JPEG" else None

    with Image.open(io.BytesIO(raw)) as im:
        im = ImageOps.exif_transpose(im)
        orig_wh = im.size
        if target_wh is not None and im.size != target_wh:
            im = ImageOps.fit(im, target_wh, method=Image.Resampling.LANCZOS, centering=(0.5, 0.35))
        out_wh = im.size
        out_bytes, chosen_q = compress_to_target_kb(
            im,
            max_bytes=max_kb * 1024,
            min_bytes=min_kb * 1024,
            dpi=dpi,
        )

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    dst_path.write_bytes(out_bytes)
    verified_dpi = read_jfif_dpi(out_bytes)
    ok = (
        verified_dpi == (dpi, dpi)
        and len(out_bytes) <= max_kb * 1024
        and (min_kb == 0 or len(out_bytes) >= min_kb * 1024)
    )
    status = "PASS" if ok else "WARN_SIZE_OR_DPI"
    return PackResult(
        source_path=str(src_path),
        real_format=real_fmt,
        is_fake_jpg=is_fake_jpg,
        orig_size_bytes=len(raw),
        orig_wh=orig_wh,
        orig_jfif_dpi=orig_dpi,
        out_size_bytes=len(out_bytes),
        out_wh=out_wh,
        out_jfif_dpi=verified_dpi,
        chosen_quality=chosen_q,
        status=status,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="证件照 300DPI JFIF 头修补与 ≤60KB 二分压缩校验工具")
    parser.add_argument("input_dir", type=Path, help="待处理照片目录")
    parser.add_argument("output_dir", type=Path, help="输出目录")
    parser.add_argument("--width", type=int, default=358, help="目标像素宽（默认 358，即 26×32mm@300DPI 的常见 358×441）")
    parser.add_argument("--height", type=int, default=441, help="目标像素高（默认 441；设 0 表示保持原尺寸）")
    parser.add_argument("--dpi", type=int, default=300, help="目标 JFIF DPI（默认 300）")
    parser.add_argument("--max-kb", type=int, default=60, help="体积上限 KB（默认 60）")
    parser.add_argument("--report", type=Path, default=None, help="可选输出 CSV 巡检报告路径")
    args = parser.parse_args()

    target_wh = None if (args.width <= 0 or args.height <= 0) else (args.width, args.height)
    exts = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
    files = sorted(p for p in args.input_dir.rglob("*") if p.is_file() and p.suffix.lower() in exts)

    results = []
    for p in files:
        rel = p.relative_to(args.input_dir).with_suffix(".jpg")
        res = normalize_id_photo(p, args.output_dir / rel, target_wh=target_wh, dpi=args.dpi, max_kb=args.max_kb)
        results.append(res)
        print(
            f"[{res.status}] {p.name} | fmt={res.real_format} fake_jpg={res.is_fake_jpg} "
            f"| {res.orig_size_bytes/1024:.1f}KB -> {res.out_size_bytes/1024:.1f}KB (q={res.chosen_quality}) "
            f"| dpi={res.out_jfif_dpi}"
        )

    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        with args.report.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow(
                ["source", "real_format", "is_fake_jpg", "orig_kb", "out_kb", "out_wh", "out_dpi", "quality", "status"]
            )
            for r in results:
                writer.writerow([
                    r.source_path,
                    r.real_format,
                    r.is_fake_jpg,
                    f"{r.orig_size_bytes/1024:.1f}",
                    f"{r.out_size_bytes/1024:.1f}",
                    f"{r.out_wh[0]}x{r.out_wh[1]}",
                    f"{r.out_jfif_dpi[0]}x{r.out_jfif_dpi[1]}" if r.out_jfif_dpi else "NONE",
                    r.chosen_quality,
                    r.status,
                ])


if __name__ == "__main__":
    main()
