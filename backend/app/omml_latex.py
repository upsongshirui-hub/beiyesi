"""OMML（Word 原生公式）→ LaTeX，纯 Python，不依赖本机安装的 Office。

## 为什么需要它

T1.3 要求"公式统一为 **LaTeX 单一真源**"。改造前平台拿到的是 OMML 原文、
MathML（借本机 Microsoft Office 的 `OMML2MML.XSL`）和一棵结构转储，
**唯独没有 LaTeX** —— 于是发布课件时 `_formula()` 只能回退到"线性文本"，
KaTeX 渲染不出来。而且那条 XSLT 路径在没装 Office 的机器上直接失效。

## 设计取舍

- **返回 (latex, supported)**：`supported=False` 表示遇到了本模块还不认识的
  结构。调用方据此把该公式标成 `needs_review`，并在界面上给出校验提示——
  这比悄悄产出一段错的 LaTeX 好得多（"渲染失败有校验提示"是 T1.3 的验收）。
- **不猜**：未知结构退化为把内部文本线性化，而不是编一个可能错的命令。
- 覆盖教学教材里真正会出现的构造：分式、上下标、根式、大型运算符（∑/∫）、
  定界符、函数名、重音、上划线/下划线、矩阵、方程组、上下极限、边框。
"""
from __future__ import annotations

import re
from typing import Any

MATH_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"

# Unicode 数学符号 → LaTeX。教材里手打的多是这些字符，而不是 OMML 结构。
SYMBOLS = {
    "×": r"\times ", "÷": r"\div ", "⋅": r"\cdot ", "·": r"\cdot ", "∘": r"\circ ",
    "±": r"\pm ", "∓": r"\mp ", "≤": r"\le ", "≥": r"\ge ", "≠": r"\ne ", "≈": r"\approx ",
    "≡": r"\equiv ", "≅": r"\cong ", "∝": r"\propto ", "∞": r"\infty ", "∂": r"\partial ",
    "∇": r"\nabla ", "→": r"\to ", "←": r"\leftarrow ", "↔": r"\leftrightarrow ",
    "⇒": r"\Rightarrow ", "⇔": r"\Leftrightarrow ", "∈": r"\in ", "∉": r"\notin ",
    "⊂": r"\subset ", "⊆": r"\subseteq ", "∪": r"\cup ", "∩": r"\cap ", "∅": r"\emptyset ",
    # 真实教材（计量/统计章节）用到的：服从分布 ∼、转置 ⊤、远小于/远大于、角括号、度分秒
    "∼": r"\sim ", "≃": r"\simeq ", "≪": r"\ll ", "≫": r"\gg ", "⊤": r"\top ",
    "⊺": r"\intercal ", "⟨": r"\langle ", "⟩": r"\rangle ", "°": r"^\circ ",
    "′": "'", "″": "''", "∂̄": r"\bar{\partial} ",
    # LSTM/神经网络公式里的逐元素乘与整除号（样张实测）
    "⊙": r"\odot ", "⊖": r"\ominus ", "⊘": r"\oslash ", "∣": r"\mid ", "∤": r"\nmid ",
    "∀": r"\forall ", "∃": r"\exists ", "∠": r"\angle ", "⊥": r"\perp ", "∥": r"\parallel ",
    "∑": r"\sum ", "∏": r"\prod ", "∫": r"\int ", "√": r"\sqrt ", "∆": r"\Delta ",
    "−": "-", "–": "-", "∗": "*", "∙": r"\cdot ", "…": r"\dots ", "⋯": r"\cdots ",
    "α": r"\alpha ", "β": r"\beta ", "γ": r"\gamma ", "δ": r"\delta ", "ε": r"\epsilon ",
    "ζ": r"\zeta ", "η": r"\eta ", "θ": r"\theta ", "ι": r"\iota ", "κ": r"\kappa ",
    "λ": r"\lambda ", "μ": r"\mu ", "ν": r"\nu ", "ξ": r"\xi ", "π": r"\pi ",
    "ρ": r"\rho ", "σ": r"\sigma ", "τ": r"\tau ", "υ": r"\upsilon ", "φ": r"\phi ",
    "χ": r"\chi ", "ψ": r"\psi ", "ω": r"\omega ",
    # 真实教材（第 6 章样张）暴露的缺口：OMML 里手打的**变体希腊字母**要先映射，
    # 否则会原样输出 `ϕ`/`ℓ` 这种 LaTeX 不认的字符，公式直接渲染失败。
    "ϕ": r"\phi ", "ϑ": r"\vartheta ", "ϖ": r"\varpi ", "ϱ": r"\varrho ",
    "ς": r"\varsigma ", "ϵ": r"\epsilon ", "ϰ": r"\varkappa ",
    "ℓ": r"\ell ", "ℯ": "e", "ℎ": "h", "ⅆ": "d", "ⅇ": "e",
    "ℬ": r"\mathcal{B} ", "ℰ": r"\mathcal{E} ", "ℱ": r"\mathcal{F} ",
    "ℛ": r"\mathcal{R} ", "ℝ": r"\mathbb{R} ", "ℕ": r"\mathbb{N} ",
    "ℤ": r"\mathbb{Z} ", "ℚ": r"\mathbb{Q} ", "ℂ": r"\mathbb{C} ",
    "Γ": r"\Gamma ", "Δ": r"\Delta ", "Θ": r"\Theta ", "Λ": r"\Lambda ", "Ξ": r"\Xi ",
    "Π": r"\Pi ", "Σ": r"\Sigma ", "Φ": r"\Phi ", "Ψ": r"\Psi ", "Ω": r"\Omega ",
}

