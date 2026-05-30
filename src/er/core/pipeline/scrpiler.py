from er.utils.console import console
from er.utils.instructions import (
    Instruction,
    assemble_one_inst,
    byte_slice,
    fix_offset,
    h,
    parse_data,
    string,
    u8,
    u16,
    u32,
)
from er.utils.binary import BinaryReader
from er.utils.fs import PathLike, collect_files, to_path
from er.utils.misc import read_json, write_json


FIX_INST_MAP = {
    "04 00 00": [0],  # 修复跳转指令的第0个参数(u32绝对偏移)
    "04 02 00": [0],  # 修复跳转指令的第0个参数(u32绝对偏移)
}

INST_MAP = {
    h("04 08 00"): [u8.repeat(4), u16.repeat(2)], # 绝对
    h("04 02 00"): [u32], # 绝对
    h("04 00 00"): [u32], # 绝对
    h("04 05 00"): [string], # 绝对
    h("04 06 00"): [string], # 绝对
    h("00 5F 02"): [string], # 绝对，文本
    h("00 E8 03 00 04 00"): [string, byte_slice.args(18)],
    h("00 2F 01 00 02 00 00 01 00 00 08 00"): [string],
    h("00 C8 00 00"): [u16, string], # 绝对，选项
    h("00 69 00"): [u8, u16], # 绝对
    h("00 65 00"): [byte_slice.args(9)], # 绝对
    h("00 66 00"): [byte_slice.args(6)], # 绝对
    h("00 68 00"): [byte_slice.args(9)], # 绝对
    h("00 20 03 00"): [byte_slice.args(20)],
    h("00 1C 0C 00 03 00 00 01 00 00"): [byte_slice.args(8), string],
    h("00 04 10 00 03 00 00 01 00 00") : [byte_slice.args(8), string],
    h("00 22 03 00 00 00 01 1B 01"): [],
    h("00 EB 03 00 00 00 01 37 01"): [],
    h("00 7D 05 00 00 00"): [],
    h("00 6A 00 01"): [u16],
    h("04 03 00"): [u32],
    h("04 07 00"): [],
    h("04 04 00"): [],
    h("00 79 05"): [],
    h("00 A4 06"): [],
    h("00 41 06 00 03 00 01"): [u16],
    h("00 42 06 00 03 00 01"): [u16],
    h("00 40 06"): [u32, u16],
}


def decompile(input_path: PathLike, output_path: PathLike) -> None:
    """反编译：将二进制文件转换为JSON"""
    input_root = to_path(input_path)
    output_root = to_path(output_path)
    files = collect_files(input_root)

    for file in files:
        reader = BinaryReader(file.read_bytes())

        insts = parse_data(
            {
                "file_name": str(file),
                "offset": 0,
            },
            reader,
            INST_MAP,
        )

        assert reader.is_eof()

        insts.append({
            "op": "",
            "offset": reader.tell(),
            "args": [],
        })

        # 保存为JSON
        rel_path = file.relative_to(input_root)
        out_file = output_root / f"{rel_path.as_posix()}.json"
        out_file.parent.mkdir(parents=True, exist_ok=True)

        write_json(out_file, insts)

    console.print(f"[OK] decompile 完成: {input_path} -> {output_path}", style="info")


def compile(input_path: PathLike, output_path: PathLike) -> None:
    """编译：将JSON转换回二进制文件"""
    input_root = to_path(input_path)
    output_root = to_path(output_path)
    files = collect_files(input_root, "json")

    for file in files:
        insts: list[Instruction] = read_json(file)

        # ========= 第一步：assemble instruction，计算新 offset =========
        old2new = {}  # old_offset -> new_offset
        cursor = 0

        for inst in insts:
            old_offset = inst["offset"]
            b = assemble_one_inst(inst)

            old2new[old_offset] = cursor
            cursor += len(b)

        # ========= 第二步：修复指令的偏移 =========
        insts = fix_offset(str(file), insts, old2new, FIX_INST_MAP)

        # ========= 第三步：assemble 修复过偏移的指令 =========
        new_blob = b"".join([assemble_one_inst(inst) for inst in insts])

        # 保存二进制文件
        rel_path = file.relative_to(input_root)
        out_file = output_root / rel_path.with_suffix("")
        out_file.parent.mkdir(parents=True, exist_ok=True)

        out_file.write_bytes(new_blob)

    console.print(f"[OK] compile 完成: {input_path} -> {output_path}", style="info")
