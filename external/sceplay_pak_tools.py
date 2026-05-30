#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
pak_tool_strict.py - 严格精简版（ASCII 文件名、简洁 CLI）

用法举例：
  解包: python pak_tool_strict.py unpack -i input.pak -o out_dir
  打包: python pak_tool_strict.py pack   -i in_dir    -o output.pak

PAK 格式（与 C# PakOpener 对齐）：
  0..3    : signature = 0x70 0x61 0x6B 0x00  ('pak\\0')
  4..7    : u32 little-endian: file_count (len)
  8..(8 + len*0x18 -1) : len * 0x18 bytes: filenames，每项以 0x00 结尾并填充到 0x18
  接着 len * 4 : sizes（每项 u32 little-endian）
  接着 len * 4 : offsets（每项 u32 little-endian，绝对偏移）
  接着文件内容区（通常按 offsets 连续排列）
严格要求：不允许文件名非 ASCII、条目越界、不连续或偏移为 0xFFFFFFFF。
"""
import argparse
import os
import struct
import sys
from pathlib import Path
from typing import List, Tuple

SIGNATURE = b'\x70\x61\x6b\x00'  # 'pak\\0'
FNAME_SIZE = 0x18  # 24
UINT32 = struct.Struct('<I')


def read_cstring_ascii(raw: bytes) -> str:
    """严格 ASCII 解码，遇到非法字节抛出 UnicodeDecodeError"""
    raw = raw.split(b'\x00', 1)[0]
    return raw.decode('ascii')  # strict


def process_snr_data(data: bytes) -> bytes:
    """
    处理 .snr 特殊数据（按你范本逻辑）
    格式：0..3 = 53 4E 52 1A, 4..7 = data_length (u32 le), 8..11 = original_param (u32 le)
    处理：计算 esi/eax 变换并对后续 data_length 范围内每 4 字节减去 esi（保留前 12 字节）
    """
    if len(data) < 12:
        raise ValueError("SNR 数据长度不足，至少 12 字节")
    if data[:4] != b'\x53\x4E\x52\x1A':
        raise ValueError("SNR 数据签名不匹配")
    data_length = int.from_bytes(data[4:8], 'little')
    original_param = int.from_bytes(data[8:12], 'little')
    esi = original_param & 0xFFFFFFFF
    eax = (esi << 0xC) | esi
    eax = (eax << 0xB) & 0xFFFFFFFF
    esi ^= eax
    result = bytearray(data)
    start = 12
    end = start + data_length
    # 防越界：只处理在实际长度内的部分
    end = min(end, len(result))
    for i in range(start, end, 4):
        if i + 4 <= len(result):
            cur = int.from_bytes(result[i:i+4], 'little')
            newv = (cur - esi) & 0xFFFFFFFF
            result[i:i+4] = newv.to_bytes(4, 'little')
    return bytes(result)


def unpack(arc_path: str, out_dir: str):
    p = Path(arc_path)
    if not p.is_file():
        raise SystemExit("错误：输入文件不存在")
    data = p.read_bytes()
    if len(data) < 8:
        raise SystemExit("错误：文件太小，无法识别为有效 PAK。")
    if data[:4] != SIGNATURE:
        raise SystemExit("错误：signature 校验失败（不是 PAK）。")
    count = UINT32.unpack_from(data, 4)[0]
    if count < 0 or count > 10_000_000:
        raise SystemExit(f"错误：不合理的文件数量：{count}")
    names_offset = 8
    names_block_size = count * FNAME_SIZE
    sizes_offset = names_offset + names_block_size
    offsets_offset = sizes_offset + count * 4
    header_size = offsets_offset + count * 4
    if len(data) < header_size:
        raise SystemExit("错误：包被截断，无法读取完整头部。")
    names = []
    for i in range(count):
        raw = data[names_offset + i *
                   FNAME_SIZE: names_offset + (i+1)*FNAME_SIZE]
        try:
            name = read_cstring_ascii(raw)
        except UnicodeDecodeError:
            raise SystemExit(f"错误：第 {i} 个文件名包含非 ASCII 字节，严格模式下不允许。")
        if name == "":
            raise SystemExit(f"错误：第 {i} 个文件名为空。")
        names.append(name)
    sizes = [UINT32.unpack_from(data, sizes_offset + i*4)[0]
             for i in range(count)]
    offsets = [UINT32.unpack_from(data, offsets_offset + i*4)[0]
               for i in range(count)]
    # 不允许 0xFFFFFFFF（严格）
    for i, off in enumerate(offsets):
        if off == 0xFFFFFFFF:
            raise SystemExit(f"错误：第 {i} 个文件偏移为 0xFFFFFFFF（被标记为删除），严格模式下不允许。")
    total_len = len(data)
    file_items: List[Tuple[int, int, str]] = []
    for i in range(count):
        so = offsets[i]
        sz = sizes[i]
        name = names[i]
        if so + sz > total_len or so < header_size:
            raise SystemExit(
                f"错误：文件条目 {i} ({name}) 越界：offset={so}, size={sz}, filelen={total_len}")
        file_items.append((so, sz, name))
    # 校验连续性（严格要求无间隙，按 offset 升序）
    # 先按 offsets 排序并确保和原顺序一致（理论上索引应对应）
    # 检查 offsets 是否严格递增并连续
    for idx in range(len(file_items)-1):
        cur_end = file_items[idx][0] + file_items[idx][1]
        next_start = file_items[idx+1][0]
        if cur_end != next_start:
            raise SystemExit(
                f"错误：文件条目不连续：第 {idx} 个文件结束于 {cur_end}，下一个开始于 {next_start}")
    last_end = file_items[-1][0] + file_items[-1][1]
    if last_end != total_len:
        raise SystemExit(f"错误：最后一个文件结束位置 {last_end} 与包长度 {total_len} 不匹配")
    # 写出
    outp = Path(out_dir)
    outp.mkdir(parents=True, exist_ok=True)
    for idx, (so, sz, name) in enumerate(file_items):
        out_path = outp / name
        out_path.parent.mkdir(parents=True, exist_ok=True)
        chunk = data[so:so+sz]
        if name.lower().endswith('.snr'):
            try:
                chunk = process_snr_data(chunk)
            except Exception as e:
                raise SystemExit(f"错误：处理 {name} 的 SNR 数据时失败: {e}")
        out_path.write_bytes(chunk)
        print(f"[{idx+1}/{count}] 写出: {out_path} ({sz} bytes)")
    print("解包完成。")


def pack(input_dir: str, out_path: str):
    inp = Path(input_dir)
    if not inp.is_dir():
        raise SystemExit("错误：输入目录不存在或不是目录。")
    # 非递归读取目录内所有文件（仅顶层），按文件名字典序
    files = sorted([p for p in inp.iterdir() if p.is_file()])
    if not files:
        raise SystemExit("错误：目录中没有文件可打包。")
    # 验证 ASCII 文件名并收集
    entries: List[Tuple[str, bytes]] = []
    for p in files:
        name = p.name
        try:
            rawname = name.encode('ascii')
        except UnicodeEncodeError:
            raise SystemExit(f"错误：文件名包含非 ASCII 字符，无法打包：{name}")
        if len(rawname) >= FNAME_SIZE:
            raise SystemExit(f"错误：文件名字节长度必须 < {FNAME_SIZE}，但 {name} 太长。")
        content = p.read_bytes()
        entries.append((name, content))
    count = len(entries)
    names_block = bytearray()
    for name, _ in entries:
        b = name.encode('ascii')
        names_block.extend(b)
        names_block.extend(b'\x00' * (FNAME_SIZE - len(b)))
    sizes_block = bytearray()
    offsets_block = bytearray()
    header_size = 8 + count * FNAME_SIZE + count*4 + count*4
    # 计算 offsets（绝对偏移）
    cur = header_size
    for _, content in entries:
        sizes_block.extend(UINT32.pack(len(content)))
        offsets_block.extend(UINT32.pack(cur))
        cur += len(content)
    # 严格：不允许 0xFFFFFFFF 出现（自然不会出现）
    out = bytearray()
    out.extend(SIGNATURE)
    out.extend(UINT32.pack(count))
    out.extend(names_block)
    out.extend(sizes_block)
    out.extend(offsets_block)
    for _, content in entries:
        out.extend(content)
    outpath = Path(out_path)
    outpath.parent.mkdir(parents=True, exist_ok=True)
    outpath.write_bytes(out)
    print(f"打包完成: {out_path} (total {len(out)} bytes)")
    print(f"file_count={count}")


def main():
    ap = argparse.ArgumentParser(
        description="pak_tool_strict - 严格版 (ASCII 文件名)")
    sub = ap.add_subparsers(dest='cmd', required=True)
    ap_unpack = sub.add_parser('unpack', help='解包（严格）')
    ap_unpack.add_argument('-i', '--input', required=True, help='输入 PAK 文件')
    ap_unpack.add_argument('-o', '--out', required=True, help='输出目录')
    ap_pack = sub.add_parser('pack', help='打包（strict, 非递归）')
    ap_pack.add_argument('-i', '--input', required=True, help='输入目录（仅顶层文件）')
    ap_pack.add_argument('-o', '--out', required=True, help='输出 PAK 文件')
    args = ap.parse_args()
    if args.cmd == 'unpack':
        unpack(args.input, args.out)
    elif args.cmd == 'pack':
        pack(args.input, args.out)


if __name__ == '__main__':
    main()
