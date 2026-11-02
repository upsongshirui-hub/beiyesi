import { Avatar, avatars } from "@/gongxiang/geren/touxiang";
import { setGexinghua, useGexinghua } from "@/gongxiang/geren/gexinghua";
import { useSession } from "@/yingyong/huihua";
import { TutorCharacterSwitch } from "@/zhujiao/xingxiang";
import { useTutorMotion } from "@/zhujiao/pianhao";
import { ChevronRight, GraduationCap, History, Settings2, UserRound } from "lucide-react";
import { Link, NavLink, Outlet, useLocation, useSearchParams } from "react-router-dom";

/** M1 personal center uses only the canonical authenticated identity. */
export default function PersonalCenter() {
  const { user } = useSession();
  const location = useLocation();
  const nested = location.pathname.replace(/\/+$/, "").startsWith("/geren/");
  const motion = useTutorMotion();
  const gexinghua = useGexinghua();
  const [params] = useSearchParams();
  const settings = !nested && params.get("tab") === "shezhi";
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
          </div>}
        </section>
      </div>
    </div>
  );
}