# 不可见/格式类字符：U+2061 函数应用、U+2062 隐式乘、U+2063 隐式加、零宽空格 U+200B、
# 零宽非连接/连接符 U+200C/D、左右标记 U+200E/F、词连接符 U+2060、软连字符 U+00AD、BOM U+FEFF。
# 它们在排版时不可见，直接落进 LaTeX 就是**无法解析的杂字符**——真实教材样张里出现过
# `\sum_{k}^{\u200b}`（源文档拿零宽空格当 n 元算子的上限）。
INVISIBLE_OPERATORS = dict.fromkeys("\u2061\u2062\u2063\u200b\u200c\u200d\u200e\u200f\u2060\u00ad\ufeff", "")

# 中日韩统一表意文字 + 常用中日韩标点：数学环境里的中文必须包进 `\text{}`，
# 否则在 LaTeX 里是**语法错误**（样张里有 `\left( 存在单位根，非平稳 \right)` 这样的写法）。
CJK_RANGES = ((0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0xF900, 0xFAFF),
              (0x3000, 0x303F), (0xFF00, 0xFFEF))


def _is_cjk(char: str) -> bool:
    code = ord(char)
    return any(low <= code <= high for low, high in CJK_RANGES)

SUPERSCRIPT_DIGITS = {"⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4",
                      "⁵": "5", "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9"}
SUBSCRIPT_DIGITS = {"₀": "0", "₁": "1", "₂": "2", "₃": "3", "₄": "4",
                    "₅": "5", "₆": "6", "₇": "7", "₈": "8", "₉": "9"}

# m:nary 的 m:chr/m:type → 命令；m:type 是 OMML 的默认字符编码
NARY_BY_TYPE = {"∫": r"\int", "∑": r"\sum", "∏": r"\prod", "∐": r"\coprod",
                "∮": r"\oint", "⋃": r"\bigcup", "⋂": r"\bigcap"}
NARY_BY_VAL = {"integral": r"\int", "sum": r"\sum", "product": r"\prod",
               "union": r"\bigcup", "intersection": r"\bigcap"}

FUNCTIONS = {"sin", "cos", "tan", "cot", "sec", "csc", "arcsin", "arccos", "arctan",
             "sinh", "cosh", "tanh", "log", "ln", "lg", "exp", "lim", "max", "min",
             "sup", "inf", "det", "dim", "gcd", "mod", "arg", "deg", "Pr"}

ACCENTS = {"\u0302": r"\hat", "\u0304": r"\bar", "\u0305": r"\bar", "\u203e": r"\overline", "\u20d7": r"\vec",
           "\u0307": r"\dot", "\u0308": r"\ddot", "\u0303": r"\tilde", "\u030c": r"\check"}

