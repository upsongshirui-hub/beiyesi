import { Button } from "@/gongxiang/jichu/anniu";
import { Field, FieldGroup, FieldLabel } from "@/gongxiang/jichu/biaodan";
import { Badge } from "@/gongxiang/jichu/biaoqian";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/gongxiang/jichu/duihuakuang";
import { EmptyView, ErrorView, Loading } from "@/gongxiang/jichu/fankui";
import { Input } from "@/gongxiang/jichu/shurukuang";
import { PageHeading } from "@/gongxiang/jichu/yemei";
import { dateText } from "@/gongxiang/jichu/shijian";
import { api, ApiError, post } from "@/gongxiang/jiekou/qingqiu";
import type { ClassroomJoinRequest } from "@/xueshengduan/shuju/leixing";
import { useDashboard } from "@/xueshengduan/shuju/shouye";
import { CourseCard } from "@/xueshengduan/zujian/kecheng_ka";
import { useSession } from "@/yingyong/huihua";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, GraduationCap, Plus, RefreshCw, Users } from "lucide-react";
import { useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { ClassroomAcademy } from "@/xueyuan/banji_ziliao";

const statusLabels: Record<ClassroomJoinRequest["status"], string> = {
  pending: "历史申请待处理", approved: "已加入", rejected: "未通过", cancelled: "已撤销",
};

export default function Classes() {
  const { user } = useSession();
  const { classId } = useParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const open = searchParams.get("join") === "1";
  function setOpen(next: boolean) {
    const params = new URLSearchParams(searchParams);
    if (next) params.set("join", "1"); else params.delete("join");
    setSearchParams(params, { replace: true });
  }
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [cancelBusy, setCancelBusy] = useState("");
  const [leaveTarget, setLeaveTarget] = useState<{ id: string; name: string } | null>(null);
  const [leaveBusy, setLeaveBusy] = useState(false);
  const [error, setError] = useState("");
  const joinAttempt = useRef<{ code: string; key: string } | null>(null);
  const cancelAttempts = useRef(new Map<string, string>());
  const leaveAttempts = useRef(new Map<string, string>());
  const q = useDashboard();
  const requests = useQuery({
    queryKey: ["classroom-join-requests", user?.id, user?.tenantId],
    queryFn: ({ signal }) => api<{ items: ClassroomJoinRequest[] }>("/student/classroom-join-requests", { signal }),
    refetchInterval: 15_000,
    refetchOnWindowFocus: true,
  });
  async function refresh() {
    await Promise.all([
      qc.invalidateQueries({ queryKey: ["dashboard"] }),
      qc.invalidateQueries({ queryKey: ["classroom-join-requests"] }),
    ]);
  }
  async function join(e: React.FormEvent) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    const normalizedCode = code.trim().toUpperCase();
    if (joinAttempt.current?.code !== normalizedCode) joinAttempt.current = { code: normalizedCode, key: crypto.randomUUID() };
    try {
      const result = await post<{ classroom_name: string; status: "approved"; already_member: boolean }>(
        "/classroom-join-requests", { join_code: normalizedCode }, "POST", joinAttempt.current.key);
      joinAttempt.current = null;
      await refresh();
      setOpen(false);
      setCode("");
      toast.success(result.already_member ? "你已在「" + result.classroom_name + "」中。" : "已成功加入「" + result.classroom_name + "」。");
    } catch (e) {
      if (e instanceof ApiError && e.status < 500) joinAttempt.current = null;
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function cancel(request: ClassroomJoinRequest) {
    if (cancelBusy) return;
    setCancelBusy(request.id);
    const operation = request.id + ":" + request.revision_no;
    if (!cancelAttempts.current.has(operation)) cancelAttempts.current.set(operation, crypto.randomUUID());
    try {
      await post("/classroom-join-requests/" + encodeURIComponent(request.id) + "/cancel",
        { expected_revision_no: request.revision_no }, "POST", cancelAttempts.current.get(operation));
      cancelAttempts.current.delete(operation);
      await refresh();
      toast.success("入班申请已撤销。");
    } catch (e) {
      if (e instanceof ApiError && e.status < 500) cancelAttempts.current.delete(operation);
      toast.error((e as Error).message);
      await refresh();
    } finally {
      setCancelBusy("");
    }
  }
  async function confirmLeave() {
    if (!leaveTarget || leaveBusy) return;
    setLeaveBusy(true);
    const targetId = leaveTarget.id;
    const targetName = leaveTarget.name;
    if (!leaveAttempts.current.has(targetId)) leaveAttempts.current.set(targetId, crypto.randomUUID());
    try {
      await post("/student/classrooms/" + encodeURIComponent(targetId) + "/leave",
        {}, "POST", leaveAttempts.current.get(targetId));
      leaveAttempts.current.delete(targetId);
      setLeaveTarget(null);
      await refresh();
      toast.success("已退出「" + targetName + "」。");
      if (classId === targetId) navigate("/geren/banji", { replace: true });
    } catch (e) {
      if (e instanceof ApiError && e.status < 500) leaveAttempts.current.delete(targetId);
      toast.error((e as Error).message);
      await refresh();
    } finally {
      setLeaveBusy(false);
    }
  }
  if (q.isPending) return <Loading />;
  if (q.error) return <ErrorView error={q.error} retry={() => void q.refetch()} />;
  const current = q.data.classes.find((c) => c.id === classId);
  const scene = `banji:${classId}` as const;
  const courses = current ? q.data.courses.filter((course) => current.courses.includes(course.id) && course.scenes.includes(scene)) : [];
  return (
    <div className="geren-neirong">
      {classId && <Link to="/geren/banji" className="fanhu-lianjie"><ArrowLeft size={16} />全部班级</Link>}
      <PageHeading level={2} eyebrow="LEARN TOGETHER" title={current?.name || "我的班级"}
        description={current ? current.teacher + " · " + current.term : "输入老师发放的课程／班级码，即可加入课堂。"}
        action={<Button onClick={() => setOpen(true)}><Plus data-icon="inline-start" />加入班级</Button>}
      />
      {classId ? (current ? (
        <>
          <div className="banji-hengfu">
            <GraduationCap size={42} />
            <div><h2>这学期，一起把知识学明白</h2><p>{current.members} 位同学 · {current.courses.length} 门章课程</p></div>
            <div className="banji-hengfu-you">
              <Badge variant="outline">已加入</Badge>
              <Button type="button" variant="destructive" size="sm" className="banji-tuichu-btn"
                onClick={() => setLeaveTarget({ id: current.id, name: current.name })}>退出班级</Button>
            </div>
          </div>
          <ClassroomAcademy classroomId={current.id} />
          {courses.length ? <div className="kecheng-wangge">
            {courses.map((course) => <CourseCard key={course.id} course={course} scene={scene}
              progress={q.data.progress[course.id + "|" + scene]} />)}
          </div> : <EmptyView title="已加入班级，课程待发布" description="老师发布课程后，你将在这里看到课程内容。" />}
        </>
      ) : <EmptyView title="暂时无法访问这个班级" description="你尚未加入这个班级，或班级已停用。请向老师获取有效的课程／班级码后加入。" />) : (
        <>
          <div className="banji-wangge">
            {q.data.classes.map((c) => (
              <Link to={"/geren/banji/" + encodeURIComponent(c.id)} className="banji-daka" key={c.id}>
                <div className="hang fenli"><span className="banji-icon"><GraduationCap size={29} /></span><Badge variant="outline">已加入</Badge></div>
                <h2>{c.name}</h2><p>{c.term}</p>
                <div className="hang"><span>{c.teacher}</span><span className="fuzhu"><Users size={15} />{c.members} 位同学</span></div>
                <div className="hang fenli"><span>{c.courses.length} 门章课程</span><ArrowRight size={20} /></div>
              </Link>
            ))}
            {!q.data.classes.length && <EmptyView title="还没有已加入的班级" description="向任课老师获取课程／班级码，点击右上方「加入班级」即可加入。" />}
          </div>
          <section className="jicheng-shenqing" aria-label="入班记录">
            <div className="qukuai-tou">
              <div><h2>入班记录</h2><p className="fuzhu">输入有效代码即可直接加入。有历史待处理申请时，重新输入老师的当前代码即可加入。</p></div>
              <Button variant="outline" size="sm" disabled={q.isFetching || requests.isFetching} onClick={() => void refresh()}><RefreshCw size={14} />刷新状态</Button>
            </div>
            {requests.isPending ? <Loading label="正在读取入班记录…" /> :
              requests.error ? <ErrorView error={requests.error} retry={() => void requests.refetch()} /> :
              requests.data.items.length ? <ul className="jicheng-shenqing-liebiao">
                {requests.data.items.map((request) => (
                  <li key={request.id} className={"jicheng-shenqing-hang " + request.status}>
                    <div>
                      <strong>{request.classroom_name}</strong>
                      <p><Badge variant="outline">{statusLabels[request.status]}</Badge><time>{dateText(request.requested_at)}</time></p>
                      {request.decision_reason && <p className="fuzhu">说明：{request.decision_reason}</p>}
                    </div>
                    {request.status === "pending" && <Button variant="outline" size="sm" disabled={!!cancelBusy} onClick={() => void cancel(request)}>{cancelBusy === request.id ? "正在撤销…" : "撤销申请"}</Button>}
                    {request.status === "approved" && q.data.classes.some((c) => c.id === request.classroom_id) && (
                      <div className="jicheng-shenqing-caozuo">
                        <Button asChild variant="outline" size="sm"><Link to={"/geren/banji/" + encodeURIComponent(request.classroom_id)}>进入班级</Link></Button>
                        <Button type="button" variant="destructive" size="sm" className="banji-tuichu-btn"
                          onClick={() => setLeaveTarget({ id: request.classroom_id, name: request.classroom_name })}>退出班级</Button>
                      </div>
                    )}
                  </li>
                ))}
              </ul> : <p className="fuzhu">还没有入班记录。向任课老师获取课程／班级码后即可加入。</p>}
          </section>
        </>
      )}
      <Dialog open={open} onOpenChange={(next) => { if (!busy) { setOpen(next); setError(""); } }}>
        <DialogContent>
          <DialogHeader><DialogTitle>加入班级</DialogTitle><DialogDescription>输入老师发放的课程／班级码。代码验证通过后，你会立即加入对应班级。</DialogDescription></DialogHeader>
          <form onSubmit={join}>
            <FieldGroup><Field>
              <FieldLabel htmlFor="class-code">课程／班级码</FieldLabel>
              <Input id="class-code" value={code} disabled={busy} onChange={(e) => setCode(e.target.value.toUpperCase())}
                placeholder="输入老师提供的 8 位代码" autoComplete="off" required minLength={6} maxLength={16} />
              {error && <p role="alert" className="biaodan-cuowu">{error}</p>}
            </Field></FieldGroup>
            <DialogFooter className="mt-6">
              <Button type="button" variant="outline" disabled={busy} onClick={() => setOpen(false)}>取消</Button>
              <Button type="submit" disabled={busy || !code.trim()}>{busy ? "正在加入…" : "确认加入"}</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
      <Dialog open={!!leaveTarget} onOpenChange={(next) => { if (!next && !leaveBusy) setLeaveTarget(null); }}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>确认退出班级</DialogTitle>
            <DialogDescription>
              确定退出「{leaveTarget?.name}」吗？退出后将不再显示该班级的专属课程和班级资料；如需重新加入，可重新输入老师发放的课程／班级码。
            </DialogDescription>
          </DialogHeader>
          <DialogFooter className="mt-6">
            <Button type="button" variant="outline" disabled={leaveBusy} onClick={() => setLeaveTarget(null)}>取消</Button>
            <Button type="button" variant="destructive" className="banji-tuichu-btn" disabled={leaveBusy} onClick={() => void confirmLeave()}>
              {leaveBusy ? "正在退出…" : "确认退出"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
