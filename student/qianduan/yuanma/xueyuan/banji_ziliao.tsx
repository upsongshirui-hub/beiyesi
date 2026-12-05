import { ArrowUpRight, BookOpen, MessageSquare } from "lucide-react";
import { Link } from "react-router-dom";
import { Button } from "@/gongxiang/jichu/anniu";
import { ErrorView, Loading } from "@/gongxiang/jichu/fankui";
import { SaveToShelf } from "./shoucang";
import { academyAssetUrl, useAcademy, type ClassResource } from "./shuju";
import "./yangshi.css";

export function ClassroomAcademy({ classroomId }: { classroomId: string }) {
  const query = useAcademy<{ items: ClassResource[] }>(
    "/xueyuan/classrooms/" + encodeURIComponent(classroomId) + "/resources",
  );
  if (query.isPending) return <Loading label="正在读取班级阅读…" />;
  if (query.error) return <ErrorView error={query.error} retry={() => void query.refetch()} />;
  if (!query.data.items.length) return null;
  return <section className="xy-class-reading" aria-labelledby="class-academy-title">
    <h2 id="class-academy-title">班级阅读与学者</h2>
    <div className="xy-saved-list">
      {query.data.items.map(item => {
        const book = item.book;
        const isClassBook = book?.id === item.id;
        return <article className="xy-saved-book" key={item.id}>
          {book ? <BookOpen size={22} aria-hidden="true" /> : <MessageSquare size={22} aria-hidden="true" />}
          <div>
            <h3>{[book?.title, item.scholar?.name].filter(Boolean).join(" · ") || "资源已下架"}</h3>
            {item.question && <p>{item.question}</p>}
            {(item.book_unavailable || item.scholar_unavailable) && <p>部分资料已下架。</p>}
          </div>
          <div className="xy-saved-actions">
            {book?.pdf_asset_id && <Button asChild size="sm" variant="outline">
              <a href={academyAssetUrl(book.pdf_asset_id)} target="_blank" rel="noopener">阅读 PDF <ArrowUpRight size={14} /></a>
            </Button>}
            {isClassBook && book?.access_url && <Button asChild size="sm" variant="outline">
              <a href={book.access_url} target="_blank" rel="noopener noreferrer">打开阅读来源 <ArrowUpRight size={14} /></a>
            </Button>}
            {book && !isClassBook && <Button asChild size="sm" variant="outline">
              <Link to={"/xueyuan/tushuguan?" + new URLSearchParams({ book: book.title })}>查看书籍</Link>
            </Button>}
            {book?.id && <SaveToShelf title={book.title} source={{ scope: isClassBook ? "class" : "catalog", ref: book.id }} />}
            {item.scholar && <Button asChild size="sm">
              <Link to={"/xueyuan/xuezhe/" + encodeURIComponent(item.scholar.slug) + "?" +
                new URLSearchParams({ class_resource_id: item.id })}>与 AI 学者讨论</Link>
            </Button>}
          </div>
        </article>;
      })}
    </div>
  </section>;
}
