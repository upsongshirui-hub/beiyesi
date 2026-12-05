import { Bookmark, BookOpen, Check, Plus } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { Button } from "@/gongxiang/jichu/anniu";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/gongxiang/jichu/duihuakuang";
import { EmptyView, ErrorView, Loading } from "@/gongxiang/jichu/fankui";
import { Input } from "@/gongxiang/jichu/shurukuang";
import { api, post } from "@/gongxiang/jiekou/qingqiu";
import { academyAssetUrl, useAcademy, type Work } from "./shuju";

const shelfPath = "/xueyuan/my-shelf";
const uncategorized = "uncategorized";
type Category = { id: string; name: string };
type BookReference = { scope: "catalog" | "class"; ref: string };
type SavedBook = { scope: BookReference["scope"] | "personal"; ref: string; category_ids: string[];
  book: Work | null; recommendation?: string | null };
type SavedShelf = { categories: Category[]; books: SavedBook[] };

function bookPath({ scope, ref }: BookReference) {
  return shelfPath + "/books/" + scope + "/" + encodeURIComponent(ref);
}

function useShelfRefresh() {
  const client = useQueryClient();
  return () => client.invalidateQueries({
    queryKey: ["academy"],
    predicate: query => query.queryKey[3] === shelfPath,
  });
}

export function SaveToShelf({ source, title }: { source: BookReference; title: string }) {
  const query = useAcademy<SavedShelf>(shelfPath);
  const saved = query.data?.books.find(book => book.scope === source.scope && book.ref === source.ref);
  const [open, setOpen] = useState(false);
  return <Dialog open={open} onOpenChange={setOpen}>
    <Button type="button" variant="outline" size="sm" onClick={() => setOpen(true)}>
      {saved ? <Check size={15} /> : <Bookmark size={15} />}{saved ? "管理收藏分类" : "收藏到我的书架"}
    </Button>
    {open && <CategoriesDialog title={title} source={source} initial={saved?.category_ids ?? []}
      alreadySaved={!!saved} onClose={() => setOpen(false)} />}
  </Dialog>;
}

function CategoriesDialog({ title, source, initial, alreadySaved, onClose }: {
  title: string; source: BookReference; initial: string[]; alreadySaved: boolean; onClose: () => void;
}) {
  const query = useAcademy<SavedShelf>(shelfPath);
  const refresh = useShelfRefresh();
  const [selected, setSelected] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function save(remove = false) {
    setBusy(true);
    setError("");
    try {
      if (remove) await api(bookPath(source), { method: "DELETE" });
      else await post(bookPath(source), { category_ids: selected }, "PUT");
      await refresh();
      onClose();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "暂时无法保存收藏。");
    } finally {
      setBusy(false);
    }
  }
  return <DialogContent>
    <DialogHeader><DialogTitle>收藏到我的书架</DialogTitle>
      <DialogDescription>{title} · 可选择多个分类，也可以先存入「未分类」。</DialogDescription></DialogHeader>
    {query.isPending ? <Loading label="正在读取分类…" /> :
      query.error ? <ErrorView error={query.error} retry={() => void query.refetch()} /> :
        <div className="xy-saved-picker">
          {query.data.categories.map(category => <label key={category.id}>
            <input type="checkbox" checked={selected.includes(category.id)} disabled={busy}
              onChange={event => setSelected(event.target.checked ?
                [...selected, category.id] : selected.filter(value => value !== category.id))} />
            {category.name}
          </label>)}
          <CategoryEditor onSaved={category => setSelected(previous => [...previous, category.id])} />
        </div>}
    {error && <p role="alert">{error}</p>}
    <DialogFooter>
      {alreadySaved && <Button variant="ghost" disabled={busy} onClick={() => void save(true)}>移除收藏</Button>}
      <Button disabled={busy || !query.isSuccess} onClick={() => void save()}>{busy ? "正在保存…" : "保存收藏"}</Button>
    </DialogFooter>
  </DialogContent>;
}

