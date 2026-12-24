#!/usr/bin/env python3
"""
run_self_test.py — 一键功能自检与性能基准测试（无外部隐私图片，自动生成合成测试样本）
"""

from __future__ import annotations

import io
import random
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "python"))

from jfif_dpi_packer import (  # noqa: E402
    detect_real_format,
    normalize_id_photo,
    patch_jfif_dpi,
    read_jfif_dpi,
)


def make_synthetic_portrait(width: int, height: int, seed: int = 42, high_freq: bool = False) -> Image.Image:
    """生成带人像轮廓 + 可选高频细纹的合成蓝底测试图（零隐私风险）。"""
    rng = random.Random(seed)
    im = Image.new("RGB", (width, height), (67, 142, 219))  # #438EDB
    draw = ImageDraw.Draw(im)
    # 模拟衣领与肩部
    draw.ellipse((width * 0.14, height * 0.68, width * 0.86, height * 1.18), fill=(36, 52, 84))
    draw.polygon([(width * 0.42, height * 0.68), (width * 0.58, height * 0.68), (width * 0.50, height * 0.84)], fill=(242, 244, 248))
    # 模拟面部与头发
    draw.ellipse((width * 0.30, height * 0.22, width * 0.70, height * 0.66), fill=(235, 200, 178))
    draw.chord((width * 0.28, height * 0.18, width * 0.72, height * 0.52), 180, 360, fill=(38, 35, 34))
    if high_freq:
        # 模拟复杂背景或精细衣物纹理，制造 > 120KB 大文件压力样本
        for _ in range(int(width * height * 0.04)):
            x = rng.randint(0, width - 1)
            y = rng.randint(int(height * 0.65), height - 1)
            im.putpixel((x, y), (rng.randint(20, 220), rng.randint(20, 220), rng.randint(20, 220)))
    return im


def run_tests() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        in_dir = tmp_dir / "in"
        out_dir = tmp_dir / "out"
        in_dir.mkdir()

        # Case 1: 改后缀“假 JPG”（实际是 PNG）
        fake_jpg = in_dir / "01_fake_png_renamed.jpg"
        make_synthetic_portrait(716, 882, seed=1).save(fake_jpg, format="PNG")
        r1 = normalize_id_photo(fake_jpg, out_dir / "01_fixed.jpg", target_wh=(358, 441), dpi=300, max_kb=60)
        assert r1.real_format == "PNG" and r1.is_fake_jpg is True
        assert r1.out_jfif_dpi == (300, 300) and r1.out_size_bytes <= 60 * 1024
        assert detect_real_format((out_dir / "01_fixed.jpg").read_bytes()) == "JPEG"

        # Case 2: 缺少 JFIF 头（仅保留 SOI + DQT）或 72DPI/无单位 JPEG 无损补头
        no_dpi_buf = io.BytesIO()
        make_synthetic_portrait(358, 441, seed=2).save(no_dpi_buf, format="JPEG", quality=92)
        raw_jpg = no_dpi_buf.getvalue()
        # 去掉原有 APP0 段构造“无 JFIF 头裸 JPEG”
        assert raw_jpg[2:4] == b"\xff\xe0"
        seg_len = int.from_bytes(raw_jpg[4:6], "big")
        stripped = raw_jpg[:2] + raw_jpg[4 + seg_len :]
        assert read_jfif_dpi(stripped) is None
        patched = patch_jfif_dpi(stripped, dpi=300)
        assert read_jfif_dpi(patched) == (300, 300)
        assert len(patched) == len(stripped) + 18  # 精确多出 18 字节，像素零重编码

        # Case 3: 高考大尺寸 480×640 复杂细节纹理图，测试二分压到 ≤60KB 与 ≤35KB（实测触发多轮二分）
        big_jpg = in_dir / "02_high_freq_big.jpg"
        make_synthetic_portrait(1200, 1600, seed=3, high_freq=True).save(big_jpg, format="JPEG", quality=98)
        r3_60 = normalize_id_photo(big_jpg, out_dir / "02_60kb.jpg", target_wh=(480, 640), dpi=300, max_kb=60)
        r3_35 = normalize_id_photo(big_jpg, out_dir / "02_35kb.jpg", target_wh=(480, 640), dpi=300, max_kb=35)
        assert r3_60.status == "PASS" and r3_60.out_size_bytes <= 60 * 1024
        assert r3_35.status == "PASS" and r3_35.out_size_bytes <= 35 * 1024

        # Benchmark: 100 张 716×882 照片批处理耗时与命中率（含 20 张假 JPG）
        bench_in = tmp_dir / "bench_in"
        bench_out = tmp_dir / "bench_out"
        bench_in.mkdir()
        for i in range(100):
            im = make_synthetic_portrait(716, 882, seed=100 + i, high_freq=(i % 2 == 0))
            if i % 5 == 0:
                im.save(bench_in / f"stu_{i:03d}.jpg", format="PNG")  # 20% 假 JPG
            else:
                im.save(bench_in / f"stu_{i:03d}.jpg", format="JPEG", quality=95)

        t0 = time.perf_counter()
        pass_cnt = 0
        fake_cnt = 0
        sizes = []
        qualities = []
        for p in sorted(bench_in.glob("*.jpg")):
            res = normalize_id_photo(p, bench_out / p.name, target_wh=(358, 441), dpi=300, max_kb=60)
            if res.status == "PASS":
                pass_cnt += 1
            if res.is_fake_jpg:
                fake_cnt += 1
            sizes.append(res.out_size_bytes / 1024)
            qualities.append(res.chosen_quality)
        elapsed = time.perf_counter() - t0

        print("=== SELF TEST ALL PASSED ===")
        print(f"Case 1 (fake JPG PNG->JPEG 300DPI): orig={r1.orig_size_bytes/1024:.1f}KB -> out={r1.out_size_bytes/1024:.1f}KB, dpi={r1.out_jfif_dpi}, q={r1.chosen_quality}")
        print(f"Case 2 (lossless 18B APP0 inject):  stripped={len(stripped)}B -> patched={len(patched)}B (+{len(patched)-len(stripped)}B), dpi={read_jfif_dpi(patched)}")
        print(f"Case 3 (480x640 high-freq <=60KB / <=35KB): orig={r3_60.orig_size_bytes/1024:.1f}KB -> 60KB={r3_60.out_size_bytes/1024:.1f}KB(q={r3_60.chosen_quality}) | 35KB={r3_35.out_size_bytes/1024:.1f}KB(q={r3_35.chosen_quality})")
        print(f"Benchmark (100 photos, 20 fake JPG): pass={pass_cnt}/100, fake_caught={fake_cnt}/20, elapsed={elapsed:.3f}s ({elapsed*10:.1f}ms/photo), avg_out={sum(sizes)/len(sizes):.1f}KB, max_out={max(sizes):.1f}KB, avg_q={sum(qualities)/len(qualities):.1f}")


if __name__ == "__main__":
    run_tests()
