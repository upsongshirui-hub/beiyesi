"""check_site 自动附带的教学活动行为核对（不调用模型，只看页面实际行为）。

按 activity-kit 的标记契约逐个活动操作一遍：
- 每个活动要有具体任务说明和反馈区；图要有图例/单位说明；
- predict-reveal：提交前证据不可见、未作判断不能提交、提交后证据出现且输入锁定；
- step：推进一步后状态确实变化；
- 有重置按钮的活动：改动输入后重置，输入、反馈与证据可见性回到页面加载时的基准；
- 手机宽度（390px）下页面不横向溢出，控件不在屏幕外。
只核对可客观判定的行为；“这个交互是否贴合教材、反馈是否讲对”仍由审核者阅读后判断。
"""

AUDIT_VERSION = 2
KINDS = {"predict-reveal", "step", "compare", "construct", "classify", "explore"}

_STATE_JS = """root => {
  const ctrls = [...root.querySelectorAll('[data-role=controls] input,[data-role=controls] select,[data-role=controls] textarea,[data-role=controls] button[aria-pressed]')];
  const vis = el => !!(el && (el.offsetWidth || el.offsetHeight || el.getClientRects().length)) && getComputedStyle(el).visibility !== 'hidden';
  const fb = root.querySelector('[data-role=feedback]');
  return {
    controls: ctrls.map((el, i) => (el.id || el.name || '#' + i) + (el.type === 'radio' ? '=' + el.value : '') + ':' +
      (el.tagName === 'BUTTON' ? el.getAttribute('aria-pressed') : (el.type === 'checkbox' || el.type === 'radio') ? el.checked : el.value)),
    enabled_controls: ctrls.filter(el => !el.disabled).length,
    feedback: fb ? fb.innerText.trim() : null,
    evidence_visible: [...root.querySelectorAll('[data-role=evidence]')].map(vis),
    text: root.innerText.replace(/\\s+/g, ' ').trim().slice(0, 4000),
  };
}"""

_STATIC_JS = """root => {
  const text = sel => { const el = root.querySelector(sel); return el ? el.innerText.trim() : ''; };
  const figures = [...root.querySelectorAll('svg,canvas')].filter(el => el.getBoundingClientRect().width > 120 && !el.closest('button'));
  const explained = !!root.querySelector('[data-role=legend],figcaption,[data-role=caption],.demo-stage__cap');
  return {
    id: root.id || null, kind: root.dataset.activity,
    task: text('[data-role=task]'), has_feedback: !!root.querySelector('[data-role=feedback]'),
    figures: figures.length, figure_explained: explained,
    roles: [...new Set([...root.querySelectorAll('[data-role]')].map(el => el.dataset.role))],
  };
}"""


def _diff(before, after):
    changed = []
    for key in ("controls", "feedback", "evidence_visible"):
        if before.get(key) != after.get(key):
            changed.append(key)
    return changed


def _perturb(page, root):
    """改动一个输入，用来检验重置。优先滑块，再下拉框、复选框、分段按钮。"""
    ranges = root.locator("[data-role=controls] input[type=range]:not([disabled])")
    if ranges.count():
        ranges.first.evaluate("el => { el.value = el.value === el.max ? el.min : el.max; el.dispatchEvent(new Event('input', {bubbles:true})); el.dispatchEvent(new Event('change', {bubbles:true})); }")
        return "range"
    selects = root.locator("[data-role=controls] select:not([disabled])")
    if selects.count():
        selects.first.evaluate("el => { el.selectedIndex = (el.selectedIndex + 1) % el.options.length; el.dispatchEvent(new Event('change', {bubbles:true})); }")
        return "select"
    boxes = root.locator("[data-role=controls] input[type=checkbox]:not([disabled])")
    if boxes.count():
        boxes.first.click()
        return "checkbox"
    pressed = root.locator("[data-role=controls] button[aria-pressed=false]:not([disabled])")
    if pressed.count():
        pressed.first.click()
        return "segmented"
    return None