function CategoryEditor({ category, onSaved, onRemoved }: {
  category?: Category; onSaved?: (category: Category) => void; onRemoved?: () => void;
}) {
  const refresh = useShelfRefresh();
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const path = shelfPath + "/categories" + (category ? "/" + encodeURIComponent(category.id) : "");
  async function submit(remove = false) {
    setBusy(true);
    setError("");
    try {
      if (remove) {
        await api(path, { method: "DELETE" });
        onRemoved?.();
      } else {
        const saved = await post<Category>(path, { name: name.trim() }, category ? "PATCH" : "POST");
        onSaved?.(saved);
      }
      await refresh();
      setEditing(false);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "分类保存失败。");
    } finally {
      setBusy(false);
    }
  }
  return !editing ? <Button variant="outline" size="sm" onClick={() => {
    setName(category?.name ?? "");
    setEditing(true);
  }}>{!category && <Plus size={15} />}{category ? "管理分类" : "新建分类"}</Button> :
    <form className="xy-saved-editor" onSubmit={event => { event.preventDefault(); void submit(); }}>
      <Input autoFocus aria-label="分类名称" placeholder="例如：数字经济、计量经济学"
        value={name} maxLength={40} onChange={event => setName(event.target.value)} required />
      <Button type="submit" size="sm" disabled={busy || !name.trim()}>{category ? "保存名称" : "创建分类"}</Button>
      {category && <Button type="button" variant="outline" size="sm" disabled={busy}
        onClick={() => void submit(true)}>删除分类</Button>}
      <Button type="button" variant="ghost" size="sm" disabled={busy} onClick={() => { setEditing(false); setError(""); }}>取消</Button>
      {error && <p role="alert">{error}</p>}
    </form>;
}

function PersonalBookEditor({ entry, categories }: { entry?: SavedBook; categories: Category[] }) {
  const refresh = useShelfRefresh();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const path = shelfPath + "/personal" + (entry ? "/" + encodeURIComponent(entry.ref) : "");
  async function submit(action: "save" | "remove" | "recommend", data?: FormData) {
    setBusy(true);
    setMessage("");
    try {
      if (action === "remove") await api(path, { method: "DELETE" });
      else if (action === "recommend") await post(path + "/recommend", {});
      else if (data) await post(path, {
        title: String(data.get("title")), author: String(data.get("author")),
        access_url: String(data.get("access_url")), category_ids: data.getAll("category_ids"),
      }, entry ? "PUT" : "POST");
      await refresh();
      setOpen(false);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "暂时无法完成操作。");
    } finally {
      setBusy(false);
    }
  }
  const recommendation = entry?.recommendation;
  return <>
    <Dialog open={open} onOpenChange={value => { if (!busy) { setOpen(value); setMessage(""); } }}>
      <Button size="sm" variant={entry ? "outline" : "default"} onClick={() => setOpen(true)}>{entry ? "编辑书目" : "添加新书"}</Button>
      {open && <DialogContent>
        <DialogHeader><DialogTitle>{entry ? "编辑书目" : "添加新书"}</DialogTitle>
          <DialogDescription>书目默认仅你可见。你可以另行推荐给学苑。</DialogDescription></DialogHeader>
        <form style={{ display: "grid", gap: 10 }} onSubmit={event => {
          event.preventDefault();
          void submit("save", new FormData(event.currentTarget));
        }}>
          <label>书名<Input name="title" defaultValue={entry?.book?.title} maxLength={300} required /></label>
          <label>作者<Input name="author" defaultValue={entry?.book?.authors?.[0]} maxLength={200} /></label>
          <label>来源链接<Input name="access_url" type="url" defaultValue={entry?.book?.access_url} maxLength={2048} /></label>
          {!!categories.length && <fieldset className="xy-saved-picker"><legend>个人分类</legend>{categories.map(category =>
            <label key={category.id}><input name="category_ids" type="checkbox" value={category.id}
              defaultChecked={entry?.category_ids.includes(category.id)} />{category.name}</label>)}</fieldset>}
          {message && <p role="alert">{message}</p>}
          <DialogFooter>
            {entry && <Button type="button" variant="ghost" disabled={busy}
              onClick={() => { if (window.confirm("删除这条个人书目？")) void submit("remove"); }}>删除书目</Button>}
            <Button type="submit" disabled={busy}>保存书目</Button>
          </DialogFooter>
        </form>
      </DialogContent>}
    </Dialog>
    {entry && (recommendation && recommendation !== "rejected" ?
      <span role="status">{{ pending: "待审核", draft: "已收录待发布", published: "已上架" }[recommendation]}</span> :
      <Button size="sm" variant="outline" disabled={busy} onClick={() => void submit("recommend")}>
        {recommendation === "rejected" ? "重新推荐给学苑" : "推荐给学苑"}
      </Button>)}
    {!open && message && <p role="alert">{message}</p>}
  </>;
}

