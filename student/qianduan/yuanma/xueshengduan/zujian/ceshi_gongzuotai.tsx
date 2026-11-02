import { Button } from "@/gongxiang/jichu/anniu";
import {
  Field,
  FieldGroup,
  FieldLabel,
  FieldLegend,
  FieldSet,
} from "@/gongxiang/jichu/biaodan";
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
import { ToggleGroup, ToggleGroupItem } from "@/gongxiang/jichu/qiehuanzu";
import { cn } from "@/gongxiang/jichu/yangshi";
import { sceneName } from "@/gongxiang/kecheng/changjing";
import { useLesson } from "@/xueshengduan/shuju/kecheng";
import type { Attempt } from "@/xueshengduan/shuju/leixing";
import { useAttemptWorkspace } from "@/xueshengduan/shuju/zuoda";
import {
  ArrowLeft,
  ArrowRight,
  Bookmark,
  Check,
  ChevronLeft,
  ChevronRight,
  Cloud,
  FileCheck2,
  LockKeyhole,
  Save,
} from "lucide-react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { useEffect, useState } from "react";
export function TestWorkspace({
  initial,
  context,
}: {
  initial: Attempt;
  context: ReturnType<typeof useLesson>;
}) {
  const {
    lesson,
    link,
    scene,
    draft,
    part,
    setPart,
    index,
    setIndex,
    saveState,
    error,
    editingLocked,
    hasConflict,
    useServerDraft,
    confirm,
    setConfirm,
    submitting,
    answered,
    thought,
    complete,
    change,
    save,
    blocker,
    submit,
    question,
    choose,
  } = useAttemptWorkspace(initial, context);
  const [replaceDraft, setReplaceDraft] = useState(false);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target && target.closest("input,textarea,select,[contenteditable='true'],dialog")) return;
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (part === "thinking" || !question) return;
      const key = event.key.toUpperCase();
      if (/^[A-Z]$/.test(key)) {
        const option = question.options[key.charCodeAt(0) - 65];
        if (option) { event.preventDefault(); choose(option.id); }
        return;
      }
      if (event.key === "ArrowLeft") { event.preventDefault(); setIndex((value: number) => Math.max(0, value - 1)); }
      if (event.key === "ArrowRight") { event.preventDefault(); setIndex((value: number) => Math.min(initial.questions.length - 1, value + 1)); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [part, question, choose, setIndex, initial.questions.length]);
  const [reloadingDraft, setReloadingDraft] = useState(false);
  return (
    <div className="ye-rongqi ceshi-ye">
      <div className="hang fenli">
        <Link className="fanhu-lianjie" to={link("ketang")}>
          <ArrowLeft size={16} />
          回到教材
        </Link>
        <span className="fuzhu">
          <Cloud size={15} />
          <span role="status">{saveState}</span>
        </span>
      </div>
      <div className="ceshi-yemei">
        <div>
          <div className="meibiao">
            {lesson.course.subject} ·{" "}
            {sceneName(scene, lesson.course.sceneLabels)}
          </div>
          <h1>把理解，写进自己的答案</h1>
          <p>
            {lesson.course.title} · 完成选择题与思考题后，统一提交本章答卷。
          </p>
        </div>
        <Badge variant="outline">
          <LockKeyhole size={13} />
          最终提交后锁定
        </Badge>
      </div>
      <div className="ceshi-buju">
        <aside className="datika">
          <h3>本章答题卡</h3>
          <div className="datika-jindu">
            <b>{answered + thought}</b>
            <span>
              / {initial.questions.length + initial.thinking.length} 题已作答
            </span>
          </div>
          <div className="jindutiao">
            <i
              style={{
                width:
                  ((answered + thought) /
                    Math.max(1, initial.questions.length + initial.thinking.length)) *
                    100 +
                  "%",
              }}
            />
          </div>
          <div className="qukuai-tou">
            <h4>选择题</h4>
            <small>
              {answered}/{initial.questions.length}
            </small>
          </div>
          <div className="tihao-wangge">
            {initial.questions.map((q, i) => (
              <button
                key={q.id}
                aria-label={"选择题 " + (i + 1)}
                aria-current={
                  part === "choice" && index === i ? "step" : undefined
                }
                className={cn(
                  draft.answers[q.id]?.length && "yida",
                  part === "choice" && index === i && "active",
                  draft.marked.includes(q.id) && "biaoji",
                )}
                onClick={() => {
                  setPart("choice");
                  setIndex(i);
                }}
              >
                {i + 1}
              </button>
            ))}
          </div>
          <div className="qukuai-tou">
            <h4>思考题</h4>
            <small>
              {thought}/{initial.thinking.length}
            </small>
          </div>
          <div className="tihao-wangge">
            {initial.thinking.map((q, i) => (
              <button
                key={q.id}
                className={cn(
                  draft.thoughts[q.id]?.trim() && "yida",
                  part === "thinking" && "active",
                )}
                onClick={() => {
                  setPart("thinking");
                  setTimeout(
                    () =>
                      document.getElementById(q.id)?.scrollIntoView({
                        behavior: "smooth",
                        block: "center",
                      }),
                    50,
                  );
                }}
                aria-label={"思考题 " + (i + 1)}
              >
                {i + 1}
              </button>
            ))}
          </div>
          <div className="datika-tuli">
            <span>
              <i />
              未答
            </span>
            <span>
              <i className="yida" />
              已答
            </span>
            <span>
              <i className="biaoji" />
              标记
            </span>
          </div>
          <p>思考题不自动评分。整章提交后，统一开放参考答案与解析。</p>
          <Button
            variant="outline"
            className="kuan-anniu"
            disabled={saveState === "正在保存…" || editingLocked}
            onClick={() => void save().catch(() => {})}
          >
            <Save data-icon="inline-start" />
            保存当前草稿
          </Button>
          <Button className="kuan-anniu" onClick={() => setConfirm(true)}>
            <FileCheck2 data-icon="inline-start" />
            检查并提交本章
          </Button>
        </aside>
        <div className="ceshi-zhu">
          <ToggleGroup
            type="single"
            value={part}
            onValueChange={(v) => v && setPart(v)}
            aria-label="作答部分"
          >
            <ToggleGroupItem value="choice">
              选择题{" "}
              <span>
                {answered}/{initial.questions.length}
              </span>
            </ToggleGroupItem>
            <ToggleGroupItem value="thinking">
              思考题{" "}
              <span>
                {thought}/{initial.thinking.length}
              </span>
            </ToggleGroupItem>
          </ToggleGroup>
          {error && (
            <div className="biaodan-cuowu" role="alert">
              {error}{" "}
              <Button
                size="sm"
                variant="outline"
                onClick={() => {
                  void navigator.clipboard
                    .writeText(JSON.stringify(draft, null, 2))
                    .then(
                      () =>
                        toast.success("当前草稿已复制，可妥善保存后重新载入。"),
                      () => toast.error("复制失败，请手动备份作答。"),
                    );
                }}
              >
              复制当前草稿
              </Button>
              {hasConflict && <Button size="sm" variant="outline" onClick={() => setReplaceDraft(true)}>读取服务器答卷</Button>}
            </div>
          )}
          {part === "choice" && question ? (
            <article className="xuanze-ka">
              <div className="hang fenli">
                <span className="ti-metadata">
                  第 {String(index + 1).padStart(2, "0")} 题 /{" "}
                  {initial.questions.length}{" "}
                  <Badge variant="secondary">
                    {question.type === "single" ? "单选题" : "多选题"}
                  </Badge>
                </span>
                <Button
                  variant="ghost"
                  size="sm"
                  aria-pressed={draft.marked.includes(question.id)}
                  disabled={editingLocked}
                  onClick={() =>
                    change((old) => ({
                      ...old,
                      marked: old.marked.includes(question.id)
                        ? old.marked.filter((v) => v !== question.id)
                        : [...old.marked, question.id],
                    }))
                  }
                >
                  <Bookmark
                    fill={
                      draft.marked.includes(question.id)
                        ? "currentColor"
                        : "none"
                    }
                    data-icon="inline-start"
                  />
                  {draft.marked.includes(question.id) ? "已标记" : "标记此题"}
                </Button>
              </div>
              <FieldSet>
                <FieldLegend>{question.text}</FieldLegend>
                <FieldGroup className="xuanxiang-liebiao">
                  {question.options.map((o) => (
                    <Field
                      key={o.id}
                      orientation="horizontal"
                      className={cn(
                        "xuanxiang",
                        draft.answers[question.id]?.includes(o.id) &&
                          "selected",
                      )}
                    >
                      <label>
                        <input
                          type={
                            question.type === "single" ? "radio" : "checkbox"
                          }
                          name={question.id}
                          disabled={editingLocked}
                          checked={
                            draft.answers[question.id]?.includes(o.id) || false
                          }
                          onChange={() => choose(o.id)}
                        />
                        <span className="xuanxiang-bianhao">{o.id}</span>
                        <span>{o.text}</span>
                        {draft.answers[question.id]?.includes(o.id) && (
                          <Check size={17} />
                        )}
                      </label>
                    </Field>
                  ))}
                </FieldGroup>
              </FieldSet>
              <div className="ceshi-tishi">
                {question.type === "single"
                  ? "请选择一个答案。"
                  : "本题有多个正确选项，请选择所有符合条件的选项。"}
                提交前可以修改。
              </div>
              <div className="hang fenli ti-anniu">
                <Button
                  variant="outline"
                  disabled={index === 0}
                  onClick={() => setIndex((i) => i - 1)}
                >
                  <ChevronLeft data-icon="inline-start" />
                  上一题
                </Button>
                <span className="fuzhu">
                  {draft.answers[question.id]?.length
                    ? "本题已作答"
                    : "本题尚未作答"}
                </span>
                <Button
                  onClick={() =>
                    index < initial.questions.length - 1
                      ? setIndex((i) => i + 1)
                      : setPart("thinking")
                  }
                >
                  {index < initial.questions.length - 1
                    ? "下一题"
                    : "前往思考题"}
                  <ChevronRight data-icon="inline-end" />
                </Button>
              </div>
            </article>
          ) : (
            <div className="sikao-qu">
              <div className="sikao-shuoming">
                <BookNote />
                整理思路，没有唯一的表达方式。思考题不评分，随整章答卷一起提交。
              </div>
              {initial.thinking.map((q, i) => (
                <article id={q.id} className="sikao-ka" key={q.id}>
                  <FieldGroup>
                    <Field>
                      <FieldLabel htmlFor={"answer-" + q.id}>
                        <span className="sikao-bianhao">0{i + 1}</span>
                        {q.text}
                      </FieldLabel>
                      <p>{q.hint}</p>
                      <Textarea
                        id={"answer-" + q.id}
                        disabled={editingLocked}
                        aria-label={"思考题 " + (i + 1) + " 作答"}
                        value={draft.thoughts[q.id] || ""}
                        onChange={(e) =>
                          change((old) => ({
                            ...old,
                            thoughts: {
                              ...old.thoughts,
                              [q.id]: e.target.value,
                            },
                          }))
                        }
                        placeholder="用自己的话，写下你的理解…"
                        maxLength={10000}
                        rows={5}
                      />
                      <small>
                        {(draft.thoughts[q.id] || "").length} / 10000 字 ·
                        与本章答卷一起保存
                      </small>
                    </Field>
                  </FieldGroup>
                </article>
              ))}
              <div className="hang fenli">
                <Button variant="outline" onClick={() => setPart("choice")}>
                  <ArrowLeft data-icon="inline-start" />
                  回看选择题
                </Button>
                <Button onClick={() => setConfirm(true)}>
                  检查并提交本章
                  <ArrowRight data-icon="inline-end" />
                </Button>
              </div>
            </div>
          )}
        </div>
      </div>
      <Dialog open={replaceDraft} onOpenChange={(open) => !reloadingDraft && setReplaceDraft(open)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>使用服务器上的答卷？</DialogTitle>
            <DialogDescription>这会替换本页及本机保存的草稿。若需要保留本地作答，请先取消并复制当前草稿。</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" disabled={reloadingDraft} onClick={() => setReplaceDraft(false)}>保留本地草稿</Button>
            <Button disabled={reloadingDraft} onClick={async () => {
              setReloadingDraft(true);
              try { await useServerDraft(); setReplaceDraft(false); }
              catch (failure) { toast.error((failure as Error).message); }
              finally { setReloadingDraft(false); }
            }}>{reloadingDraft ? "正在读取…" : "替换为服务器答卷"}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      <Dialog open={confirm} onOpenChange={(v) => !submitting && setConfirm(v)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>
              {complete ? "确认提交本章答卷？" : "还有一些思考等待完成"}
            </DialogTitle>
            <DialogDescription>
              选择题与思考题一并提交。服务确认后将锁定作答，并开放参考答案与解析。
            </DialogDescription>
          </DialogHeader>
          <div className="tijiao-qingdan">
            <span>
              选择题
              <strong>
                {answered} / {initial.questions.length}
              </strong>
            </span>
            <span>
              思考题
              <strong>
                {thought} / {initial.thinking.length}
              </strong>
            </span>
            <small>思考题不自动评分；客观题结果将单独展示。</small>
          </div>
          {!complete && <p>请完成所有题目再提交，已填写内容可先保存。</p>}
          <DialogFooter>
            <Button
              variant="outline"
              disabled={submitting}
              onClick={() => setConfirm(false)}
            >
              继续检查
            </Button>
            <Button
              disabled={!complete || submitting}
              onClick={() => void submit()}
            >
              {submitting ? "正在提交…" : "确认最终提交"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      <Dialog
        open={blocker.state === "blocked"}
        onOpenChange={(v) =>
          !v && blocker.state === "blocked" && blocker.reset()
        }
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>先保存这次思考</DialogTitle>
            <DialogDescription>
              当前还有未保存的作答。保存成功后再离开，避免丢失内容。
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => blocker.state === "blocked" && blocker.reset()}
            >
              继续作答
            </Button>
            <Button
              onClick={() =>
                void save().then(
                  () => {
                    if (blocker.state === "blocked") blocker.proceed();
                  },
                  () => {},
                )
              }
            >
              保存并离开
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
function BookNote() {
  return <FileCheck2 size={18} />;
}
