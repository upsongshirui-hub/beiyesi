import { Avatar, avatars } from "@/gongxiang/geren/touxiang";
import { setGexinghua, useGexinghua } from "@/gongxiang/geren/gexinghua";
import { Button } from "@/gongxiang/jichu/anniu";
import { Field, FieldGroup, FieldLabel } from "@/gongxiang/jichu/biaodan";
import { Input } from "@/gongxiang/jichu/shurukuang";
import { post, setCsrfToken } from "@/gongxiang/jiekou/qingqiu";
import { useSession } from "@/yingyong/huihua";
import { TutorCharacterSwitch } from "@/zhujiao/xingxiang";
import { useTutorMotion } from "@/zhujiao/pianhao";
import { useQueryClient } from "@tanstack/react-query";
import { ChevronRight, Eye, EyeOff, GraduationCap, History, Layers, KeyRound, Settings2, UserRound } from "lucide-react";
import { useState } from "react";
import { Link, NavLink, Outlet, useLocation, useSearchParams } from "react-router-dom";
import { toast } from "sonner";

/** M1 personal center uses only the canonical authenticated identity. */
export default function PersonalCenter() {
  const { user } = useSession();
  const location = useLocation();
  const qc = useQueryClient();
  const nested = location.pathname.replace(/\/+$/, "").startsWith("/geren/");
  const motion = useTutorMotion();
  const gexinghua = useGexinghua();
  const [params] = useSearchParams();
  const settings = !nested && params.get("tab") === "shezhi";

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showCurrent, setShowCurrent] = useState(false);
  const [showNew, setShowNew] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [pwdBusy, setPwdBusy] = useState(false);
  const [pwdError, setPwdError] = useState("");

  async function handleChangePassword(event: React.FormEvent) {
    event.preventDefault();
    if (pwdBusy) return;
    setPwdError("");
    if (!currentPassword) {
      setPwdError("请输入当前密码。");
      return;
    }
    if (newPassword.length < 8 || newPassword.length > 128 || !/[A-Za-z]/.test(newPassword) || !/[0-9]/.test(newPassword)) {
      setPwdError("新密码须为 8–128 位，且至少包含一个英文字母和一个数字。");
      return;
    }
    if (newPassword !== confirmPassword) {
      setPwdError("两次输入的新密码不一致。");
      return;
    }
    if (newPassword === currentPassword) {
      setPwdError("新密码不能与当前密码相同。");
      return;
    }
    setPwdBusy(true);
    try {
      await post<{ message: string }>("/auth/change-password", {
        current_password: currentPassword,
        new_password: newPassword,
      });
      setCsrfToken("");
      await qc.cancelQueries();
      qc.clear();
      toast.success("密码已修改，请使用新密码重新登录。");
      window.location.replace("/login?portal=student");
    } catch (e) {
      setPwdError((e as Error).message);
      setPwdBusy(false);
    }
  }

  return (
    <div className="ye-rongqi geren-ye">
      <header className="geren-yetou">
        <div><h1>个人中心</h1><p>查看账号信息，管理班级与学习设置。</p></div>
        <Link className="wenzi-lianjie" to="/">回到学习首页<ChevronRight size={16} /></Link>
      </header>
      <div className="geren-buju">
        <aside className="geren-cebian">
          <div className="geren-mingpian"><Avatar size="large" /><h2>{user?.name}</h2><span>贝叶斯 · 学生</span></div>
          <nav aria-label="个人中心导航">
            <Link to="/geren" className={!nested && !settings ? "active" : ""} aria-current={!nested && !settings ? "page" : undefined}><UserRound size={18} />账号信息<ChevronRight size={15} /></Link>
            <NavLink to="/geren/banji"><GraduationCap size={18} />我的班级<ChevronRight size={15} /></NavLink>
            <NavLink to="/fuxi"><Layers size={18} />知识复习中心<ChevronRight size={15} /></NavLink>
            <NavLink to="/geren/jilu"><History size={18} />学习记录<ChevronRight size={15} /></NavLink>
            <Link to="/geren?tab=shezhi" className={settings ? "active" : ""} aria-current={settings ? "page" : undefined}><Settings2 size={18} />学习设置<ChevronRight size={15} /></Link>
          </nav>
        </aside>
        <section className="geren-zhu" aria-label={settings ? "学习设置" : location.pathname.startsWith("/geren/jilu") ? "学习记录" : nested ? "我的班级" : "账号信息"}>
          {nested ? <Outlet /> : settings ? <div className="geren-neirong geren-zhujiao-shezhi">
            <h2>学习设置</h2>
            <h3>选择陪你学习的助教</h3>
            <p>助教会在课件右下角陪伴你，点击形象即可展开对话。</p>
            <TutorCharacterSwitch />
            <label className="zhujiao-dongxiao-shezhi">
              <input type="checkbox" checked={motion.enabled} onChange={(event) => motion.select(event.target.checked)} />
              <span>柔和动作<span className="fuzhu">轻微呼吸与柔和的表情过渡；也会遵循系统的减少动态效果设置。</span></span>
            </label>
            <p className="fuzhu">选择后自动保存到当前账号的本机设置，返回课件即可使用。</p>
          <section className="geren-gexinghua" aria-label="个性化">
            <h3>个性化</h3>
            <p className="fuzhu">头像、字号与信息密度保存在本机浏览器，不影响账号资料，换设备需重新设置。</p>
            <div className="gexinghua-row">
              <span className="gexinghua-label">我的头像</span>
              <div className="gexinghua-avatars">
                {avatars.map((a) => (
                  <button key={a.id} type="button" className="gexinghua-avatar"
                    aria-pressed={gexinghua.avatar === a.id} aria-label={"使用" + a.label + "头像"}
                    onClick={() => setGexinghua({ avatar: a.id })}>
                    <Avatar kind={a.id} size="small" />
                    <span>{a.label}</span>
                  </button>
                ))}
              </div>
            </div>
            <div className="gexinghua-row">
              <span className="gexinghua-label">字号</span>
              <div className="gexinghua-seg">
                <button type="button" aria-pressed={gexinghua.font === "md"} onClick={() => setGexinghua({ font: "md" })}>标准</button>
                <button type="button" aria-pressed={gexinghua.font === "lg"} onClick={() => setGexinghua({ font: "lg" })}>大</button>
              </div>
            </div>
            <div className="gexinghua-row">
              <span className="gexinghua-label">信息密度</span>
              <div className="gexinghua-seg">
                <button type="button" aria-pressed={gexinghua.density === "cozy"} onClick={() => setGexinghua({ density: "cozy" })}>舒适</button>
                <button type="button" aria-pressed={gexinghua.density === "compact"} onClick={() => setGexinghua({ density: "compact" })}>紧凑</button>
              </div>
            </div>
          </section>
        </div> : <div className="geren-neirong">
            <h2>账号信息</h2>
            <dl className="jicheng-zhanghao">
              <div><dt>姓名</dt><dd>{user?.name}</dd></div>
              <div><dt>{user?.phone ? "手机号" : "登录账号"}</dt><dd>{user?.phone || user?.loginName}</dd></div>
              {user?.studentNumber && <div><dt>学号</dt><dd>{user.studentNumber}</dd></div>}
              <div><dt>账号身份</dt><dd>学生</dd></div>
            </dl>
            <section className="geren-mima" aria-labelledby="geren-mima-title">
              <h3 id="geren-mima-title"><KeyRound size={17} />修改密码</h3>
              <p className="fuzhu">密码须为 8–128 位，且至少包含一个英文字母和一个数字；修改成功后需要重新登录。</p>
              <form className="geren-mima-form" onSubmit={(e) => void handleChangePassword(e)} noValidate>
                <FieldGroup>
                  <Field>
                    <FieldLabel htmlFor="pwd-current">当前密码</FieldLabel>
                    <div className="mima-input-wrap">
                      <Input id="pwd-current" type={showCurrent ? "text" : "password"} value={currentPassword}
                        disabled={pwdBusy} autoComplete="current-password" placeholder="请输入当前密码"
                        onChange={(e) => { setCurrentPassword(e.target.value); setPwdError(""); }} />
                      <button type="button" className="mima-eye" aria-label={showCurrent ? "隐藏当前密码" : "显示当前密码"}
                        onClick={() => setShowCurrent((v) => !v)}>
                        {showCurrent ? <EyeOff size={16} /> : <Eye size={16} />}
                      </button>
                    </div>
                  </Field>
                  <Field>
                    <FieldLabel htmlFor="pwd-new">新密码</FieldLabel>
                    <div className="mima-input-wrap">
                      <Input id="pwd-new" type={showNew ? "text" : "password"} value={newPassword}
                        disabled={pwdBusy} autoComplete="new-password" minLength={8} maxLength={128}
                        placeholder="至少 8 位，含英文字母和数字"
                        onChange={(e) => { setNewPassword(e.target.value); setPwdError(""); }} />
                      <button type="button" className="mima-eye" aria-label={showNew ? "隐藏新密码" : "显示新密码"}
                        onClick={() => setShowNew((v) => !v)}>
                        {showNew ? <EyeOff size={16} /> : <Eye size={16} />}
                      </button>
                    </div>
                  </Field>
                  <Field>
                    <FieldLabel htmlFor="pwd-confirm">确认新密码</FieldLabel>
                    <div className="mima-input-wrap">
                      <Input id="pwd-confirm" type={showConfirm ? "text" : "password"} value={confirmPassword}
                        disabled={pwdBusy} autoComplete="new-password" minLength={8} maxLength={128}
                        placeholder="再次输入新密码"
                        onChange={(e) => { setConfirmPassword(e.target.value); setPwdError(""); }} />
                      <button type="button" className="mima-eye" aria-label={showConfirm ? "隐藏确认新密码" : "显示确认新密码"}
                        onClick={() => setShowConfirm((v) => !v)}>
                        {showConfirm ? <EyeOff size={16} /> : <Eye size={16} />}
                      </button>
                    </div>
                  </Field>
                </FieldGroup>
                {pwdError && <p role="alert" className="biaodan-cuowu">{pwdError}</p>}
                <div className="geren-mima-actions">
                  <Button type="submit" disabled={pwdBusy}>{pwdBusy ? "正在修改…" : "保存新密码"}</Button>
                </div>
              </form>
            </section>
          </div>}
        </section>
      </div>
    </div>
  );
}
