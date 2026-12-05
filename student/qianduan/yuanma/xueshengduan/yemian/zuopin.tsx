import { Button } from "@/gongxiang/jichu/anniu";
import { Field, FieldDescription, FieldGroup, FieldLabel } from "@/gongxiang/jichu/biaodan";
import { Badge } from "@/gongxiang/jichu/biaoqian";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/gongxiang/jichu/duihuakuang";
import { Textarea } from "@/gongxiang/jichu/duohang_shuru";
import { EmptyView, ErrorView, Loading } from "@/gongxiang/jichu/fankui";
import { Input } from "@/gongxiang/jichu/shurukuang";
import { PageHeading } from "@/gongxiang/jichu/yemei";
import { api, apiResponse, post } from "@/gongxiang/jiekou/qingqiu";
import { useSession } from "@/yingyong/huihua";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, FileCode2, NotebookPen, Plus, RefreshCw, Upload } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { BundleFields, settingsFor, type Bundle, type Config } from "./zuopin-bundle";
import { toast } from "sonner";

// 我的作品：学生上传 HTML、Notebook 或多文件作品包，任课老师在教师端审核，通过后公开在官网「作业展示」。
type Status = "pending" | "approved" | "returned" | "hidden";
interface Work {
  id: string; title: string; subject: string; file_kind: "html" | "ipynb"; type: string; file_name: string; file_size: number;
  classroom_id: string; classroom_name: string; status: Status; revision: number;
  question: string; method: string; findings: string; submitted_at: string; reviewed_at: string | null;
  review: { highlight: string; improve: string }; return_reason: string; featured: boolean;
}
interface WorksResponse { classrooms: { id: string; name: string }[]; items: Work[] }

const SUBJECTS: [string, string][] = [
  ["economics", "微观经济学"], ["finance", "金融学"], ["accounting", "会计学"], ["international-trade", "国际贸易"],
  ["management", "管理学"], ["marketing", "市场营销"], ["econometrics", "计量经济学"], ["economic-data-mining", "经济数据挖掘"], ["other", "其他"],
];
const STATUS: Record<Status, string> = { pending: "等待老师审核", approved: "已公开展出", returned: "需要修改", hidden: "已被老师撤下" };

const blank = { classroom_id: "", subject: "economics", title: "", question: "", method: "", findings: "" };
const when = (value: string | null) => {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "—" : date.toLocaleString("zh-CN", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });
};

