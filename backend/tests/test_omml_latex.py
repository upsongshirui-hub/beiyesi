"""OMML → LaTeX（T1.3）。

T1.3 要求"公式统一为 **LaTeX 单一真源**"。改造前平台手里只有 OMML 原文、
MathML（还得靠本机装的 Microsoft Office 的 XSLT）和一棵结构转储，**没有 LaTeX**，
于是发布课件时只能回退到"线性文本"，KaTeX 渲染不出来；而且那条 XSLT 路径在没装
Office 的机器上直接失效。
"""
import pytest

from lxml import etree as ET

from app.omml_latex import MATH_NS, omml_to_latex
from app.source_parser import parse_docx

from test_source_parser import docx


def omml(inner: str):
    return ET.fromstring(f'<m:oMath xmlns:m="{MATH_NS}">{inner}</m:oMath>')


def latex(inner: str):
    return omml_to_latex(omml(inner))


def run(text: str):
    return f"<m:r><m:t>{text}</m:t></m:r>"


def test_fraction_subscript_superscript_and_radical():
    assert latex(f"<m:f><m:num>{run('a')}</m:num><m:den>{run('b')}</m:den></m:f>") == (r"\frac{a}{b}", True)
    assert latex(f"<m:sSup><m:e>{run('x')}</m:e><m:sup>{run('2')}</m:sup></m:sSup>") == ("x^{2}", True)
    assert latex(f"<m:sSub><m:e>{run('a')}</m:e><m:sub>{run('n')}</m:sub></m:sSub>") == ("a_{n}", True)
    assert latex(f"<m:sSubSup><m:e>{run('x')}</m:e><m:sub>{run('i')}</m:sub>"
                 f"<m:sup>{run('2')}</m:sup></m:sSubSup>") == ("x_{i}^{2}", True)
    assert latex(f"<m:rad><m:radPr/><m:deg/><m:e>{run('x+1')}</m:e></m:rad>") == (r"\sqrt{x+1}", True)
    assert latex(f"<m:rad><m:radPr/><m:deg>{run('3')}</m:deg><m:e>{run('x')}</m:e></m:rad>") == \
        (r"\sqrt[3]{x}", True)


def test_large_operators_delimiters_and_functions():
    nary = ('<m:nary><m:naryPr><m:chr m:val="\u2211"/><m:limLoc m:val="undOvr"/></m:naryPr>'
            f"<m:sub>{run('i=1')}</m:sub><m:sup>{run('n')}</m:sup><m:e>{run('x')}</m:e></m:nary>")
    assert latex(nary) == (r"\sum_{i=1}^{n} x", True)
    integral = ('<m:nary><m:naryPr><m:chr m:val="\u222b"/></m:naryPr>'
                f"<m:sub>{run('0')}</m:sub><m:sup>{run('1')}</m:sup><m:e>{run('f')}</m:e></m:nary>")
    assert latex(integral)[0] == r"\int_{0}^{1} f"
    bracket = ('<m:d><m:dPr><m:begChr m:val="("/><m:endChr m:val=")"/></m:dPr>'
               f"<m:e>{run('a+b')}</m:e></m:d>")
    assert latex(bracket) == (r"\left( a+b \right)", True)
    function = ('<m:func><m:fName><m:r><m:t>sin</m:t></m:r></m:fName>'
                f"<m:e>{run('x')}</m:e></m:func>")
    assert latex(function) == (r"\sin x", True)


def test_symbols_greek_accents_overline_and_matrix():
    assert latex(run("α ≤ β")) == (r"\alpha \le \beta", True)
    assert latex(run("x²+y³")) == ("x^{2}+y^{3}", True)
    accent = ('<m:acc><m:accPr><m:chr m:val="\u0302"/></m:accPr>'
              f"<m:e>{run('x')}</m:e></m:acc>")
    assert latex(accent) == (r"\hat{x}", True)
    overline = ('<m:bar><m:barPr><m:pos m:val="top"/></m:barPr>'
                f"<m:e>{run('x')}</m:e></m:bar>")
    assert latex(overline) == (r"\overline{x}", True)
    matrix = (f"<m:m><m:mr><m:e>{run('a')}</m:e><m:e>{run('b')}</m:e></m:mr>"
              f"<m:mr><m:e>{run('c')}</m:e><m:e>{run('d')}</m:e></m:mr></m:m>")
    assert latex(matrix) == (r"\begin{matrix}a & b \\ c & d\end{matrix}", True)


def test_an_unknown_construct_is_reported_instead_of_guessed():
    """不许编一个可能错的命令：不认识就如实报告，让调用方标记待复核。"""
    text, supported = latex(f"<m:preSubSup><m:e>{run('x')}</m:e></m:preSubSup>")
    assert supported is False
    assert text == "x", "退化时只线性化文本，不猜命令"
    assert latex("<m:r><m:t>   </m:t></m:r>") == ("", False)


def test_word_cases_keep_invisible_right_delimiter_and_skip_matrix_properties():
    matrix = '<m:m><m:mPr><m:baseJc m:val="center"/></m:mPr>' + f'<m:mr><m:e>{run("1")}</m:e><m:e>{run("x")}</m:e></m:mr></m:m>'
    value, supported = latex('<m:d><m:dPr><m:begChr m:val="{"/><m:endChr m:val=""/></m:dPr><m:e>' + matrix + '</m:e></m:d>')
    assert supported
    assert value == r'\left\{ \begin{matrix}1 & x\end{matrix} \right.'


