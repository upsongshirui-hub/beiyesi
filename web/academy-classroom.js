import { renderTeacherShelf } from "./academy-teacher-shelf.js?v=20261201-bookshelf-layout";

export function createClassAcademy({ api, content, notify, esc, pageHead }) {
  let generation = 0;
  const leave = () => { generation++; };

  async function mount(classroom, selector) {
    const current = ++generation;
    content.innerHTML = '<div class="academy-classroom">' +
      pageHead("", "班级阅读与学者", "把馆藏、电子书或一位 AI 学者布置给学生。", selector) +
      '<details class="panel academy-class-shelf"><summary>我的书架</summary><div id="teacher-bookshelf">正在读取书架…</div></details>' +
      '<div id="class-academy" class="panel academy-class-resources">正在读取班级资源…</div></div>';
    const root = content.querySelector("#class-academy");
    const shelf = content.querySelector("#teacher-bookshelf");
    let personal = [];
    function updateChoices() {
      const group = root.querySelector("[data-personal-choices]");
      if (!group) return;
      const field = group.closest("select");
      const selected = field.value;
      group.replaceChildren(...personal.map(item => new Option(item.book.title, "personal:" + item.ref)));
      field.value = [...field.options].some(option => option.value === selected) ? selected : "";
      field.onchange();
    }
    void renderTeacherShelf(shelf, api, esc, books => { personal = books; updateChoices(); });
    if (!classroom) {
      root.innerHTML = '<p>创建班级后即可发布阅读和讨论。</p><a href="#classes">前往班级管理</a>';
      return;
    }
    const path = "/teacher/academy/classrooms/" + encodeURIComponent(classroom.id) + "/resources";
    try {
      const catalog = await api(path);
      if (current !== generation) return;
      render(root, path, catalog, () => mount(classroom, selector));
      updateChoices();
    } catch (error) {
      if (current !== generation) return;
      root.textContent = error.message;
      const retry = document.createElement("button");
      retry.className = "btn";
      retry.type = "button";
      retry.textContent = "重试";
      retry.onclick = () => void mount(classroom, selector);
      root.append(" ", retry);
    }
  }

  function render(root, path, catalog, refresh) {
    root.innerHTML = `
      <form class="stack academy-class-form">
        <h2>发布班级资源</h2>
        <label>阅读资料<select name="book">
          <option value="">选择馆藏书（可选）</option>
          <option value="upload">上传 PDF</option>
          ${catalog.books.map(book => `<option value="${esc(book.id)}">${esc(book.title)}</option>`).join("")}
          <optgroup label="我的书架" data-personal-choices></optgroup>
        </select></label>
        <fieldset class="stack academy-class-upload" hidden>
          <label>电子书 PDF<input name="pdf" type="file" accept=".pdf,application/pdf"></label>
          <a target="_blank" rel="noopener" hidden>预览 PDF</a>
          <label>书名<input name="title" maxlength="300"></label>
          <label>作者<input name="author" maxlength="200"></label>
        </fieldset>
        <label>对话学者<select name="scholar">
          <option value="">选择一位学者（可选）</option>
          ${catalog.scholars.map(person => `<option value="${esc(person.slug)}">${esc(person.name)}</option>`).join("")}
        </select></label>
        <label>阅读提示或讨论题<textarea name="question" rows="3" maxlength="1000" placeholder="例如：供给减少时，市场均衡会怎么变？"></textarea></label>
        <div class="row"><button type="submit" class="btn primary">发布给班级</button><span role="status"></span></div>
      </form>
    <section class="academy-class-list" aria-label="已发布资源"><h2>已发布资源</h2>
        ${catalog.items.some(item => item.active) ? catalog.items.filter(item => item.active).map(item => `
          <article>
            <div><strong>${esc([item.book?.title || (item.book_unavailable ? "书目已下架" : ""),
              item.scholar?.name || (item.scholar_unavailable ? "学者已下架" : "")].filter(Boolean).join(" · "))}</strong>
              ${item.question ? `<p>${esc(item.question)}</p>` : ""}
            </div>
            <button type="button" class="btn" data-withdraw="${esc(item.id)}">撤回</button>
          </article>`).join("") : '<p class="muted">这个班级暂无阅读或讨论资源。</p>'}
      </section>`;
    const form = root.querySelector("form");
    const fields = form.elements;
    const status = form.querySelector("[role=status]");
    const upload = root.querySelector(".academy-class-upload");
    const preview = upload.querySelector("a");
    const submit = form.querySelector("button[type=submit]");
    let asset = null, uploading = false, pendingRequest;

    function updateSubmit() {
      const reading = fields.book.value === "upload" ? asset : fields.book.value;
      submit.disabled = uploading || !(reading || fields.scholar.value) || (fields.book.value === "upload" && !asset);
    }
    fields.book.onchange = () => {
      upload.hidden = fields.book.value !== "upload";
      updateSubmit();
    };
    fields.scholar.onchange = updateSubmit;
    fields.pdf.onchange = async () => {
      const chosen = fields.pdf.files[0];
      if (!chosen) return;
      const payload = new FormData();
      payload.append("file", chosen);
      uploading = true;
      asset = null;
      preview.hidden = true;
      status.textContent = "正在上传…";
      fields.pdf.disabled = true;
      updateSubmit();
      try {
        asset = await api("/teacher/academy/assets/pdf", { method: "POST", body: payload });
        fields.title.value = asset.title || asset.filename.replace(/\.pdf$/i, "");
        fields.author.value = asset.author || "";
        preview.href = "/api/v1/teacher/academy/assets/" + encodeURIComponent(asset.id);
        preview.textContent = "预览 PDF · " + asset.pages + " 页";
        preview.hidden = false;
        status.textContent = "PDF 已上传。";
      } catch (error) {
        status.textContent = error.message;
      } finally {
        uploading = false;
        fields.pdf.disabled = false;
        fields.pdf.value = "";
        updateSubmit();
      }
    };
    form.onsubmit = async event => {
      event.preventDefault();
      if (submit.disabled) return;
      const isUpload = fields.book.value === "upload";
      const isPersonal = fields.book.value.startsWith("personal:");
      const body = {
        book_id: isUpload || isPersonal ? null : fields.book.value || null, pdf_asset_id: isUpload ? asset.id : null,
        personal_book_id: isPersonal ? fields.book.value.slice("personal:".length) : null,
        title: isUpload ? fields.title.value : "", author: isUpload ? fields.author.value : "",
        scholar: fields.scholar.value || null, question: fields.question.value,
      };
      const signature = JSON.stringify(body);
      if (pendingRequest?.signature !== signature) pendingRequest = { signature, key: crypto.randomUUID() };
      form.inert = true;
      status.textContent = "正在发布…";
      try {
        await api(path, { method: "POST", body, key: pendingRequest.key });
        notify("已发布到班级。");
        if (root.isConnected) await refresh();
      } catch (error) {
        status.textContent = error.message;
      } finally {
        form.inert = false;
      }
    };
    root.querySelectorAll("[data-withdraw]").forEach(button => {
      button.onclick = async () => {
        button.disabled = true;
        try {
          await api(path + "/" + encodeURIComponent(button.dataset.withdraw), { method: "DELETE" });
          notify("班级资源已撤回。");
          if (root.isConnected) await refresh();
        } catch (error) {
          notify(error.message, true);
          button.disabled = false;
        }
      };
    });
    updateSubmit();
  }

  return { mount, leave };
}
