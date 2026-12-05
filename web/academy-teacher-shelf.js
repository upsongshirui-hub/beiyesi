const path = "/xueyuan/my-shelf";

export async function renderTeacherShelf(root, api, esc, onChange) {
  try {
    const { books, categories } = await api(path);
    const personal = books.filter(entry => entry.scope === "personal");
    function render(entry) {
      root.innerHTML = `
        <p class="muted">个人书目仅自己可见，可发布给班级或推荐给学苑。</p>
        <form class="stack" data-personal-book>
          <label>书名<input name="title" maxlength="300" required value="${esc(entry?.book.title || "")}"></label>
          <label>作者<input name="author" maxlength="200" value="${esc(entry?.book.authors[0] || "")}"></label>
          <label>来源链接<input name="access_url" type="url" maxlength="2048" value="${esc(entry?.book.access_url || "")}"></label>
          ${categories.length ? `<fieldset class="academy-class-categories"><legend>个人分类</legend>
            ${categories.map(category => `<label><input type="checkbox" name="category_ids" value="${esc(category.id)}"
              ${entry?.category_ids.includes(category.id) ? "checked" : ""}> ${esc(category.name)}</label>`).join("")}
          </fieldset>` : ""}
          <div class="row"><button type="submit" class="btn primary">${entry ? "保存修改" : "添加新书"}</button>
            ${entry ? '<button type="button" class="btn" data-cancel>取消编辑</button>' : ""}</div>
        </form>
        <form class="row" data-personal-category>
          <label>新建个人分类<input name="name" maxlength="40" required></label>
          <button type="submit" class="btn">创建分类</button>
        </form>
        <p role="status"></p>
        <div class="academy-class-list">
          ${personal.map(item => `<article><div><strong>${esc(item.book.title)}</strong>
            <p>${esc(item.book.authors.join(" · "))}</p>
            ${item.book.access_url ? `<a href="${esc(item.book.access_url)}" target="_blank" rel="noopener noreferrer">打开来源</a>` : ""}
            </div><div class="row">
            <button type="button" class="btn" data-edit="${esc(item.ref)}">编辑书目</button>
            <button type="button" class="btn" data-remove="${esc(item.ref)}">删除书目</button>
            ${["pending", "draft", "published"].includes(item.recommendation)
              ? `<span>${{ pending: "待审核", draft: "已收录待发布", published: "已上架" }[item.recommendation]}</span>`
              : `<button type="button" class="btn" data-recommend="${esc(item.ref)}">${item.recommendation ? "重新推荐给学苑" : "推荐给学苑"}</button>`}
            </div></article>`).join("")}
        </div>`;
      async function save(operation) {
        const status = root.querySelector('[role="status"]');
        root.inert = true;
        try {
          await operation();
          await renderTeacherShelf(root, api, esc, onChange);
        } catch (error) {
          status.textContent = error.message;
        } finally {
          root.inert = false;
        }
      }
      root.querySelector("[data-personal-book]").onsubmit = event => {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        const body = Object.fromEntries(form);
        body.category_ids = form.getAll("category_ids");
        void save(() => api(path + "/personal" + (entry ? "/" + entry.ref : ""), { method: entry ? "PUT" : "POST", body }));
      };
      root.querySelector("[data-personal-category]").onsubmit = event => {
        event.preventDefault();
        const body = Object.fromEntries(new FormData(event.currentTarget));
        void save(() => api(path + "/categories", { method: "POST", body }));
      };
      if (entry) root.querySelector("[data-cancel]").onclick = () => render();
      for (const button of root.querySelectorAll("[data-edit], [data-remove], [data-recommend]")) {
        button.onclick = () => {
          if (button.dataset.edit) {
            render(personal.find(item => item.ref === button.dataset.edit));
            root.querySelector('[name="title"]').focus();
          } else if (button.dataset.recommend) {
            void save(() => api(path + "/personal/" + button.dataset.recommend + "/recommend", { method: "POST", body: {} }));
          } else if (window.confirm("删除这条个人书目？")) {
            void save(() => api(path + "/personal/" + button.dataset.remove, { method: "DELETE" }));
          }
        };
      }
    }
    if (!root.isConnected) return;
    render();
    onChange(personal);
  } catch (error) {
    root.textContent = error.message;
  }
}
