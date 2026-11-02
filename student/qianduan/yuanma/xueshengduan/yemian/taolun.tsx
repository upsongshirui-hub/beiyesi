import { Button } from "@/gongxiang/jichu/anniu";
import { Field, FieldGroup, FieldLabel } from "@/gongxiang/jichu/biaodan";
import { Badge } from "@/gongxiang/jichu/biaoqian";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/gongxiang/jichu/duihuakuang";
import { Textarea } from "@/gongxiang/jichu/duohang_shuru";
import { EmptyView, ErrorView, Loading } from "@/gongxiang/jichu/fankui";
import { dateText } from "@/gongxiang/jichu/shijian";
import { Input } from "@/gongxiang/jichu/shurukuang";
import { PageHeading } from "@/gongxiang/jichu/yemei";
import { api, post } from "@/gongxiang/jiekou/qingqiu";
import { sceneName } from "@/gongxiang/kecheng/changjing";
import { useLesson } from "@/xueshengduan/shuju/kecheng";
import type { Topic } from "@/xueshengduan/shuju/leixing";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  MessageCircle,
  PenLine,
  Pin,
  Search,
  Users,
} from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { ActivityUnavailable } from "../zujian/kecheng_huodong";
export default function Discussion() {
  const c = useLesson();
  const [search, setSearch] = useState(""),
    [selected, setSelected] = useState<string | null>(null),
    [open, setOpen] = useState(false),
    [title, setTitle] = useState(""),
    [body, setBody] = useState(""),
    [reply, setReply] = useState(""),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const q = useQuery({
    queryKey: ["topics", ...c.key, c.content.data?.version],
    queryFn: ({ signal }) => api<Topic[]>(c.path("/topics"), { signal }),
    enabled: c.content.data?.course.capabilities?.discussion === true,
  });
  async function publish(e: React.FormEvent, replying = false) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await post(
        c.path(replying ? "/topics/" + selected : "/topics"),
        replying
          ? { body: reply, version: c.content.data?.version }
          : { title, body, version: c.content.data?.version },
      );
      await q.refetch();
      setOpen(false);
      setTitle("");
      setBody("");
      setReply("");
      toast.success(replying ? "回复已发布。" : "话题已发布。");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (c.content.error || q.error)
    return (
      <ErrorView
        error={c.content.error || q.error}
        retry={() => { if (c.content.error) void c.content.refetch(); else void q.refetch(); }}
      />
    );
  if (c.content.data && !c.content.data.course.capabilities?.discussion)
    return <ActivityUnavailable title="本章讨论" back={c.link("ketang")} />;
  if (c.content.isPending || q.isPending) return <Loading />;
  const current = q.data.find((t) => t.id === selected);
  const rows = q.data
    .filter((t) => (t.title + t.body).includes(search))
    .sort(
      (a, b) =>
        Number(b.pinned) - Number(a.pinned) ||
        b.createdAt.localeCompare(a.createdAt),
    );
  return (
    <div className="ye-rongqi">
      <Link to={c.link("ketang")} className="fanhu-lianjie">
        <ArrowLeft size={16} />
        回到课堂
      </Link>
      <PageHeading
        eyebrow={
          c.content.data.course.subject + " · " + c.content.data!.course.title
        }
        title={current ? "在交流中，走近理解" : "让一个问题，遇见更多思考"}
        description={
          "本章讨论 · " + sceneName(c.scene, c.content.data?.course.sceneLabels)
        }
        action={
          <Button
            onClick={() => {
              setOpen(true);
              setError("");
            }}
          >
            <PenLine data-icon="inline-start" />
            发起讨论
          </Button>
        }
      />
      <div className="taolun-buju">
        <div>
          {current ? (
            <>
              <Button
                variant="ghost"
                onClick={() => {
                  setSelected(null);
                  setError("");
                }}
              >
                <ArrowLeft data-icon="inline-start" />
                全部话题
              </Button>
              <article className="huati-xiangqing">
                <div className="hang">
                  {current.pinned && (
                    <Badge variant="secondary">
                      <Pin size={12} />
                      教师置顶
                    </Badge>
                  )}
                  <span className="fuzhu">{dateText(current.createdAt)}</span>
                </div>
                <h2>{current.title}</h2>
                <div className="huati-yonghu">
                  <span className="touxiang">{current.author.slice(0, 1)}</span>
                  <strong>{current.author}</strong>
                  {current.role === "teacher" && (
                    <Badge variant="outline">教师</Badge>
                  )}
                </div>
                <p className="baoliu-huanhang">{current.body}</p>
                <div className="huifu-liebiao">
                  <h3>{current.replies.length} 条回复</h3>
                  {current.replies.map((r) => (
                    <article key={r.id}>
                      <div className="hang">
                        <span className="touxiang">{r.author.slice(0, 1)}</span>
                        <strong>{r.author}</strong>
                        <time>{dateText(r.createdAt)}</time>
                      </div>
                      <p className="baoliu-huanhang">{r.body}</p>
                    </article>
                  ))}
                </div>
                <form onSubmit={(e) => void publish(e, true)}>
                  <FieldGroup>
                    <Field>
                      <FieldLabel htmlFor="reply">写下你的回应</FieldLabel>
                      <Textarea
                        id="reply"
                        value={reply}
                        onChange={(e) => setReply(e.target.value)}
                        placeholder="分享你的理解，或进一步描述问题…"
                        required
                        maxLength={5000}
                        rows={4}
                      />
                    </Field>
                  </FieldGroup>
                  {error && (
                    <p role="alert" className="biaodan-cuowu">
                      {error}
                    </p>
                  )}
                  <Button
                    className="mt-4"
                    type="submit"
                    disabled={busy || !reply.trim()}
                  >
                    {busy ? "发布中…" : "发布回复"}
                    <ArrowRight data-icon="inline-end" />
                  </Button>
                </form>
              </article>
            </>
          ) : (
            <>
              <div className="sousuo-shuru taolun-sousuo">
                <Search size={17} />
                <Input
                  aria-label="搜索本章讨论"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="搜索本章问题与讨论…"
                />
              </div>
              <div className="huati-liebiao">
                {rows.length ? (
                  rows.map((t) => (
                    <button
                      className="huati-hang"
                      key={t.id}
                      onClick={() => {
                        setSelected(t.id);
                        setError("");
                        setReply("");
                      }}
                    >
                      <div>
                        <div className="hang">
                          {t.pinned && (
                            <Badge variant="secondary">
                              <Pin size={12} />
                              置顶
                            </Badge>
                          )}
                          <span className="fuzhu">
                            {t.author} {t.role === "teacher" ? "· 教师" : ""}
                          </span>
                        </div>
                        <h3>{t.title}</h3>
                        <p>{t.body}</p>
                        <span className="fuzhu">
                          {dateText(t.createdAt)} ·{" "}
                          {c.content.data!.course.title}
                        </span>
                      </div>
                      <span className="huifu-jishu">
                        <MessageCircle size={20} />
                        {t.replies.length}
                      </span>
                    </button>
                  ))
                ) : (
                  <EmptyView
                    title="这里还没有相关讨论"
                    description="发起一个问题，让同学与老师一起思考。"
                  />
                )}
              </div>
            </>
          )}
        </div>
        <aside>
          <section className="bianlan-kuai">
            <span className="banji-icon">
              <Users size={24} />
            </span>
            <h3>这是我们的本章讨论区</h3>
            <p className="fuzhu">
              {c.scene === "gongkai"
                ? "公开课程讨论对有权访问本章的登录用户可见。"
                : "只有本班成员与教师可以参与当前讨论。"}
              公开讨论与班级讨论分别记录。
            </p>
            <div className="taolun-yueding">
              <strong>一起交流，也一起尊重</strong>
              <p>
                围绕课程提问，描述具体情境。未公布的测试答案，请暂时留在自己的答卷里。
              </p>
              <p>你的私人助教会话与学习记录，不会出现在这里。</p>
            </div>
          </section>
          <section className="bianlan-kuai">
            <BookOpen size={22} />
            <h3>带着教材继续想一想</h3>
            <p className="fuzhu">回到知识点，找到问题的起点。</p>
            <Button asChild variant="outline">
              <Link to={c.link("ketang")}>
                回到本章教材
                <ArrowRight data-icon="inline-end" />
              </Link>
            </Button>
          </section>
        </aside>
      </div>
      <Dialog open={open} onOpenChange={(v) => !busy && setOpen(v)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>发起本章讨论</DialogTitle>
            <DialogDescription>
              发布到「{sceneName(c.scene, c.content.data?.course.sceneLabels)}
              」。请围绕教材讨论，避免提前披露测试答案。
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={(e) => void publish(e)}>
            <FieldGroup>
              <Field>
                <FieldLabel htmlFor="topic-title">问题标题</FieldLabel>
                <Input
                  id="topic-title"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="用一句话描述你的问题"
                  required
                  maxLength={100}
                />
              </Field>
              <Field>
                <FieldLabel htmlFor="topic-body">具体内容</FieldLabel>
                <Textarea
                  id="topic-body"
                  value={body}
                  onChange={(e) => setBody(e.target.value)}
                  placeholder="可以描述你尝试过的操作与不理解的地方。"
                  required
                  maxLength={5000}
                  rows={5}
                />
              </Field>
            </FieldGroup>
            {error && (
              <p role="alert" className="biaodan-cuowu">
                {error}
              </p>
            )}
            <DialogFooter className="mt-6">
              <Button
                type="button"
                variant="outline"
                onClick={() => setOpen(false)}
                disabled={busy}
              >
                取消
              </Button>
              <Button
                disabled={busy || !title.trim() || !body.trim()}
                type="submit"
              >
                {busy ? "发布中…" : "发布讨论"}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
