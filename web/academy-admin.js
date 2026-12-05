const $ = selector => document.querySelector(selector);
const status = message => { $("#status").textContent = message; };
const root = "/admin/academy";
let identity, content, revision;
let section = "works", selected = 0;
let categoryTree = {}, assets = {};
const specs = {
  works: { title: "书名", category: "分馆", kind: "类型", authors: "作者", scholars: "关联学者", introduction: "简介", discussion: "思考题", access_url: "馆藏链接", isbn: "ISBN", doi: "DOI", external_id: "馆藏记录号", themes: "主题", reading_guide: "导读", concept: "关联知识点标识" },
  scholars: { name: "姓名", field: "研究领域", question: "开场问题", works: "代表作品", portrait_credit: "肖像署名", award_year: "获奖年份", award_motivation: "获奖理由", award_source: "获奖来源" },
  nodes: { id: "知识点标识", name: "名称", explanation: "解释", formula: "公式", x: "横坐标", y: "纵坐标", source: "来源（book、extension 或 dialogue）" },
  edges: { start: "起点标识", end: "终点标识", label: "关系名称", explanation: "关系说明", source: "来源（book、extension 或 dialogue）" },
};
const arrays = new Set(["authors", "themes", "reading_guide", "scholars", "works"]);
const numbers = new Set(["x", "y", "award_year"]);
const multiline = new Set(["introduction", "explanation", "reading_guide"]);
const records = () => content[section] ?? content.graph[section];

async function api(path, method = "GET", body) {
  const headers = { "X-Jinke-Portal": "admin" };
  if (body) {
    if (!(body instanceof FormData)) headers["Content-Type"] = "application/json";
    headers["X-CSRF-Token"] = identity.csrf_token;
  }
  const response = await fetch("/api/v1" + path, {
    method, headers, body: body instanceof FormData ? body : body && JSON.stringify(body),
  });
  if (response.status === 401) location.replace("/admin/login");
  const data = await response.json();
  if (!response.ok) {
    const detail = Array.isArray(data.detail) ? data.detail[0] : null;
    throw new Error(data.message || (detail && detail.loc.join(" / ") + " · " + detail.msg) || "无法完成操作。");
  }
  return data;
}

function button(label, action) {
  const element = document.createElement("button");
  element.type = "button";
  element.textContent = label;
  element.onclick = action;
  return element;
}

function categoryField(item) {
  const row = document.createElement("fieldset");
  const legend = document.createElement("legend");
  legend.textContent = "馆藏门类";
  const level = document.createElement("select");
  level.setAttribute("aria-label", "一级门类");
  const field = document.createElement("select");
  field.setAttribute("aria-label", "二级门类");
  const current = item.category || "未分类";
  const [parent, ...rest] = current.split(" / ");
  const known = Object.hasOwn(categoryTree, parent) || parent === "未分类";
  for (const name of [...Object.keys(categoryTree), "未分类"]) level.add(new Option(name, name));
  level.value = known ? parent : "未分类";
  const customValue = "__new_category__";
  const custom = document.createElement("input");
  custom.setAttribute("aria-label", "新二级门类名称");
  custom.placeholder = "例如 数字经济";
  custom.maxLength = 80;
  custom.hidden = true;
  function renderChildren(active = "") {
    const prefix = level.value + " / ";
    const names = new Set(categoryTree[level.value] || []);
    for (const work of content.works) {
      if (work.category?.startsWith(prefix)) names.add(work.category.slice(prefix.length));
    }
    if (active) names.add(active);
    field.replaceChildren(new Option("请选择二级门类", ""));
    for (const name of names) field.add(new Option(name, name));
    if (level.value !== "未分类") field.add(new Option("新建二级门类…", customValue));
    field.value = active;
    custom.hidden = true;
    custom.value = "";
  }
  function update() {
    const child = field.value === customValue ? custom.value.trim() : field.value;
    item.category = child ? level.value + " / " + child : "未分类";
  }
  level.onchange = () => { renderChildren(); update(); };
  field.onchange = () => { custom.hidden = field.value !== customValue; update(); if (!custom.hidden) custom.focus(); };
  custom.oninput = update;
  renderChildren(known ? rest.join(" / ") : current);
  row.append(legend, level, field, custom);
  return row;
}

function scholarField(item) {
  const field = document.createElement("details");
  field.className = "academy-associations";
  const summary = document.createElement("summary");
  const updateLabel = () => {
    const names = content.scholars.filter(person => item.scholars?.includes(person.slug)).map(person => person.name);
    summary.textContent = "关联学者" + (names.length ? " · " + names.join("、") : "");
  };
  updateLabel();
  field.append(summary);
  if (!content.scholars.length) {
    const empty = document.createElement("p");
    empty.textContent = "可在「学者档案」添加人物，再回来关联。";
    field.append(empty);
  }
  for (const person of content.scholars) {
    const row = document.createElement("label");
    const control = document.createElement("input");
    control.type = "checkbox";
    control.checked = item.scholars?.includes(person.slug) ?? false;
    control.onchange = () => {
      const current = item.scholars ?? [];
      item.scholars = control.checked ? [...current, person.slug] : current.filter(slug => slug !== person.slug);
      updateLabel();
    };
    row.append(control, person.name || "未命名学者");
    field.append(row);
  }
  return field;
}