export default function Works() {
  const { user } = useSession();
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["student-works", user?.id, user?.tenantId],
    queryFn: ({ signal }) => api<WorksResponse>("/student/works", { signal }),
    refetchOnWindowFocus: true,
  });
  const [editing, setEditing] = useState<Work | null>(null);
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState(blank);
  const [bundle,setBundle]=useState<Bundle|null>(null), [config,setConfig]=useState<Config|null>(null), [dirty,setDirty]=useState(false);
  const [fileLabel,setFileLabel]=useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const acceptBundle=(b:Bundle)=>{setBundle(b);setConfig(settingsFor(b));setDirty(false)};
  function start(work: Work | null) {
    setEditing(work);
    setForm(work ? { classroom_id: work.classroom_id, subject: work.subject, title: work.title, question: work.question, method: work.method, findings: work.findings }
      : { ...blank, classroom_id: q.data?.classrooms[0]?.id || "" });
    setBundle(null);setConfig(null);setDirty(false);setFileLabel("");setError("");setOpen(true);
  }
  async function close() {if(busy)return;setBusy(true);try{if(bundle)await post(`/student/work-bundles/${bundle.id}/discard`);setOpen(false)}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  const refresh = () => qc.invalidateQueries({ queryKey: ["student-works"] });
  const set = (key: keyof typeof blank) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) =>
    setForm((f) => ({ ...f, [key]: e.target.value }));
  async function inspect(file?:File){
    if(busy||(!file&&!editing))return;
    if(file&&(!/\.(zip|html?|ipynb)$/i.test(file.name)||file.size>(/\.zip$/i.test(file.name)?32:24)*1024*1024))return setError('选择 HTML、Notebook（单文件 ≤24 MiB）或 ZIP（≤32 MiB）。');
    setBusy(true);setError('');try{let next:Bundle;
      if(file){const params=new URLSearchParams({classroom_id:form.classroom_id});if(editing)params.set('work_id',editing.id);
        const res=await apiResponse('/student/work-bundles/inspect?'+params,{method:'POST',body:file,headers:{'Content-Type':'application/octet-stream','X-File-Name':encodeURIComponent(file.name)},signal:AbortSignal.timeout(180000)});next=await res.json();}
      else next=await post<Bundle>('/student/works/'+editing!.id+'/bundle-draft');
      if(bundle)await post('/student/work-bundles/'+bundle.id+'/discard').catch(()=>{});acceptBundle(next);setFileLabel(file?.name||'沿用上一版文件');
    }catch(e){setError((e as Error).message)}finally{setBusy(false)}
  }
  async function configure(){if(!bundle||!config)return null;
    if(Object.values(config.hidden).some(v=>!v.trim())){setError('请填写每个作者隐藏文件的理由。');return null}
    if(!config.entry){setError('请选择包内的 HTML 或 Notebook 作为主展示。');return null}
    const b=await post<Bundle>('/student/work-bundles/'+bundle.id+'/configure',config);acceptBundle(b);return b;
  }
  async function save(){if(busy)return null;setBusy(true);setError('');try{return await configure()}catch(e){setError((e as Error).message);return null}finally{setBusy(false)}}
  async function submit(e: React.FormEvent) {
    e.preventDefault();if(busy)return;setError('');if(!bundle)return setError('请先选择要上传的作品，或沿用上一版文件。');
    setBusy(true);try{const b=dirty?await configure():bundle;if(!b)return;if(b.report.errors.length){setError(b.report.errors[0]);return}
      const {subject,title,question,method,findings}=form;
      await post('/student/work-bundles/'+b.id+'/submit',{subject,title,question,method,findings,revision:editing?.revision||0});
      toast.success('作品已提交，等待老师审核。');setOpen(false);setBundle(null);await refresh();
    }catch(e){setError((e as Error).message)}finally{setBusy(false)}
  }

  async function withdraw(work: Work) {
    if (!window.confirm("撤回后，老师将看不到这件作品。确定撤回「" + work.title + "」吗？")) return;
    try {
      await post("/student/works/" + encodeURIComponent(work.id) + "/withdraw", { revision: work.revision });
      toast.success("作品已撤回。");
    } catch (err) {
      toast.error((err as Error).message);
    }
    await refresh();
  }

  if (q.isPending) return <Loading label="正在读取你的作品…" />;
  if (q.error) return <ErrorView error={q.error} retry={() => void q.refetch()} />;
  const { classrooms, items } = q.data;
  return (
    <div className="zuopin-ye">
      <PageHeading eyebrow="MY WORK" title="我的作品"
        description="上传 HTML、Notebook 或多文件作品包。任课老师审核通过后，作品和老师的点评会公开在官网「作业展示」。"
        action={<Button onClick={() => start(null)} disabled={!classrooms.length}><Plus data-icon="inline-start" />提交作品</Button>}
      />
      <ol className="zuopin-liucheng" aria-label="作品怎样公开">
        <li><b>1</b>在这里提交作品</li><li><b>2</b>任课老师审核、写点评</li><li><b>3</b>通过后公开在「作业展示」</li>
      </ol>
      {!classrooms.length && <EmptyView title="先加入班级，再提交作品" description="作品会交给你所在班级的任课老师审核。向老师获取课程／班级码后即可加入。"
        action={<Button asChild variant="outline"><Link to="/geren/banji?join=1">加入班级</Link></Button>} />}
      {classrooms.length > 0 && (items.length ? (
        <>
          <div className="zuopin-tou"><h2>已提交 <small>{items.length} 件</small></h2>
            <Button variant="outline" size="sm" disabled={q.isFetching} onClick={() => void refresh()}><RefreshCw size={14} />刷新状态</Button></div>
          <ul className="zuopin-liebiao">
            {items.map((work) => (
              <li key={work.id} className={"zuopin-hang " + work.status}>
                <span className={"zuopin-leixing " + work.file_kind} aria-hidden="true">{work.file_kind === "ipynb" ? <NotebookPen size={20} /> : <FileCode2 size={20} />}</span>
                <div className="zuopin-xinxi">
                  <strong>{work.title}</strong>
                  <p><Badge variant="outline">{STATUS[work.status]}</Badge><span>{work.classroom_name}</span><span>{work.type}</span><time>提交于 {when(work.submitted_at)}</time></p>
                  {work.status === "returned" && <p className="zuopin-yijian"><b>老师的修改意见：</b>{work.return_reason}</p>}
                  {work.status === "approved" && (work.review.highlight || work.review.improve) && (
                    <p className="zuopin-yijian hao">{work.review.highlight && <><b>亮点：</b>{work.review.highlight}</>}{work.review.highlight && work.review.improve && "　"}{work.review.improve && <><b>可改进：</b>{work.review.improve}</>}</p>)}
                </div>
                <div className="zuopin-caozuo">
                  <Button asChild variant="ghost" size="sm"><a href={"/api/v1/student/works/" + encodeURIComponent(work.id) + "/content"} target="_blank" rel="noopener">预览</a></Button>
                  {work.status === "approved" && <Button variant="outline" size="sm" onClick={()=>start(work)}>提交新版本</Button>}
                  {work.status === "approved" && <Button asChild variant="outline" size="sm"><a href={"/assignments?work=" + encodeURIComponent(work.id)} target="_blank" rel="noopener">在作业展示中查看<ExternalLink size={14} /></a></Button>}
                  {work.status === "returned" && <Button size="sm" onClick={() => start(work)}>修改后重新提交</Button>}
                  {work.status === "pending" && <Button variant="outline" size="sm" onClick={() => start(work)}>修改</Button>}
                  {(work.status === "pending" || work.status === "returned") && <Button variant="ghost" size="sm" onClick={() => void withdraw(work)}>撤回</Button>}
                </div>
              </li>
            ))}
          </ul>
        </>
      ) : <EmptyView title="还没有提交过作品" description="把课上做的 HTML、Notebook 或多文件作品包提交给老师，通过后就能在官网展出。"
        action={<Button onClick={() => start(null)}><Upload data-icon="inline-start" />提交第一件作品</Button>} />)}

      <Dialog open={open} onOpenChange={(next) => { if (!next) void close(); }}>
        <DialogContent className="zuopin-duihua">
          <DialogHeader>
            <DialogTitle>{editing ? "修改并重新提交" : "提交作品"}</DialogTitle>
            <DialogDescription>老师审核时会看到这些说明；通过后，标题和三段说明会和作品一起公开，作者只显示姓氏。</DialogDescription>
          </DialogHeader>
          <form onSubmit={submit}>
            <FieldGroup>
              <div className="zuopin-liang">
                <Field>
                  <FieldLabel htmlFor="work-class">提交给哪个班级</FieldLabel>
                  <select id="work-class" className="zuopin-xuanze" value={form.classroom_id} onChange={set("classroom_id")} disabled={busy || !!editing || !!bundle} required>
                    {classrooms.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                  </select>
                </Field>
                <Field>
                  <FieldLabel htmlFor="work-subject">学科</FieldLabel>
                  <select id="work-subject" className="zuopin-xuanze" value={form.subject} onChange={set("subject")} disabled={busy}>
                    {SUBJECTS.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
                  </select>
                </Field>
              </div>
              <Field>
                <FieldLabel htmlFor="work-title">作品标题</FieldLabel>
                <Input id="work-title" value={form.title} onChange={set("title")} disabled={busy} required minLength={2} maxLength={60}
                  placeholder="用一个问题做标题，例如：校园咖啡涨价后，学生会换店吗？" />
              </Field>
              <Field>
                <FieldLabel htmlFor="work-question">研究问题</FieldLabel>
                <Textarea id="work-question" value={form.question} onChange={set("question")} disabled={busy} required minLength={4} maxLength={600} rows={2}
                  placeholder="你想回答什么问题？为什么值得研究？" />
              </Field>
              <Field>
                <FieldLabel htmlFor="work-method">方法与证据</FieldLabel>
                <Textarea id="work-method" value={form.method} onChange={set("method")} disabled={busy} maxLength={1200} rows={2}
                  placeholder="用了什么数据、问卷或模型？样本有多大？" />
              </Field>
              <Field>
                <FieldLabel htmlFor="work-findings">主要发现</FieldLabel>
                <Textarea id="work-findings" value={form.findings} onChange={set("findings")} disabled={busy} maxLength={1200} rows={2}
                  placeholder="最重要的一两条结论是什么？" />
              </Field>
              <Field>
                <FieldLabel htmlFor="work-file">作品文件或 ZIP 项目包</FieldLabel>
                <input id="work-file" type="file" accept=".zip,.html,.htm,.ipynb" disabled={busy} className="zuopin-wenjian" onChange={e=>{const f=e.target.files?.[0];e.target.value='';if(f)void inspect(f)}} />
                <FieldDescription>{fileLabel || "HTML、Notebook 或 ZIP。单文件 ≤24 MiB；ZIP ≤32 MiB，解压后 ≤96 MiB，最多 1500 个文件。压缩前请移除虚拟环境。"}</FieldDescription>
                {editing&&!bundle&&<Button type="button" variant="outline" disabled={busy} onClick={()=>void inspect()}>沿用上一版文件</Button>}
              </Field>
              {bundle&&config&&<BundleFields key={bundle.id} bundle={bundle} config={config} change={c=>{setConfig(c);setDirty(true)}} dirty={dirty} save={save} disabled={busy}/>}
              {error && <p role="alert" className="biaodan-cuowu">{error}</p>}
            </FieldGroup>
            <DialogFooter className="mt-6">
              <Button type="button" variant="outline" disabled={busy} onClick={() => void close()}>取消</Button>
              <Button type="submit" disabled={busy || !bundle || (!dirty && !!bundle.report.errors.length)}>{busy ? "正在处理…" : editing ? "重新提交" : "提交给老师审核"}</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
