import { useEffect, useState } from "react";
import { Check, Save } from "lucide-react";
import { Button } from "../jichu/anniu";
import { Input } from "../jichu/shurukuang";
import { Avatar, avatars } from "./touxiang";
import type { AvatarKind, Profile } from "./xieyi";
export function ProfileForm({
  profile,
  onSave,
  onDirtyChange,
}: {
  profile: Profile;
  onDirtyChange: (dirty: boolean) => void;
  onSave: (value: { name: string; avatar: AvatarKind }) => Promise<void>;
}) {
  const [name, setName] = useState(profile.name),
    [avatar, setAvatar] = useState(profile.avatar);
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const dirty = name.trim() !== profile.name || avatar !== profile.avatar;
  useEffect(() => {
    onDirtyChange(dirty);
  }, [dirty, onDirtyChange]);
  async function save(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    if (!name.trim() || name.trim().length > 20) {
      setError("昵称需要在 1—20 个字之间。");
      return;
    }
    setBusy(true);
    try {
      await onSave({ name: name.trim(), avatar });
      setName(name.trim());
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="geren-biaodan" onSubmit={save}>
      <div className="geren-biaoti">
        <span className="meibiao">YOUR PROFILE</span>
        <h2>把这里，变成你的学习空间</h2>
        <p>一个熟悉的头像，一个喜欢的称呼。由你定义自己的样子。</p>
      </div>
      <fieldset disabled={busy} className="touxiang-xuanze">
        <legend>选择头像</legend>
        <div className="touxiang-yulan">
          <Avatar kind={avatar} size="large" />
          <div>
            <strong>{name.trim() || "你的昵称"}</strong>
            <span>选一个喜欢的自然意象</span>
          </div>
        </div>
        <div className="touxiang-xiang">
          {avatars.map((a) => (
            <label key={a.id} className={avatar === a.id ? "active" : ""}>
              <input
                type="radio"
                name="avatar"
                value={a.id}
                checked={avatar === a.id}
                onChange={() => setAvatar(a.id)}
              />
              <Avatar kind={a.id} />
              <span>{a.label}</span>
              {avatar === a.id && <Check size={14} />}
            </label>
          ))}
        </div>
      </fieldset>
      <div className="geren-ziduan">
        <label htmlFor="profile-name">昵称</label>
        <Input
          id="profile-name"
          autoComplete="nickname"
          value={name}
          maxLength={20}
          disabled={busy}
          onChange={(e) => setName(e.target.value)}
          aria-describedby="name-help"
        />
        <small id="name-help">用于课堂讨论和个人展示，最多 20 个字。</small>
      </div>
      <div className="zhanghao-ziliao">
        {profile.phone && (
          <div>
            <span>手机账号</span>
            <strong>{profile.phone}</strong>
          </div>
        )}
        <div>
          <span>邮箱账号</span>
          <strong>{profile.email || "未绑定"}</strong>
        </div>
        <div>
          <span>当前身份</span>
          <strong>{profile.role === "student" ? "学生" : "教师"}</strong>
        </div>
      </div>
      {error && (
        <p role="alert" className="biaodan-cuowu">
          {error}
        </p>
      )}
      <footer className="geren-baocun">
        <span>{dirty ? "有尚未保存的修改" : "资料已与账号同步"}</span>
        <Button type="submit" disabled={busy || !dirty}>
          <Save size={16} />
          {busy ? "正在保存…" : "保存资料"}
        </Button>
      </footer>
    </form>
  );
}