function uploadField(item, kind) {
  const pdf = kind === "pdf";
  const key = pdf ? "pdf_asset_id" : "portrait_asset_id";
  const current = item[key];
  const file = assets[current];
  const field = document.createElement("div");
  field.className = "academy-upload";
  const label = document.createElement("strong");
  label.textContent = pdf ? "电子书 PDF" : "人物肖像";
  const description = document.createElement("small");
  description.textContent = pdf ? "上传后可预览，发布后学生可在线阅读。" : "支持 JPG、PNG、WebP，发布后显示在画廊和会客厅。";
  field.append(label, description);
  if (current) {
    const url = "/api/v1" + root + "/assets/" + encodeURIComponent(current);
    if (!pdf) {
      const image = document.createElement("img");
      image.src = url;
      image.alt = item.name ? item.name + "的肖像预览" : "人物肖像预览";
      field.append(image);
    }
    const link = document.createElement("a");
    link.href = url;
    link.target = "_blank";
    link.rel = "noopener";
    link.textContent = (pdf ? "预览 PDF" : "查看肖像") + (file?.filename ? " · " + file.filename : "");
    if (file?.pages) link.textContent += " · " + file.pages + " 页";
    field.append(link);
  }
  const actions = document.createElement("div");
  actions.className = "academy-upload-actions";
  const pick = document.createElement("label");
  pick.className = "import";
  pick.textContent = current ? "更换文件" : pdf ? "选择 PDF" : "上传肖像";
  const input = document.createElement("input");
  input.type = "file";
  input.accept = pdf ? ".pdf,application/pdf" : "image/jpeg,image/png,image/webp";
  input.onchange = () => {
    const chosen = input.files[0];
    if (!chosen) return;
    const payload = new FormData();
    payload.append("file", chosen);
    status("正在上传「" + chosen.name + "」…");
    void action(async () => {
      const uploaded = await api(root + "/assets/" + kind, "POST", payload);
      assets[uploaded.id] = uploaded;
      item[key] = uploaded.id;
      if (pdf) {
        if (!item.title?.trim()) item.title = uploaded.title || uploaded.filename.replace(/\.pdf$/i, "");
        if (uploaded.author && !item.authors?.length) item.authors = [uploaded.author];
      }
      status("文件已上传，请保存草稿或发布。");
      render();
    });
    input.value = "";
  };
  pick.append(input);
  actions.append(pick);
  if (current) actions.append(button("移除文件", () => {
    item[key] = null;
    status("附件已从编辑内容移除。");
    render();
  }));
  field.append(actions);
  return field;
}

function render() {
  document.querySelectorAll("[data-section]").forEach(tab => {
    tab.setAttribute("aria-pressed", String(tab.dataset.section === section));
  });
  const items = records();
  $("#records").replaceChildren(...items.map((item, index) => {
    const tab = button(item.title || item.name || item.label || "新条目", () => { selected = index; render(); });
    tab.setAttribute("aria-pressed", String(index === selected));
    return tab;
  }));
  const item = items[selected];
  $("#fields").replaceChildren();
  if (!item) {
    $("#fields").textContent = "选择或新增条目。";
    return;
  }
  for (const [key, label] of Object.entries(specs[section])) {
    if (key === "category") {
      $("#fields").append(categoryField(item), uploadField(item, "pdf"));
      continue;
    }
    if (key === "scholars") {
      $("#fields").append(scholarField(item));
      continue;
    }
    const row = document.createElement("label");
    row.textContent = label + (arrays.has(key) ? "（每行一项）" : "");
    const input = document.createElement(key === "kind" ? "select" : multiline.has(key) || arrays.has(key) ? "textarea" : "input");
    if (key === "kind") input.append(new Option("书籍", "work"), new Option("专题", "topic"));
    if (numbers.has(key)) input.type = "number";
    input.value = arrays.has(key) ? (item[key] ?? []).join("\n") : (item[key] ?? "");
    input.oninput = () => {
      if (arrays.has(key)) item[key] = input.value.split("\n").map(value => value.trim()).filter(Boolean);
      else if (numbers.has(key)) item[key] = input.value ? Number(input.value) : key === "award_year" ? null : 0;
      else item[key] = input.value;
      $("#records").children[selected].textContent = item.title || item.name || item.label || "新条目";
    };
    row.append(input);
    $("#fields").append(row);
    if (section === "scholars" && key === "name") $("#fields").append(uploadField(item, "portrait"));
  }
  $("#fields").append(button("从草稿移除", () => { items.splice(selected, 1); selected = Math.max(0, selected - 1); render(); }));
}