def _audit_one(page, root, index):
    static = root.evaluate(_STATIC_JS)
    name = static["id"] or f"activity-{index + 1}"
    kind = static["kind"]
    row = {"id": name, "kind": kind, "checks": []}
    errors, warnings = [], []

    def fail(code, message):
        errors.append({"activity": name, "code": code, "message": message})
        row["checks"].append({"code": code, "status": "failed"})

    def warn(code, message):
        warnings.append({"activity": name, "code": code, "message": message})
        row["checks"].append({"code": code, "status": "warning"})

    def ok(code):
        row["checks"].append({"code": code, "status": "passed"})

    if kind not in KINDS:
        fail("unknown_kind", f"data-activity=\"{kind}\" 不在 {sorted(KINDS)} 中")
    if len(static["task"]) < 8:
        fail("task_missing", "缺少 [data-role=task]：没有告诉学生这一步具体改什么、看什么")
    else:
        ok("task")
    if not static["has_feedback"]:
        fail("feedback_missing", "缺少 [data-role=feedback]：操作后没有解释性反馈")
    if static["figures"] and not static["figure_explained"]:
        warn("figure_without_legend", "活动内的图没有图例/单位/基准说明（[data-role=legend] 或图注）")

    root.scroll_into_view_if_needed()
    baseline = root.evaluate(_STATE_JS)
    roles = set(static["roles"])

    if kind == "predict-reveal":
        if "evidence" not in roles:
            fail("evidence_missing", "先判断后揭示的活动没有 [data-role=evidence]，揭示内容无法与判断分开")
        elif any(baseline["evidence_visible"]):
            fail("evidence_visible_before_commit", "提交判断之前证据已经可见，学生不需要判断就能看到答案")
        else:
            ok("evidence_hidden_before_commit")
        commit = root.locator("[data-role=commit]")
        choices = root.locator("[data-role=prediction] input")
        if not commit.count() or not choices.count():
            fail("prediction_missing", "缺少 [data-role=prediction] 判断选项或 [data-role=commit] 提交按钮")
        else:
            if commit.first.is_enabled():
                fail("commit_without_prediction", "还没作判断就可以提交")
            else:
                ok("commit_requires_prediction")
            choices.first.check()
            if commit.first.is_enabled():
                commit.first.click()
                try:
                    page.wait_for_function("root => [...root.querySelectorAll('[data-role=evidence]')].some(el => el.offsetWidth || el.offsetHeight)", arg=root.element_handle(), timeout=15000)
                except Exception:
                    pass
                page.wait_for_timeout(300)
                after = root.evaluate(_STATE_JS)
                if "evidence" in roles and not any(after["evidence_visible"]):
                    fail("evidence_not_revealed", "提交后证据没有出现")
                if not after["feedback"] or after["feedback"] == baseline["feedback"]:
                    fail("feedback_not_updated", "提交后反馈没有变化")
                else:
                    ok("feedback_after_commit")
                if after["enabled_controls"]:
                    fail("controls_not_locked", "提交后输入仍可修改，判断与证据可能对不上")
                else:
                    ok("controls_locked")
            else:
                fail("commit_disabled_after_prediction", "选择判断后仍不能提交")
    elif kind == "step":
        step = root.locator("[data-role=step]")
        if not step.count():
            fail("step_missing", "单步活动缺少 [data-role=step]")
        else:
            before = root.evaluate(_STATE_JS)["text"]
            step.first.click()
            page.wait_for_timeout(300)
            if root.evaluate(_STATE_JS)["text"] == before:
                fail("step_no_change", "点击“推进一步”后页面状态没有变化")
            else:
                ok("step_changes_state")

    elif kind in {"explore", "compare"}:
        before_state = root.evaluate(_STATE_JS)
        perturbed = _perturb(page, root)
        if perturbed:
            row["perturbed_explore"] = perturbed
            page.wait_for_timeout(250)
            after_state = root.evaluate(_STATE_JS)
            if after_state["feedback"] == before_state["feedback"] and after_state["text"] == before_state["text"]:
                fail("explore_no_change", "改动输入后活动读数与解释性反馈均未变化，请检查控件事件绑定")
            else:
                ok("explore_updates_state")
            if "NaN" in after_state["text"] or "Infinity" in after_state["text"]:
                fail("nan_in_output", "活动交互后出现 NaN 或 Infinity，请对计算和 SVG 属性加有限值保护")

    reset = root.locator("[data-role=reset]")
    if reset.count():
        if kind not in {"predict-reveal", "explore", "compare"}:
            row["perturbed"] = _perturb(page, root)
            page.wait_for_timeout(200)
        reset.first.click()
        page.wait_for_timeout(400)
        restored = root.evaluate(_STATE_JS)
        changed = _diff(baseline, restored)
        if changed:
            fail("reset_not_baseline", "重置后未回到页面加载时的基准：" + "、".join(changed))
        else:
            ok("reset_restores_baseline")
    elif kind in {"predict-reveal", "step", "compare", "explore"}:
        warn("reset_missing", "可改动的活动没有 [data-role=reset]，学生无法回到教材基准设置")
    return row, errors, warnings