export function PersonalShelf({ onOpen }: { onOpen: (work: Work) => void }) {
  const query = useAcademy<SavedShelf>(shelfPath);
  const [filter, setFilter] = useState("");
  if (query.isPending) return <Loading label="正在读取我的书架…" />;
  if (query.error) return <ErrorView error={query.error} retry={() => void query.refetch()} />;
  const { categories, books } = query.data;
  const current = categories.find(category => category.id === filter);
  const active = current?.id ?? (filter === uncategorized ? uncategorized : "");
  const displayed = books.filter(entry => active === "" ||
    (active === uncategorized ? !entry.category_ids.length : entry.category_ids.includes(active)));
  return <section className="xy-personal-shelf" aria-label="我的书架">
    <div className="xy-personal-bar">
      <div className="xy-filter" role="group" aria-label="个人分类">
        <button aria-pressed={!active} onClick={() => setFilter("")}>全部书目</button>
        <button aria-pressed={active === uncategorized} onClick={() => setFilter(uncategorized)}>未分类</button>
        {categories.map(category => <button key={category.id} aria-pressed={active === category.id}
          onClick={() => setFilter(category.id)}>{category.name}</button>)}
      </div>
      <PersonalBookEditor categories={categories} />
      <CategoryEditor onSaved={category => setFilter(category.id)} />
      {current && <CategoryEditor key={current.id} category={current}
        onRemoved={() => setFilter(uncategorized)} />}
    </div>
    {displayed.length ? <div className="xy-saved-list">
      {displayed.map(entry => <article key={entry.scope + entry.ref} className="xy-saved-book">
        <BookOpen size={22} aria-hidden="true" />
        <div>
          <h2>{entry.book?.title ?? "书籍暂不可访问"}</h2>
          <p>{entry.book?.authors?.join(" · ") || (entry.scope === "class" ? "班级阅读" : entry.book?.category)}</p>
          <div className="xy-saved-tags">{entry.category_ids.length ? categories.filter(category =>
            entry.category_ids.includes(category.id)).map(category => <span key={category.id}>{category.name}</span>) : <span>未分类</span>}</div>
        </div>
        <div className="xy-saved-actions">
          {entry.scope === "catalog" && entry.book && <Button variant="outline" size="sm" onClick={() => onOpen(entry.book!)}>查看书籍</Button>}
          {entry.scope === "class" && entry.book?.pdf_asset_id && <Button asChild size="sm" variant="outline">
            <a href={academyAssetUrl(entry.book.pdf_asset_id)} target="_blank" rel="noopener">阅读 PDF</a>
          </Button>}
          {entry.scope === "class" && entry.book && entry.book.id !== entry.ref && !entry.book.pdf_asset_id && <Button asChild variant="outline" size="sm">
            <Link to={"/xueyuan/tushuguan?" + new URLSearchParams({ book: entry.book.title })}>查看书籍</Link>
          </Button>}
          {(entry.scope === "personal" || (entry.scope === "class" && entry.book?.id === entry.ref)) &&
            entry.book?.access_url && <Button asChild variant="outline" size="sm">
              <a href={entry.book.access_url} target="_blank" rel="noopener noreferrer">打开来源</a>
            </Button>}
          {entry.scope === "personal" ? <PersonalBookEditor entry={entry} categories={categories} /> :
            <SaveToShelf source={{ scope: entry.scope, ref: entry.ref }} title={entry.book?.title ?? "该收藏"} />}
        </div>
      </article>)}
    </div> : <EmptyView title={active ? "这个分类还没有书" : "我的书架暂无收藏"}
      description="可添加自己的书目，也可收藏学苑馆藏或班级阅读。" />}
  </section>;
}
