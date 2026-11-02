"""对真实教材的公式 LaTeX 做一次**可量化**的质量检查（T1.3）。

为什么需要它：先前只修了"我肉眼看到的那一类"缺陷（命令后缺分隔、变体希腊字母）。
那不足以回答"**剩下的 800 个公式到底能不能渲染**"。这个脚本把问题变成数字：

* **未知命令**：`\\command` 不在已知 LaTeX/KaTeX 子集里 → 前端大概率渲染失败；
* **原生 Unicode 残留**：LaTeX 里出现 `ϕ`/`ℓ` 这类字符 → KaTeX 不认；
* **花括号不平衡** → 一定渲染失败；
* **命令后紧跟字母**（`\\timesS`）→ 先前的缺陷类型，应已为 0；
* **空参数**：`^{}` / `_{}` → 语法可疑。

用法：
    .venv\\Scripts\\python.exe tools\\check_latex_quality.py <docx> [报告文件]
"""
from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.source_parser import parse_docx  # noqa: E402

# 已知可用的命令子集：LaTeX 数学常用 + 本项目转换器会产出的那些
KNOWN = set("""
frac dfrac tfrac sqrt sum prod int iint iiint oint lim max min log ln exp sin cos tan cot sec csc
arcsin arccos arctan sinh cosh tanh coth det dim ker deg gcd hom sup inf Pr arg
left right big Big bigg Bigg bigl bigr Bigl Bigr biggl biggr Biggl Biggr
cdot cdots vdots ddots ldots dots times div pm mp ast star circ bullet oplus ominus otimes oslash
leq geq neq approx equiv cong sim simeq propto perp parallel mid in notin ni subset subseteq supset supseteq
cup cap setminus emptyset varnothing forall exists nexists neg lnot land lor implies iff Rightarrow Leftarrow
Leftrightarrow rightarrow leftarrow leftrightarrow to mapsto uparrow downarrow
alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota kappa varkappa lambda mu nu xi
omicron pi varpi rho varrho sigma varsigma tau upsilon phi varphi chi psi omega
Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega
infty partial nabla ell hbar imath jmath Re Im wp aleph
hat widehat tilde widetilde bar overline underline vec dot ddot acute grave check breve mathring
mathbb mathcal mathfrak mathrm mathbf mathit mathsf mathtt mathnormal boldsymbol text textrm textbf textit
begin end array matrix pmatrix bmatrix vmatrix Vmatrix cases aligned align gathered split
overbrace underbrace overset underset stackrel substack binom choose frac
hat widehat tilde bar vec dot ddot
quad qquad space phantom hspace vspace
operatorname limits nolimits displaystyle textstyle scriptstyle scriptscriptstyle
left right langle rangle lceil rceil lfloor rfloor vert Vert
prime backprime therefore because square triangle angle
le ge ne lt gt ll gg top mid nmid odot ominus oslash oplus otimes intercal sim simeq
""".split())

UNICODE_OK = set("·—–… '' \"\" ≤≥≠×÷±⋅∘∑∏∫√∞∂∇→←↔⇒⇔∈∉⊂⊆∪∩∅∀∃∠⊥∥")


def check(latex: str) -> list[str]:
    problems: list[str] = []
    for token in re.findall(r"\\([A-Za-z]+)", latex):
        if token not in KNOWN:
            problems.append(f"未知命令 \\{token}")
    for char in re.sub(r"\\text\{[^{}]*\}", "", latex):   # `\text{中文}` 里的中文是**正确**的
        if ord(char) > 127 and char not in UNICODE_OK:
            problems.append(f"Unicode 残留 {char!r} (U+{ord(char):04X})")
    if latex.count("{") != latex.count("}"):
        problems.append("花括号不平衡")
    # ⚠️ "命令后紧邻字母"**不能**用 `\\[A-Za-z]+[A-Za-z0-9]` 去匹配：`[A-Za-z]+` 会回溯，
    # `\omega` 也能匹配上（`omeg` + `a`），于是 372 条全是误报——我自己就踩了这个坑。
    # 正确做法：先取**最有名**的命令名（finditer 的贪婪匹配给的就是最大长度），再看后一个字符。
    for match in re.finditer(r"\\[A-Za-z]+", latex):
        following = latex[match.end():match.end() + 1]
        if following and (following.isascii() and (following.isalpha() or following.isdigit())):
            problems.append(f"命令后紧邻字母（缺分隔）：{match.group(0)}{following}")
            break
    if re.search(r"[\^_]\s*\{\s*\}", latex):
        problems.append("空的上/下标参数")
    if re.search(r"\^\s*[\^_]|_\s*[^_{A-Za-z0-9\\]", latex):
        problems.append("上/下标后紧跟非法字符")
    return problems


def main() -> int:
    source_path = Path(sys.argv[1])
    out_path = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "artifacts" / "latex-quality.txt"
    src = parse_docx(source_path.read_bytes(), source_path.name)

    items: list[tuple[str, str]] = []
    for block in src.blocks:
        for entry in ((block.payload or {}).get("native_math") or []):
            if isinstance(entry, dict):
                items.append((str(entry.get("latex") or ""), str(block.block_id)))
    # 汇总里还有一部分公式对象不在块的 payload 里，这里如实说明差异
    summary_objects = (src.summary or {}).get("native_math_objects")

    lines: list[str] = []
    total = len(items)
    with_latex = sum(1 for latex, _ in items if latex)
    reasons = Counter()
    broken: list[tuple[str, list[str]]] = []
    for latex, block_id in items:
        if not latex:
            reasons["没有 LaTeX"] += 1
            broken.append((f"(块 {block_id} 无 latex)", ["没有 LaTeX"]))
            continue
        problems = check(latex)
        if problems:
            for problem in problems:
                reasons[problem.split(" ")[0] + " " + problem.split(" ")[1] if " " in problem else problem] += 1
            broken.append((latex, problems))

    lines.append(f"文件：{source_path.name}")
    lines.append(f"块内公式对象：{total}    带 LaTeX：{with_latex}    "
                 f"摘要里的公式对象总数：{summary_objects}")
    lines.append(f"有问题的公式：{len(broken)}  （{len(broken) / max(total, 1):.1%}）")
    lines.append("")
    lines.append("== 问题分类（按出现次数）==")
    for reason, count in reasons.most_common(20):
        lines.append(f"  {count:5d}  {reason}")
    lines.append("")
    lines.append("== 前 40 个问题样例 ==")
    for latex, problems in broken[:40]:
        lines.append(f"  {latex[:110]}")
        lines.append(f"      → {'；'.join(problems[:4])}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"PROBLEM {len(broken)} / {total}  report={out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
