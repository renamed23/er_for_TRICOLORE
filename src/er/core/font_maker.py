from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont

from er.utils.fs import PathLike, to_path


def make_font(
    src_path: PathLike,
    dst_path: PathLike,
    used_chars: set[str],
    font_face: str,
    mapping: dict[str, str],
):
    """
    生成字体的函数：
    1. 从 src_path 中读取字体，修改 Face name。
    2. 核心逻辑：将 mapping.keys() 的编码映射到 mapping.values() 的字形上。
    3. 允许 mapping.keys() 在原字体中缺失，但 mapping.values() 必须存在。
    4. 最终只保留 used_chars 和 mapping.keys() 所需的最小子集。

    Args:
        src_path: 原始字体路径。
        dst_path: 输出字体路径。
        used_chars: 使用的字符的合集。
        font_face: 需要修改的Face name。
        mapping: 字形映射。
    """
    src_font_path = to_path(src_path)
    dst_font_path = to_path(dst_path)

    dst_font_path.parent.mkdir(parents=True, exist_ok=True)

    # 1. 加载字体
    font = TTFont(src_font_path)

    # 修改 Face Name
    name_table = font["name"]
    for record in name_table.names:
        if record.nameID in (1, 3, 4, 6, 16):
            if record.platformID == 3:  # Windows
                record.string = font_face.encode("utf_16_be")
            elif record.platformID == 1:  # Mac
                try:
                    record.string = font_face.encode("mac_roman")
                except UnicodeEncodeError:
                    record.string = font_face.encode("ascii", "ignore")
            elif record.platformID == 0:  # Unicode
                record.string = font_face.encode("utf_16_be")

    # 2. 检查必要字符是否存在
    cmap = font.getBestCmap()
    assert cmap is not None
    required_source_chars = (used_chars - set(mapping.keys())) | set(mapping.values())
    missing_chars = [c for c in required_source_chars if ord(c) not in cmap]

    if missing_chars:
        raise ValueError(f"字体中缺少必要的源字符字形: {missing_chars}")

    # 3. 强行重写映射关系
    # 我们先获取目标字形的名称（Glyph Name），因为 cmap 最终映射的是名称
    for table in font["cmap"].tables:
        if table.isUnicode():
            for k, v in mapping.items():
                k_ord = ord(k)
                v_ord = ord(v)
                # 无论原字体有没有 k_ord，都直接强行指向 v_ord 的字形名称
                glyph_name = table.cmap.get(v_ord)
                if glyph_name:
                    table.cmap[k_ord] = glyph_name
                else:
                    raise ValueError(f"无法找到字符 '{v}' 的字形名称")

    # 4. 执行子集化
    # 这里的保留列表必须包含：
    # - used_chars: 实际要显示出来的字符
    # - mapping.keys(): 已经被我们“掰弯”指向新字形的替身字符
    chars_to_keep = "".join(used_chars | set(mapping.keys()))

    options = Options()
    subsetter = Subsetter(options)
    subsetter.populate(text=chars_to_keep)
    subsetter.subset(font)

    # 5. 保存
    font.save(dst_font_path)
