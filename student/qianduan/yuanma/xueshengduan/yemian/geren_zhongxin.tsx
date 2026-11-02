import { useState, useEffect } from "react";
import { Button } from "@/gongxiang/jichu/anniu";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from "@/gongxiang/jichu/duihuakuang";
import {
  BookOpen,
  ChevronRight,
  GraduationCap,
  History,
  Settings2,
  ShieldCheck,
  UserRound,
} from "lucide-react";
import {
  Link,
  NavLink,
  Outlet,
  useLocation,
  useSearchParams,
  useBlocker,
} from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { useSession } from "@/yingyong/huihua";
import { ErrorView, Loading } from "@/gongxiang/jichu/fankui";
import { post } from "@/gongxiang/jiekou/qingqiu";
import { Avatar } from "@/gongxiang/geren/touxiang";
import { useProfile, usePreferences } from "@/gongxiang/geren/shuju";
import { ProfileForm } from "@/gongxiang/geren/ziliao_biaodan";
import { PreferencesForm } from "@/gongxiang/geren/pianhao_biaodan";
import { AccountSecurity } from "@/gongxiang/geren/anquan";
import {
  profileSchema,
  preferencesSchema,
  type Preferences,
  type AvatarKind,
} from "@/gongxiang/geren/xieyi";
export default function PersonalCenter() {
  const { user } = useSession();
  const [dirty, setDirty] = useState(false);
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      dirty &&
      currentLocation.pathname + currentLocation.search !==
        nextLocation.pathname + nextLocation.search,
  );
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
  const qc = useQueryClient();
  const profile = useProfile(user?.id),
    preferences = usePreferences(user?.id);
  const [params] = useSearchParams();
  const location = useLocation();
  const section = location.pathname.startsWith("/geren/banji")
    ? "banji"
    : location.pathname === "/geren/jilu"
      ? "jilu"
      : null;
  const tab = ["shezhi", "anquan"].includes(params.get("tab") || "")
    ? params.get("tab")
    : "ziliao";
  useEffect(() => {
    window.scrollTo({ top: 0, behavior: "instant" });
  }, [location.pathname, tab]);
  async function saveProfile(value: { name: string; avatar: AvatarKind }) {
    const saved = profileSchema.parse(await post("/me/profile", value, "PUT"));
    qc.setQueryData(["profile", user!.id], saved);
    qc.setQueryData(["session"], {
      ...user,
      name: saved.name,
      avatar: saved.avatar,
    });
    toast.success("个人资料已保存。");
  }
  async function savePreferences(value: Preferences) {
    const saved = preferencesSchema.parse(
      await post("/me/preferences", value, "PUT"),
    );
    qc.setQueryData(["preferences", user!.id], saved);
    toast.success("学习设置已保存。");
  }
  return (
    <div className="ye-rongqi geren-ye">
      <header className="geren-yetou">
        <div>
          <span className="meibiao">MY SPACE / 我的空间</span>
          <h1>个人中心</h1>
          <p>照顾好自己的节奏，让每一天的学习都更从容。</p>
        </div>
        <Link className="wenzi-lianjie" to="/">
          回到学习首页
          <ChevronRight size={16} />
        </Link>
      </header>
      <div className="geren-buju">
        <aside className="geren-cebian">
          <div className="geren-mingpian">
            <Avatar kind={profile.data?.avatar || user?.avatar} size="large" />
            <h2>{user?.name}</h2>
            <span>贝叶斯 · 学生</span>
          </div>
          <nav aria-label="个人中心导航">
            {[
              ["/geren/banji", "我的班级", GraduationCap],
              ["/geren/jilu", "学习记录", History],
            ].map(([to, label, Icon]) => {
              const I = Icon as typeof UserRound;
              return (
                <NavLink key={String(to)} to={String(to)}>
                  <I size={18} />
                  {String(label)}
                  <ChevronRight size={15} />
                </NavLink>
              );
            })}
            {[
              ["ziliao", "个人资料", UserRound],
              ["shezhi", "学习设置", Settings2],
              ["anquan", "账号安全", ShieldCheck],
            ].map(([id, label, Icon]) => {
              const I = Icon as typeof UserRound;
              return (
                <Link
                  key={String(id)}
                  to={"/geren?tab=" + id}
                  className={!section && tab === id ? "active" : ""}
                  aria-current={!section && tab === id ? "page" : undefined}
                >
                  <I size={18} />
                  {String(label)}
                  <ChevronRight size={15} />
                </Link>
              );
            })}
          </nav>
          <div className="geren-kuaijie">
            <span>继续我的学习</span>
            {[["/wode", "我的课程", BookOpen]].map(([href, label, Icon]) => {
              const I = Icon as typeof BookOpen;
              return (
                <Link key={String(href)} to={String(href)}>
                  <I size={17} />
                  {String(label)}
                  <ChevronRight size={14} />
                </Link>
              );
            })}
          </div>
          <p className="geren-siyou">
            <ShieldCheck size={15} />
            个人信息与学习设置
            <br />
            仅在你的账号下使用
          </p>
        </aside>
        <section
          className="geren-zhu"
          aria-label={
            section === "banji"
              ? "我的班级"
              : section === "jilu"
                ? "学习记录"
                : tab === "shezhi"
                  ? "学习设置"
                  : tab === "anquan"
                    ? "账号安全"
                    : "个人资料"
          }
        >
          {section ? (
            <Outlet />
          ) : tab === "anquan" ? (
            <AccountSecurity
              key={user!.id}
              userId={user!.id}
              account={user!.phone || user!.email}
              onDirtyChange={setDirty}
            />
          ) : tab === "shezhi" ? (
            preferences.isPending ? (
              <Loading />
            ) : preferences.error ? (
              <ErrorView
                error={preferences.error}
                retry={() => void preferences.refetch()}
              />
            ) : (
              <PreferencesForm
                key={user!.id}
                value={preferences.data}
                onSave={savePreferences}
                onDirtyChange={setDirty}
              />
            )
          ) : profile.isPending ? (
            <Loading />
          ) : profile.error ? (
            <ErrorView
              error={profile.error}
              retry={() => void profile.refetch()}
            />
          ) : (
            <ProfileForm
              key={user!.id}
              profile={profile.data}
              onSave={saveProfile}
              onDirtyChange={setDirty}
            />
          )}
        </section>
      </div>
      <Dialog
        open={blocker.state === "blocked"}
        onOpenChange={(open) => {
          if (!open && blocker.state === "blocked") blocker.reset();
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>还有未保存的修改</DialogTitle>
            <DialogDescription>
              离开后，本页尚未保存的输入会丢失。可以先留下保存，也可以放弃修改。
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => blocker.state === "blocked" && blocker.reset()}
            >
              留下继续编辑
            </Button>
            <Button
              onClick={() => {
                setDirty(false);
                if (blocker.state === "blocked") blocker.proceed();
              }}
            >
              放弃修改并离开
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
