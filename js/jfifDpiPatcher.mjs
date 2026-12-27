/**
 * jfifDpiPatcher.mjs — 浏览器 / Node 零依赖 JPEG 魔数校验与 JFIF APP0 300DPI 二进制写入器
 *
 * 解决 HTML5 Canvas `canvas.toBlob("image/jpeg", q)` 导出文件默认缺少 300DPI JFIF 头的问题，
 * 纯前端内存字节操作，无需上传服务器即可输出满足学籍/考务系统校验的标准 300DPI JPEG。
 *
 * MIT + NO CLAUDE License (MITNC-1.0) — https://gitee.com/xuejipaizhao/jfif-300dpi-photo-checker
 */

/**
 * 通过文件前 12 字节魔数识别真实图片格式，防止“改后缀假 JPG”蒙混过关。
 * @param {Uint8Array} bytes
 * @returns {"JPEG"|"PNG"|"WEBP"|"GIF"|"BMP"|"UNKNOWN"}
 */
export function detectRealFormat(bytes) {
  if (!bytes || bytes.length < 12) return "UNKNOWN";
  if (bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff) return "JPEG";
  if (
    bytes[0] === 0x89 && bytes[1] === 0x50 && bytes[2] === 0x4e && bytes[3] === 0x47 &&
    bytes[4] === 0x0d && bytes[5] === 0x0a && bytes[6] === 0x1a && bytes[7] === 0x0a
  ) {
    return "PNG";
  }
  if (
    bytes[0] === 0x52 && bytes[1] === 0x49 && bytes[2] === 0x46 && bytes[3] === 0x46 &&
    bytes[8] === 0x57 && bytes[9] === 0x45 && bytes[10] === 0x42 && bytes[11] === 0x50
  ) {
    return "WEBP";
  }
  if (bytes[0] === 0x47 && bytes[1] === 0x49 && bytes[2] === 0x46 && bytes[3] === 0x38) return "GIF";
  if (bytes[0] === 0x42 && bytes[1] === 0x4d) return "BMP";
  return "UNKNOWN";
}

/**
 * 构造标准 18 字节 JFIF 1.02 APP0 段（Units=1 表示 DPI）。
 * @param {number} dpi
 * @returns {Uint8Array}
 */
export function buildJfifApp0Segment(dpi = 300) {
  const seg = new Uint8Array(18);
  const view = new DataView(seg.buffer);
  view.setUint16(0, 0xffe0, false); // APP0 Marker
  view.setUint16(2, 16, false);     // Length = 16
  seg.set([0x4a, 0x46, 0x49, 0x46, 0x00], 4); // "JFIF\0"
  seg[9] = 1;  // Major version 1
  seg[10] = 2; // Minor version 2
  seg[11] = 1; // Units: 1 = dots per inch
  view.setUint16(12, dpi, false);   // Xdensity
  view.setUint16(14, dpi, false);   // Ydensity
  seg[16] = 0; // Xthumbnail
  seg[17] = 0; // Ythumbnail
  return seg;
}

/**
 * 读取 JPEG 中的 JFIF APP0 DPI，找不到则返回 null。
 * @param {Uint8Array} bytes
 * @returns {{ xdpi: number, ydpi: number } | null}
 */
export function readJfifDpi(bytes) {
  if (!bytes || bytes.length < 20 || bytes[0] !== 0xff || bytes[1] !== 0xd8) return null;
  let pos = 2;
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  while (pos + 4 <= bytes.length) {
    if (bytes[pos] !== 0xff) break;
    let marker = bytes[pos + 1];
    while (marker === 0xff && pos + 2 < bytes.length) {
      pos += 1;
      marker = bytes[pos + 1];
    }
    if (marker === 0xda || marker === 0xd9) break;
    const segLen = view.getUint16(pos + 2, false);
    const segEnd = pos + 2 + segLen;
    if (segEnd > bytes.length) break;
    if (marker === 0xe0 && segLen >= 16) {
      if (
        bytes[pos + 4] === 0x4a && bytes[pos + 5] === 0x46 &&
        bytes[pos + 6] === 0x49 && bytes[pos + 7] === 0x46 && bytes[pos + 8] === 0x00
      ) {
        const units = bytes[pos + 11];
        const xd = view.getUint16(pos + 12, false);
        const yd = view.getUint16(pos + 14, false);
        if (units === 1) return { xdpi: xd, ydpi: yd };
        if (units === 2) return { xdpi: Math.round(xd * 2.54), ydpi: Math.round(yd * 2.54) };
        return null;
      }
    }
    pos = segEnd;
  }
  return null;
}

/**
 * 无损向 JPEG 二进制流写入指定 DPI（原地覆写已有 JFIF APP0，或在 SOI 后注入新段）。
 * @param {Uint8Array} jpegBytes
 * @param {number} dpi
 * @returns {Uint8Array}
 */
export function patchJfifDpi(jpegBytes, dpi = 300) {
  if (detectRealFormat(jpegBytes) !== "JPEG") {
    throw new Error("输入不是合法 JPEG 二进制流");
  }
  // 若 SOI 后紧跟 JFIF APP0，直接原地修改单位和密度
  if (
    jpegBytes.length >= 20 &&
    jpegBytes[2] === 0xff && jpegBytes[3] === 0xe0 &&
    jpegBytes[6] === 0x4a && jpegBytes[7] === 0x46 &&
    jpegBytes[8] === 0x49 && jpegBytes[9] === 0x46 && jpegBytes[10] === 0x00
  ) {
    const out = new Uint8Array(jpegBytes);
    const view = new DataView(out.buffer);
    out[13] = 1;
    view.setUint16(14, dpi, false);
    view.setUint16(16, dpi, false);
    return out;
  }
  // 否则在 SOI (FF D8) 之后插入 18 字节 JFIF APP0 段
  const app0 = buildJfifApp0Segment(dpi);
  const out = new Uint8Array(jpegBytes.length + app0.length);
  out.set(jpegBytes.subarray(0, 2), 0);
  out.set(app0, 2);
  out.set(jpegBytes.subarray(2), 2 + app0.length);
  return out;
}