def audit_page(context, url, new_context, mobile_width=390):
    """context：桌面上下文；new_context(**options)：创建同样隔离外网的新上下文（用于手机宽度）。"""
    result = {"version": AUDIT_VERSION, "activities": [], "errors": [], "warnings": []}
    page = context.new_page()
    try:
        page.goto(url, wait_until="networkidle", timeout=45000)
        page.wait_for_timeout(500)
        # Python 实验（含代码编辑框）不是网页活动，不要求 data-activity。
        undeclared = page.evaluate("""() => [...document.querySelectorAll('.teaching-demo,.demo,.lab,section[class*=demo]')]
            .filter(el => !el.closest('[data-activity]') && !el.querySelector('[data-activity]') && !el.querySelector('textarea')
              && el.querySelector('input,select,button'))
            .map(el => el.id || (el.querySelector('h4,h5,h3') || el).innerText.trim().slice(0, 40))""")
        for name in undeclared:
            result["warnings"].append({"activity": name, "code": "undeclared_activity", "message": "交互区未声明 data-activity，自动核对无法检查它的判断、证据与重置"})
        roots = page.locator("[data-activity]")
        for index in range(roots.count()):
            try:
                row, errors, warnings = _audit_one(page, roots.nth(index), index)
            except Exception as error:  # 单个活动异常不影响其余活动的核对
                row = {"id": f"activity-{index + 1}", "checks": []}
                errors = [{"activity": row["id"], "code": "audit_exception", "message": str(error)[:300]}]
                warnings = []
            result["activities"].append(row)
            result["errors"].extend(errors)
            result["warnings"].extend(warnings)
        # 检查是否存在 NaN/Infinity 污染 SVG 或活动正文
        nan_check = page.evaluate("""() => {
          const bad = [];
          document.querySelectorAll('[data-activity] svg *, .mk-scene svg *, .mk-formula svg *').forEach(el => {
            for (const a of el.attributes || []) {
              if (/\\bNaN\\b|\\bInfinity\\b/.test(a.value)) bad.push(el.tagName + '@' + a.name + '=' + a.value.slice(0, 30));
            }
          });
          return bad.slice(0, 10);
        }""")
        if nan_check:
            result["errors"].append({"activity": "page", "code": "svg_nan_attribute", "message": "SVG 属性出现 NaN/Infinity：" + "、".join(nan_check)})
    finally:
        page.close()
    # 检查 prefers-reduced-motion 降级：所有 [data-reveal] 与场景/公式卡均须直接可见，无透明卡死
    reduced = new_context(viewport={"width": 1440, "height": 1000}, reduced_motion="reduce")
    try:
        rpage = reduced.new_page()
        rpage.goto(url, wait_until="networkidle", timeout=45000)
        rpage.wait_for_timeout(350)
        rm_info = rpage.evaluate("""() => {
          const hiddenReveals = [...document.querySelectorAll('[data-reveal]')].filter(el => {
            const st = getComputedStyle(el);
            return parseFloat(st.opacity) < 0.5 || st.visibility === 'hidden';
          }).length;
          const scenes = [...document.querySelectorAll('.mk-scene[data-scene],.scn[data-scene],.mk-formula[data-formula],.fm[data-formula]')];
          const emptyScenes = scenes.filter(el => !el.querySelector('svg,canvas') && !(el.innerText || '').trim()).length;
          return {hidden_reveals: hiddenReveals, motion_figures: scenes.length, empty_motion_figures: emptyScenes};
        }""")
        result["reduced_motion"] = rm_info
        if rm_info["hidden_reveals"] > 0:
            result["errors"].append({"activity": "page", "code": "reduced_motion_hidden", "message": f"prefers-reduced-motion 下仍有 {rm_info['hidden_reveals']} 个 [data-reveal] 元素不可见"})
        if rm_info["empty_motion_figures"] > 0:
            result["errors"].append({"activity": "page", "code": "empty_motion_figure", "message": f"有 {rm_info['empty_motion_figures']} 个场景/公式动图在降级模式下未渲染出图形"})
    finally:
        reduced.close()
    phone = new_context(viewport={"width": mobile_width, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    try:
        phone_page = phone.new_page()
        phone_page.goto(url, wait_until="networkidle", timeout=45000)
        phone_page.wait_for_timeout(400)
        mobile = phone_page.evaluate("""w => {
          const doc = document.documentElement, out = [];
          document.querySelectorAll('[data-activity] input,[data-activity] select,[data-activity] button').forEach(el => {
            const r = el.getBoundingClientRect(); if (!r.width && !r.height) return;
            if (r.right > w + 2 || r.left < -2) out.push((el.closest('[data-activity]').id || '?') + ' ' + (el.id || el.textContent.trim().slice(0, 16)));
          });
          return {width: w, page_scroll_width: doc.scrollWidth, overflow: doc.scrollWidth > w + 4, offscreen_controls: out.slice(0, 20)};
        }""", mobile_width)
        result["mobile"] = mobile
        # 没有声明活动的页面（旧成品或纯阅读页）只提示，不因此判为不通过。
        target = result["errors"] if result["activities"] else result["warnings"]
        if mobile["overflow"]:
            target.append({"activity": "page", "code": "mobile_page_overflow", "message": f"{mobile_width}px 宽度下页面横向溢出到 {mobile['page_scroll_width']}px"})
        for name in mobile["offscreen_controls"]:
            target.append({"activity": name.split(" ")[0], "code": "mobile_control_offscreen", "message": f"{mobile_width}px 宽度下控件超出屏幕：{name}"})
    finally:
        phone.close()
    result["passed"] = not result["errors"]
    return result
