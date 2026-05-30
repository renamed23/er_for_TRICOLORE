import re
from pathlib import Path

from er.core.gal_json import GalJson
from er.utils.console import console
from er.utils.fs import PathLike, collect_files, to_path
from er.utils.instructions import Instruction
from er.utils.misc import ensure_str, read_json, write_json


def should_ignore(s: str) -> bool:
    if s is None:
        return True
    s = s.strip()
    if s == "":
        return True
    if s.isascii():
        return True
    if s.startswith("//"):
        return True
    return False


# 根据 INST_MAP 的配置，明确定义需要处理文本的指令及其 string 参数的索引位置
# 00 C8 00 00 的参数是 [u16, string]，所以 string 的索引是 1
# 00 5F 02    的参数是 [string]，所以 string 的索引是 0
TEXT_OP_CONFIG = {
    "00 C8 00 00": {"str_idx": 1, "is_select": False},
    "00 5F 02": {"str_idx": 0, "is_select": False},
}


def _extract_from_script(
    script_path: Path,
    gal_json: GalJson,
) -> None:
    """
    从单个脚本中提取可翻译条目。

    Args:
        script_path: 输入脚本路径。
        gal_json: 原文容器。

    Returns:
        None
    """
    insts: list[Instruction] = read_json(script_path)

    for index, inst in enumerate(insts):
        op = ensure_str(inst.get("op"))
        args = inst["args"]

        if op in TEXT_OP_CONFIG:
            cfg = TEXT_OP_CONFIG[op]
            str_idx = cfg["str_idx"]

            if len(args) <= str_idx:
                raise ValueError(f"0x{op} 参数不足: {script_path}:{index}")

            raw_message = ensure_str(args[str_idx])
            
            # 使用正则匹配末尾连续的控制符，如 \\r\\k 或 \\p\\k
            match = re.search(r"((?:\\[a-zA-Z]+)+)$", raw_message)
            if match:
                suffix = match.group(1)
                message = raw_message[:-len(suffix)]
            else:
                suffix = ""
                message = raw_message

            # 如果不符合提取条件（例如纯 ASCII 或空字符），则跳过
            if should_ignore(message):
                continue

            item: dict[str, object] = {"message": message}
            if suffix:
                item["suffix"] = suffix
                
            if cfg["is_select"]:
                item["is_select"] = True

            gal_json.add_item(item)


def _apply_translation_to_script(
    script_path: Path,
    gal_json: GalJson,
    output_root: Path,
    base_root: Path,
) -> None:
    """
    将译文应用到单个脚本。

    Args:
        script_path: 输入脚本路径。
        gal_json: 译文数据容器。
        output_root: 输出目录。
        base_root: 输入根目录，用于计算相对路径。

    Returns:
        None
    """
    insts: list[Instruction] = read_json(script_path)

    for index, inst in enumerate(insts):
        op = ensure_str(inst.get("op"))
        args = inst["args"]

        if op in TEXT_OP_CONFIG:
            cfg = TEXT_OP_CONFIG[op]
            str_idx = cfg["str_idx"]

            if len(args) <= str_idx:
                raise ValueError(f"0x{op} 参数不足: {script_path}:{index}")

            # 这里的提取检查必须与 _extract_from_script 严格保持对称
            # 只有当时被提取进去的文本，现在才会从 gal_json 中 pop 出来
            raw_message = ensure_str(args[str_idx])
            
            match = re.search(r"((?:\\[a-zA-Z]+)+)$", raw_message)
            if match:
                suffix_to_strip = match.group(1)
                message_to_check = raw_message[:-len(suffix_to_strip)]
            else:
                message_to_check = raw_message

            if should_ignore(message_to_check):
                continue

            item = gal_json.pop_next_item()
            
            # 还原译文，并将剥离的控制符重新拼接到末尾
            translated_message = ensure_str(item.get("message"))
            suffix = ensure_str(item.get("suffix", ""))
            args[str_idx] = translated_message + suffix

    output_path = output_root / script_path.relative_to(base_root)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    write_json(output_path, insts)


def extract(input_dir: PathLike, gal_json: GalJson) -> None:
    """
    提取目录下脚本文本到容器中。

    Args:
        input_dir: 反汇编后的脚本目录（json）。
        gal_json: 原文容器。

    Returns:
        None
    """
    source_root = to_path(input_dir)
    files = collect_files(source_root, "json")

    for file in files:
        _extract_from_script(file, gal_json)

    console.print(
        f"[OK] 文本提取完成: {source_root} ({len(files)} files, {gal_json.total_count()} items)",
        style="info",
    )


def apply(input_dir: PathLike, gal_json: GalJson, output_dir: PathLike) -> None:
    """
    将 GalJson 中的译文应用到原始脚本，新文件输出到新目录中

    Args:
        input_dir: 原始脚本目录（json）。
        gal_json: 译文容器。
        output_dir: 替换后脚本输出目录。

    Returns:
        None
    """
    source_root = to_path(input_dir)
    output_root = to_path(output_dir)

    files = collect_files(source_root, "json")
    gal_json.reset_cursor()

    for file in files:
        _apply_translation_to_script(
            script_path=file,
            gal_json=gal_json,
            output_root=output_root,
            base_root=source_root,
        )

    if not gal_json.is_ran_out():
        raise ValueError(
            "替换完成但仍有未消费译文条目："
            f"remaining={gal_json.remaining_count()}, consumed={gal_json.consumed_count()}, "
            f"total={gal_json.total_count()}"
        )

    console.print(
        f"[OK] 文本替换完成: {source_root} -> {output_root} ({len(files)} files)",
        style="info",
    )