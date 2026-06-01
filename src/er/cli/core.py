import os
import subprocess

from er.core import font_maker, text_hook
from er.core import config
from er.core.config import FEATURES
from er.core.gal_json import GalJson
from er.core.pipeline import exe_textract, packer, scrpiler, textract
from er.processor.mapping import ReplacementPoolBuilder
from er.utils import fs
from er.utils.console import console


def extract() -> None:
    """提取(extract)相关逻辑"""
    console.print("执行提取...", style="info")

    # 需要手动将 `a_` 开头的文件以及`sce01.sce` ~ `sce03.sce` 移动到script_pass
    # subprocess.run(
    #     "uv run external/sceplay_pak_tools.py unpack -i workspace/SCE00.PAK -o workspace/script",
    #     check=True,
    # )

    scrpiler.decompile("workspace/script", "workspace/raw")

    gal_json = GalJson()
    textract.extract("workspace/raw", gal_json)

    (
        gal_json
        .apply_fullwidth()
        .apply_mark_whitespace()
        .apply_remove_fullwidth_spaces()
        # .apply_transform(lambda s: s.replace("\\n", ""))
        # .apply_escape_backslashes()
        .apply_current_to_raw_fields()
        .apply_add_tags()
        .save_to_path("workspace/raw_json/game_text.json")
    )

    # exe_gal_json = GalJson()
    # exe_textract.extract("workspace/anos3_raw.exe", exe_gal_json)
    # exe_gal_json.save_to_path("workspace/raw_json/exe_text.json")

    console.print("提取完成", style="info")


def replace(check: bool = True) -> None:
    """替换(replace)相关逻辑"""
    console.print("执行替换...", style="info")

    # exe_gal_json = GalJson.load_from_path("workspace/translated_json/exe_text.json")
    gal_json = GalJson.load_from_path("workspace/translated_json/game_text.json")
    gal_json.apply_remove_tags()

    if check:
        (
            gal_json
            .check_pua_characters()
            .check_korean_characters()
            .check_japanese_characters()
            .check_duplicate_quotes()
            .check_length_discrepancy()
            .check_quote_consistency()
            .check_invisible_characters()
            .check_forbidden_words()
            .check_empty_translation()
            # .check_unpaired_quotes()
            # .check_max_text_len(28 * 4)
            # .check_per_line_limit()
            # .check_font_glyphs("assets/font/ZiYueYingYinSong-2.ttf")
            .ok_or_print_error_and_exit()
        )

    (
        gal_json
        # .apply_unescape_backslashes()
        .apply_restore_whitespace()
        .apply_replace_rare_characters()
        .apply_replace_nested_brackets()
        .apply_replace_quotation_marks()
        .apply_map_gbk_unsupported_chars()
        .apply_fullwidth()
    )

    pool = (
        ReplacementPoolBuilder()
        .exclude_from_gal_text(gal_json)
        # .exclude_from_gal_text(exe_gal_json)
        .build()
    )
    gal_json.apply_mapping(pool)
    # exe_gal_json.apply_mapping(pool)
    pool.save_mapping_to_path("workspace/generated/mapping.json")

    # if check:
    #     exe_gal_json.check_keep_len_limit().ok_or_print_error_and_exit()

    # font_maker.make_font(
    #     "assets/font/ZiYueYingYinSong-2.ttf",
    #     "workspace/generated/font/render_font.ttf",
    #     gal_json.get_all_chars(),
    #     CONFIG["FONT_FACE"],
    #     pool.dump_mapping()["mapping"],  # type: ignore
    # )

    textract.apply("workspace/raw", gal_json, "workspace/generated/translated")

    fs.copy_entry("assets/exe", "workspace/generated/exe", overwrite=True)
    # exe_textract.apply("assets/exe/p_girl_chs.exe", exe_gal_json, "workspace/generated/exe/p_girl_chs.exe")

    fs.copy_entry("workspace/script_pass", "workspace/generated/script", overwrite=True)
    scrpiler.compile("workspace/generated/translated", "workspace/generated/script")

    subprocess.run(
        "uv run external/sceplay_pak_tools.py pack -i workspace/generated/script -o workspace/generated/dist/SCE00_CHS.PAK",
        check=True,
    )

    fs.merge_dir("workspace/generated/exe", "workspace/generated/dist", overwrite=True)
    # fs.merge_dir("assets/dist_extra", "workspace/generated/dist", overwrite=True)
    config.generate_config_files()

    fs.merge_dir("assets/raw_text", "workspace/generated/raw_text", overwrite=True)
    fs.merge_dir(
        "assets/translated_text", "workspace/generated/translated_text", overwrite=True
    )

    text_hook.TextHookBuilder(os.environ["TEXT_HOOK_PROJECT_PATH"]).build(
        FEATURES, panic="immediate-abort", output_name="TRICOLORE_CHS.DLL"
    )

    console.print("替换完成", style="info")


def fix_translated() -> None:
    """修复翻译JSON(fix_translated)的逻辑"""
    gal_json = GalJson.load_from_path("workspace/translated_json/game_text.json")
    (
        gal_json
        .apply_fullwidth()
        .apply_replace_standard_quotes()
        .apply_align_leading_whitespace()
        .apply_align_brackets_closure()
        .save_to_path("workspace/translated_json/game_text.json")
    )