ESCAPE = {"\\": r"\backslash ", "{": r"\{", "}": r"\}", "&": r"\&", "%": r"\%",
          "$": r"\$", "#": r"\#", "_": r"\_"}

SKIP = {"rPr", "ctrlPr", "fPr", "sSupPr", "sSubPr", "sSubSupPr", "radPr", "dPr",
        "naryPr", "funcPr", "barPr", "accPr", "mPr", "mrPr", "eqArrPr", "limLowPr",
        "limUppPr", "groupChrPr", "boxPr", "borderBoxPr", "argPr", "degPr", "sPrePr"}


def _local(tag: Any) -> str:
    return tag.split("}", 1)[1] if isinstance(tag, str) and "}" in tag else str(tag)


def _children(node) -> list:
    return [child for child in node if isinstance(child.tag, str)]


def _find(node, name: str):
    for child in _children(node):
        if _local(child.tag) == name:
            return child
    return None


def _text_of(node) -> str:
    """把一段 OMML 子树里所有 m:t 文本按顺序拼起来（用于函数名、定界符等）。"""
    parts = []
    for element in node.iter():
        if isinstance(element.tag, str) and _local(element.tag) == "t" and element.text:
            parts.append(element.text)
    return "".join(parts)


def _escape(text: str) -> str:
    out = []
    index = 0
    while index < len(text):
        char = text[index]
        if char in SUPERSCRIPT_DIGITS and _run_of(text, index, SUPERSCRIPT_DIGITS):
            digits, index = _take_run(text, index, SUPERSCRIPT_DIGITS)
            out.append("^{" + digits + "}")
            continue
        if char in SUBSCRIPT_DIGITS and _run_of(text, index, SUBSCRIPT_DIGITS):
            digits, index = _take_run(text, index, SUBSCRIPT_DIGITS)
            out.append("_{" + digits + "}")
            continue
        # 连续中文整体包进 \text{}：逐字包会产出 `\text{存}\text{在}`（合法但难看），
        # 而 LaTeX 数学模式里的裸中文是**语法错误**。
        if _is_cjk(char):
            start = index
            while index < len(text) and _is_cjk(text[index]):
                index += 1
            chunk = text[start:index].replace("{", r"\{").replace("}", r"\}")
            out.append(r"\text{" + chunk + "}")
            continue
        mapped = SYMBOLS.get(char, INVISIBLE_OPERATORS.get(char, ESCAPE.get(char, char)))
        # 符号表里的尾空格是**有效分隔**，但逐 run 处理（m:r 分支）会 `.strip()` 把它吃掉，
        # 于是产出 `\timesS`/`\cdotmax` 这类 LaTeX（真实教材 802 个公式踩中）。
        # 改用空组 `{}` 当分隔：它**不依赖空白**，任何 strip 都吃不掉；
        # 最后再统一把 `\<命令>{}` 还原成 `\<命令> `，输出仍然好看。
        if mapped.endswith(" ") and mapped.startswith("\\"):
            mapped = mapped[:-1] + "{}"
        out.append(mapped)
        index += 1
    return "".join(out)


def _run_of(text: str, index: int, table: dict) -> bool:
    return text[index] in table


def _take_run(text: str, index: int, table: dict) -> tuple[str, int]:
    digits = []
    while index < len(text) and text[index] in table:
        digits.append(table[text[index]])
        index += 1
    return "".join(digits), index


def _arg(node) -> tuple[str, bool]:
    """取 OMML 的"主参数"。

    必须**优先 `m:e`**：像 `<m:rad><m:deg/><m:e>x</m:e></m:rad>` 这种写法里，
    `m:deg` 是空元素，若按子元素顺序取就会把空次数当成公式本体（分式/nary 同理）。
    """
    body = _find(node, "e")
    if body is not None:
        return _convert(body)
    for child in _children(node):
        name = _local(child.tag)
        if name in {"num", "den", "deg", "sub", "sup", "fName", "lim"}:
            return _convert(child)
        if name in SKIP or name.endswith("Pr") or name == "chr":
            continue
        return _convert(child)
    return "", True