function apply(data) {
  content = data.content;
  revision = data.revision;
  categoryTree = data.category_tree;
  assets = data.assets;
  status(data.pending ? "有待发布的草稿。" : data.published ? "当前目录已发布。" : "尚未发布目录。");
  render();
}

async function action(run) {
  $("#editor").inert = true;
  try { await run(); } catch (error) { status(error.message); }
  finally { $("#editor").inert = false; }
}

async function loadRecommendations() {
  const list = $("#recommendations");
  try {
    const { items } = await api(root + "/recommendations");
    list.replaceChildren();
    if (!items.length) list.textContent = "暂无待处理推荐。";
    for (const item of items) {
      const row = document.createElement("article");
      const line = document.createElement("p");
      line.textContent = [item.book.title, item.book.author, item.submitted_by].filter(Boolean).join(" · ");
      row.append(line);
      if (item.book.access_url) {
        const source = document.createElement("a");
        source.href = item.book.access_url;
        source.target = "_blank";
        source.rel = "noopener noreferrer";
        source.textContent = "查看来源";
        row.append(source);
      }
      const drafted = item.status === "draft";
      row.append(button(drafted ? "查看或恢复草稿条目" : "收录到草稿", () => action(async () => {
        const saved = await api(root + "/draft", "PUT", { revision, content });
        apply(saved);
        const next = await api(root + "/recommendations/" + item.id + "/draft", "POST", { revision });
        section = "works";
        selected = next.content.works.findIndex(work => work.id === "work-" + item.id);
        apply(next);
        await loadRecommendations();
      })), button("退回推荐", () => action(async () => {
        await api(root + "/recommendations/" + item.id + "/reject", "POST", {});
        await loadRecommendations();
      })));
      list.append(row);
    }
  } catch (error) {
    list.textContent = error.message;
  }
}

$("#refresh-recommendations").onclick = () => void loadRecommendations();

$("#entry").onsubmit = event => event.preventDefault();
$("#sections").onclick = event => {
  const tab = event.target.closest("[data-section]");
  if (!tab) return;
  section = tab.dataset.section;
  selected = 0;
  render();
};
$("#add").onclick = () => {
  const initial = { works: { id: "work-" + crypto.randomUUID(), title: "", category: "未分类", kind: "work" },
    scholars: { slug: "scholar-" + crypto.randomUUID(), name: "" },
    nodes: { id: "", name: "", explanation: "", x: 0, y: 0, source: "book" },
    edges: { start: "", end: "", label: "", source: "book" } };
  selected = records().push(initial[section]) - 1;
  render();
  $("#fields input")?.focus();
};
$("#save").onclick = () => action(async () => apply(await api(root + "/draft", "PUT", { revision, content })));
$("#publish").onclick = () => action(async () => {
  const saved = await api(root + "/draft", "PUT", { revision, content });
  apply(saved);
  apply(await api(root + "/publish", "POST", { revision }));
  await loadRecommendations();
});
$("#examples").onclick = () => action(async () => {
  if (!confirm("用演示目录替换当前编辑内容？发布前学生端仍会读取原目录。")) return;
  content = await api(root + "/examples");
  selected = 0;
  render();
  status("已载入演示目录，可继续编辑。");
});
$("#import").onchange = event => action(async () => {
  const file = event.target.files[0];
  event.target.value = "";
  if (!file) return;
  const data = JSON.parse(await file.text());
  const valid = [data?.works, data?.scholars, data?.graph?.nodes, data?.graph?.edges]
    .every(list => Array.isArray(list) && list.every(item => item && typeof item === "object" && !Array.isArray(item)));
  if (!valid) throw new Error("请导入包含 works、scholars 和 graph 的目录文件。");
  if (!confirm("用导入文件替换当前编辑内容？")) return;
  content = data;
  selected = 0;
  render();
  status("已载入导入文件，可检查后保存。");
});
$("#export").onclick = () => {
  const url = URL.createObjectURL(new Blob([JSON.stringify(content, null, 2)], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "学苑目录.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
};

action(async () => {
  identity = await api("/auth/me");
  const data = await api(root);
  apply(data);
  $("#editor").hidden = false;
  await loadRecommendations();
  const response = await fetch("/api/v1" + root + "/examples", { headers: { "X-Jinke-Portal": "admin" } });
  $("#examples").hidden = !response.ok;
  if (response.ok && !data.has_draft && !data.published) {
    content = await response.json();
    render();
    status("已载入本机示例目录，可添加书籍和学者。");
  }
});