def test_word_nested_underbrace_labels_do_not_duplicate_subscripts():
    base = f'<m:sSubSup><m:e>{run("σ")}</m:e><m:sub>{run("i")}</m:sub><m:sup>{run("2")}</m:sup></m:sSubSup>'
    inner = f'<m:limLow><m:e>{base}</m:e><m:lim>{run("⏟")}</m:lim></m:limLow>'
    value, supported = latex(f'<m:limLow><m:e>{inner}</m:e><m:lim>{run("总风险")}</m:lim></m:limLow>')
    assert supported
    assert value == r'{\underbrace{\sigma _{i}^{2}}}_{\text{总风险}}'


def test_a_word_formula_becomes_latex_in_the_parsed_source():
    body = ("<w:p><m:oMath><m:f><m:num>" + run("a") + "</m:num><m:den>" + run("b") +
            "</m:den></m:f></m:oMath></w:p>")
    source = parse_docx(docx(body), "math.docx")
    entries = [item for block in source.blocks for item in (block.payload.get("native_math") or [])]
    assert entries, "公式必须被识别成原生公式"
    assert entries[0]["latex"] == r"\frac{a}{b}"
    assert entries[0]["latex_supported"] is True
    # 关键：待复核与否现在看 **LaTeX**，而不是"有没有 MathML"——后者要装 Office 才有。
    assert not any(block.needs_review for block in source.blocks)


def test_an_unconvertible_formula_is_flagged_and_warned_about():
    body = ("<w:p><m:oMath><m:preSubSup><m:e>" + run("x") + "</m:e></m:preSubSup>"
            "</m:oMath></w:p>")
    source = parse_docx(docx(body), "odd.docx")
    assert any(block.needs_review for block in source.blocks), "转不出来就必须标成待复核"
    assert any("未能转成 LaTeX" in warning for warning in source.warnings), "要给教师校验提示"


def test_a_symbol_separator_survives_the_per_run_strip():
    """真实教材（第 6 章样张）暴露的缺陷。

    符号表里的 `\\times ` 带**有效**尾空格，但逐 run 处理（`m:r` 分支）会 `.strip()` 把它
    吃掉 → 产出 `\\timesS` / `\\cdotmax` 这种 LaTeX，前端 KaTeX 直接渲染失败。
    样张 802 个公式里多处踩中，合成页永远测不出来。
    """
    assert latex(run("y=T×S×I")) == (r"y=T\times S\times I", True)
    assert latex(run("a·max")) == (r"a\cdot max", True)
    assert latex(run("a≥w")) == (r"a\ge w", True)


def test_the_separator_fix_does_not_chop_command_names():
    """修分隔时**不能**按"命令后紧跟字母"去猜：那样会把 `\\frac` 切成 `\\fra c`。

    这是我在真实素材上先犯过的错——所以这里用分数把"命令名完整"钉住。
    """
    fraction = f"<m:f><m:num>{run('a')}</m:num><m:den>{run('b')}</m:den></m:f>"
    assert latex(fraction) == (r"\frac{a}{b}", True)
    # latex() 自带一层 <m:oMath>，所以这里直接给 m:f，不能再套 omml()
    assert latex(f"<m:f><m:num>{run('1')}</m:num><m:den>{run('k')}</m:den></m:f>") \
        == (r"\frac{1}{k}", True)


def test_variant_greek_and_script_letters_from_real_textbooks_become_latex():
    """样张里手打的是变体希腊字母与手写体字母（ϕ U+03D5、ℓ U+2113）。

    它们原样落进 LaTeX 就是渲染失败——公式单一真源就断了。
    """
    for text, command in (("ϕ_{k1}", r"\phi"), ("ℓ_{t}", r"\ell"), ("ϑ", r"\vartheta"),
                          ("ℝ", r"\mathbb{R}")):
        result, supported = latex(run(text))
        assert supported is True
        assert command in result, (text, result)
        assert text[0] not in result, f"原始字符不该留在 LaTeX 里：{text!r} → {result!r}"


def test_invisible_math_operators_do_not_leak_into_latex():
    result, _ = latex(run("f\u2061(x)"))
    assert "\u2061" not in result and "\u2062" not in result


def test_cjk_inside_math_is_wrapped_in_text():
    """真实教材会在公式里写中文（如 `\\left( 存在单位根，非平稳 \\right)`）。

    数学模式里的裸中文在 LaTeX 里是**语法错误**，必须包进 `\\text{}`。
    """
    result, supported = latex(run("H_{0}:ϕ=0(存在单位根)"))
    assert supported is True
    assert r"\text{存在单位根}" in result
    assert "存" not in result.replace(r"\text{存在单位根}", ""), "裸中文不该留在数学模式里"


def test_zero_width_and_format_characters_are_stripped():
    """样张里出现过 `\\sum_{k}^{\\u200b}`：源文档拿零宽空格当 n 元算子的上限。

    这类字符在排版时不可见，落进 LaTeX 就是无法解析的杂字符。
    """
    result, _ = latex(run("x\u200b+y\u2060+z\ufeff"))
    for invisible in ("\u200b", "\u2060", "\ufeff"):
        assert invisible not in result


def test_the_published_formula_prefers_latex_over_the_structure_dump():
    from app.course_publication import _formula
    content = {"native_math": [{"latex": r"\frac{a}{b}", "structure": {"type": "f", "text": "ab"}}]}
    assert _formula(content) == r"\frac{a}{b}"
    # 没有 LaTeX 时才退回结构表达式（保底不丢信息）。
    assert _formula({"native_math": [{"structure": {"type": "r", "text": "x"}}]}) == "x"