def _bracket(node, *, open_default: str = "(", close_default: str = ")") -> tuple[str, str]:
    props = _find(node, "dPr")
    begin, end = open_default, close_default
    if props is not None:
        for element in props.iter():
            name = _local(element.tag)
            value = element.attrib.get(f"{{{MATH_NS}}}val", element.attrib.get("val"))
            if name == "begChr" and value is not None:
                begin = "." if value in {"", "\u0000"} else {"{": r"\{", "}": r"\}"}.get(value, SYMBOLS.get(value, value))
            elif name == "endChr" and value is not None:
                end = "." if value in {"", "\u0000"} else {"{": r"\{", "}": r"\}"}.get(value, SYMBOLS.get(value, value))
    return begin, end


def _convert(node) -> tuple[str, bool]:
    kind = _local(node.tag)
    if kind in SKIP:
        return "", True
    if kind == "t":
        return _escape(node.text or ""), True
    if kind in {"oMath", "oMathPara", "e", "num", "den", "deg", "sub", "sup", "lim", "fName"}:
        parts = [_convert(child) for child in _children(node)]
        return "".join(text for text, _ in parts).strip(), all(ok for _, ok in parts)
    if kind == "r":
        parts = [_convert(child) for child in _children(node)]
        return " ".join(text for text, _ in parts if text).strip(), all(ok for _, ok in parts)

    if kind == "f":
        numerator, ok_num = _convert(_find(node, "num")) if _find(node, "num") is not None else ("", True)
        denominator, ok_den = _convert(_find(node, "den")) if _find(node, "den") is not None else ("", True)
        return rf"\frac{{{numerator}}}{{{denominator}}}", ok_num and ok_den
    if kind == "sSup":
        base, ok_base = _arg(node)
        sup, ok_sup = _convert(_find(node, "sup")) if _find(node, "sup") is not None else ("", False)
        return f"{base}^{{{sup}}}", ok_base and ok_sup
    if kind == "sSub":
        base, ok_base = _arg(node)
        sub, ok_sub = _convert(_find(node, "sub")) if _find(node, "sub") is not None else ("", False)
        return f"{base}_{{{sub}}}", ok_base and ok_sub
    if kind in {"sSubSup", "sPre"}:
        base, ok_base = _arg(node)
        sub, ok_sub = _convert(_find(node, "sub")) if _find(node, "sub") is not None else ("", False)
        sup, ok_sup = _convert(_find(node, "sup")) if _find(node, "sup") is not None else ("", False)
        return f"{base}_{{{sub}}}^{{{sup}}}", ok_base and ok_sub and ok_sup
    if kind == "rad":
        degree = _find(node, "deg")
        body, ok_body = _arg(node)
        if degree is not None:
            value, ok_deg = _convert(degree)
            if value:
                return rf"\sqrt[{value}]{{{body}}}", ok_body and ok_deg
        return rf"\sqrt{{{body}}}", ok_body
    if kind == "d":
        begin, end = _bracket(node)
        parts = [_convert(child) for child in _children(node)
                 if _local(child.tag) in {"e", "num", "den", "sub", "sup"}]
        body = ", ".join(text for text, _ in parts if text)
        return rf"\left{begin} {body} \right{end}", all(ok for _, ok in parts)
    if kind == "nary":
        command, supported = _nary_command(node)
        sub, ok_sub = _convert(_find(node, "sub")) if _find(node, "sub") is not None else ("", True)
        sup, ok_sup = _convert(_find(node, "sup")) if _find(node, "sup") is not None else ("", True)
        body, ok_body = _arg(node)
        limits = ""
        if sub:
            limits += f"_{{{sub}}}"
        if sup:
            limits += f"^{{{sup}}}"
        return f"{command}{limits} {body}".strip(), supported and ok_sub and ok_sup and ok_body
    if kind == "func":
        name, ok_name = _convert(_find(node, "fName")) if _find(node, "fName") is not None else ("", True)
        body, ok_body = _arg(node)
        clean = name.strip()
        command = f"\\{clean} " if clean in FUNCTIONS else clean
        return f"{command}{body}".strip(), ok_name and ok_body
    if kind == "bar":
        body, ok_body = _arg(node)
        props = _find(node, "barPr")
        position = ""
        if props is not None:
            for element in props.iter():
                if _local(element.tag) == "pos":
                    position = element.attrib.get(f"{{{MATH_NS}}}val") or element.attrib.get("val") or ""
        return (rf"\underline{{{body}}}" if position == "bot" else rf"\overline{{{body}}}"), ok_body
    if kind == "acc":
        body, ok_body = _arg(node)
        char = ""
        props = _find(node, "accPr")
        if props is not None:
            for element in props.iter():
                if _local(element.tag) == "chr":
                    char = element.attrib.get(f"{{{MATH_NS}}}val") or element.attrib.get("val") or ""
        command = ACCENTS.get(char)
        if command is None:
            return body, False
        return rf"{command}{{{body}}}", ok_body
    if kind in {"m", "eqArr"}:
        rows = []
        ok = True
        for row in _children(node):
            if _local(row.tag) in SKIP or _local(row.tag).endswith("Pr"):
                continue
            cells = [_convert(cell) for cell in _children(row) if _local(cell.tag) == "e"]
            ok = ok and all(cell_ok for _, cell_ok in cells)
            rows.append(" & ".join(text for text, _ in cells))
        environment = "matrix" if kind == "m" else "aligned"
        return "\\begin{" + environment + "}" + r" \\ ".join(rows) + "\\end{" + environment + "}", ok
    if kind in {"limLow", "limUpp"}:
        base, ok_base = _arg(node)
        limit, ok_limit = (_convert(_find(node, "lim")) if _find(node, "lim") is not None else ("", False))
        if kind == "limLow":
            if limit == "⏟":
                return rf"\underbrace{{{base}}}", ok_base and ok_limit
            return f"{{{base}}}_{{{limit}}}", ok_base and ok_limit
        if limit == "⏞":
            return rf"\overbrace{{{base}}}", ok_base and ok_limit
        return f"{{{base}}}^{{{limit}}}", ok_base and ok_limit
    if kind == "groupChr":
        body, ok_body = _arg(node)
        char = ""
        props = _find(node, "groupChrPr")
        if props is not None:
            for element in props.iter():
                if _local(element.tag) == "chr":
                    char = element.attrib.get(f"{{{MATH_NS}}}val") or element.attrib.get("val") or ""
        command = {"\u23df": r"\underbrace", "\u23de": r"\overbrace"}.get(char)
        if command is None:
            return body, False
        return rf"{command}{{{body}}}", ok_body
    if kind in {"box", "borderBox", "phant"}:
        return _arg(node)

    # 未知结构：线性化文本，并如实报告"不支持"，让调用方标成待复核。
    linear = _escape(_text_of(node))
    return linear, False


