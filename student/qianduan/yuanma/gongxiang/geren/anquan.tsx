import { useQuery } from "@tanstack/react-query";
import { KeyRound, ShieldCheck, Monitor, Eye, EyeOff } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { z } from "zod";
import { Button } from "../jichu/anniu";
import { ErrorView, Loading } from "../jichu/fankui";
import { Input } from "../jichu/shurukuang";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from "../jichu/duihuakuang";
import { api, post } from "../jiekou/qingqiu";
import { passwordHint, passwordSchema } from "../jiekou/zhanghao";
const securitySchema = z.object({
  passwordConfigured: z.boolean(),
  otherSessions: z.number().int().nonnegative(),
});
export function AccountSecurity({
  userId,
  account,
  onDirtyChange,
}: {
  userId: string;
  account: string;
  onDirtyChange: (dirty: boolean) => void;
}) {
  const q = useQuery({
    queryKey: ["security", userId],
    queryFn: async ({ signal }) =>
      securitySchema.parse(await api("/me/security", { signal })),
  });
  const [current, setCurrent] = useState(""),
    [password, setPassword] = useState(""),
    [confirm, setConfirm] = useState("");
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [visible, setVisible] = useState(false),
    [revoke, setRevoke] = useState(false);
  useEffect(() => {
    onDirtyChange(Boolean(current || password || confirm));
  }, [current, password, confirm, onDirtyChange]);
  async function change(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    if (!current || !passwordSchema.safeParse(password).success) {
      setError("请输入当前密码。新密码" + passwordHint);
      return;
    }
    if (password !== confirm) {
      setError("两次输入的新密码不一致。");
      return;
    }
    if (password === current) {
      setError("新密码不能与当前密码相同。");
      return;
    }
    setBusy(true);
    try {
      await post("/me/password", {
        currentPassword: current,
        newPassword: password,
      });
      setCurrent("");
      setPassword("");
      setConfirm("");
      await q.refetch();
      toast.success("密码已更新，其他登录会话已退出。");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function revokeOthers() {
    setBusy(true);
    setError("");
    try {
      await post("/me/sessions/revoke-others");
      await q.refetch();
      setRevoke(false);
      toast.success("其他登录会话已退出。");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (q.isPending) return <Loading />;
  if (q.error)
    return <ErrorView error={q.error} retry={() => void q.refetch()} />;
  return (
    <div className="geren-biaodan">
      <div className="geren-biaoti">
        <span className="meibiao">ACCOUNT & SECURITY</span>
        <h2>安心学习，妥善保护你的账号</h2>
        <p>请妥善保管密码，及时退出不再使用的登录会话。</p>
      </div>
      <div className="anquan-xinxi">
        <ShieldCheck size={22} />
        <div>
          <strong>{account}</strong>
          <span>当前账号 · 个人设置仅对自己可见</span>
        </div>
      </div>
      <section className="anquan-mima">
        <h3>
          <KeyRound size={18} />
          修改登录密码
        </h3>
        {q.data.passwordConfigured ? (
          <form onSubmit={change}>
            <p>更新密码后，其他登录会话会退出，当前页面保持登录。</p>
            <input
              className="sr-only"
              autoComplete="username"
              value={account}
              readOnly
              aria-label="当前登录账号"
              tabIndex={-1}
            />
            <div className="geren-ziduan">
              <label htmlFor="current-password">当前密码</label>
              <Input
                id="current-password"
                type="password"
                autoComplete="current-password"
                value={current}
                disabled={busy}
                maxLength={128}
                onChange={(e) => setCurrent(e.target.value)}
              />
            </div>
            <div className="geren-ziduan">
              <label htmlFor="new-password">新密码</label>
              <div className="mima-shuru">
                <Input
                  id="new-password"
                  type={visible ? "text" : "password"}
                  autoComplete="new-password"
                  value={password}
                  disabled={busy}
                  maxLength={128}
                  onChange={(e) => setPassword(e.target.value)}
                  aria-describedby="password-help"
                />
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  aria-label={visible ? "隐藏新密码" : "显示新密码"}
                  onClick={() => setVisible(!visible)}
                >
                  {visible ? <EyeOff /> : <Eye />}
                </Button>
              </div>
              <small id="password-help">{passwordHint}</small>
            </div>
            <div className="geren-ziduan">
              <label htmlFor="confirm-password">确认新密码</label>
              <Input
                id="confirm-password"
                type="password"
                autoComplete="new-password"
                value={confirm}
                disabled={busy}
                maxLength={128}
                onChange={(e) => setConfirm(e.target.value)}
              />
            </div>
            <Button
              type="submit"
              disabled={busy || !current || !password || !confirm}
            >
              {busy ? "正在处理…" : "更新密码"}
            </Button>
          </form>
        ) : (
          <p className="anquan-tishi">
            当前为临时演示账号，没有登录密码。可以注册测试账号体验密码管理，请勿使用真实密码。
          </p>
        )}
      </section>
      {error && (
        <p role="alert" className="biaodan-cuowu">
          {error}
        </p>
      )}
      <section className="anquan-huihua">
        <div>
          <h3>
            <Monitor size={18} />
            其他登录会话
          </h3>
          <p>
            {q.data.otherSessions
              ? `当前还有 ${q.data.otherSessions} 个登录会话。可统一退出，保留当前登录。`
              : "没有其他登录会话。"}
          </p>
        </div>
        <Button
          variant="outline"
          disabled={busy || !q.data.otherSessions}
          onClick={() => setRevoke(true)}
        >
          退出其他登录
        </Button>
      </section>
      <Dialog open={revoke} onOpenChange={(v) => !busy && setRevoke(v)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>退出其他登录会话？</DialogTitle>
            <DialogDescription>
              其他浏览器或设备需要重新登录。当前登录和已保存的学习记录会保留。
            </DialogDescription>
          </DialogHeader>
          {error && <p role="alert">{error}</p>}
          <DialogFooter>
            <Button
              variant="outline"
              disabled={busy}
              onClick={() => setRevoke(false)}
            >
              取消
            </Button>
            <Button disabled={busy} onClick={() => void revokeOthers()}>
              {busy ? "正在处理…" : "确认退出其他登录"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