def _nary_command(node) -> tuple[str, bool]:
    props = _find(node, "naryPr")
    if props is not None:
        for element in props.iter():
            name = _local(element.tag)
            value = element.attrib.get(f"{{{MATH_NS}}}val") or element.attrib.get("val")
            if name == "chr" and value in NARY_BY_TYPE:
                return NARY_BY_TYPE[value], True
            if name == "chr" and value == "\u0000":
                return "", True
            if name == "type" and value in NARY_BY_VAL:
                return NARY_BY_VAL[value], True
    return r"\sum", False


def omml_to_latex(node) -> tuple[str, bool]:
    """把一个 `m:oMath` 元素转成 LaTeX。返回 (latex, supported)。"""
    if node is None:
        return "", False
    latex, supported = _convert(node)
    # 把 `\<命令>{}` 还原成 `\<命令> `（见 _escape 的说明）。只处理**紧跟命令**的空组，
    # 所以不会碰 `x^{}` 这类合法但语义不同的写法；也因为显式标记而**不存在回溯歧义**
    # （先前那版按"命令后紧跟字母"猜测，会把 `\frac` 拆成 `\fra c`）。
    latex = re.sub(r"(\\[A-Za-z]+)\{\}", r"\1 ", latex)
    latex = re.sub(r"\s+", " ", latex).strip()
    if not latex:
        return "", False
    return latex, supported
