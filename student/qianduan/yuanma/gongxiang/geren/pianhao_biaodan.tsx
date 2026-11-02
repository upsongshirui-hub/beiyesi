import { useEffect, useState } from "react";
import { Save } from "lucide-react";
import { Button } from "../jichu/anniu";
import { defaultPreferences, type Preferences } from "./xieyi";
export function PreferencesForm({
  value,
  onSave,
  onDirtyChange,
}: {
  value: Preferences;
  onDirtyChange: (dirty: boolean) => void;
  onSave: (value: Preferences) => Promise<void>;
}) {
  const [draft, setDraft] = useState(value),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const dirty = JSON.stringify(draft) !== JSON.stringify(value);
  useEffect(() => {
    onDirtyChange(dirty);
  }, [dirty, onDirtyChange]);
  async function save(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      await onSave(draft);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="geren-biaodan" onSubmit={save}>
      <div className="geren-biaoti">
        <span className="meibiao">YOUR OWN PACE</span>
        <h2>用舒服的方式，慢慢学明白</h2>
        <p>设置随账号保存，下次进入课堂时仍然适用。</p>
      </div>
      <fieldset className="pianhao-xiang" disabled={busy}>
        <legend>教材朗读语速</legend>
        <p>作为进入课堂时的默认语速，学习中仍可随时调整。</p>
        <div className="pianhao-danxuan">
          {([0.75, 1, 1.25, 1.5] as const).map((rate) => (
            <label
              key={rate}
              className={draft.narrationRate === rate ? "active" : ""}
            >
              <input
                type="radio"
                name="narration-rate"
                checked={draft.narrationRate === rate}
                onChange={() => setDraft({ ...draft, narrationRate: rate })}
              />
              {rate} 倍速
            </label>
          ))}
        </div>
      </fieldset>
      <fieldset className="pianhao-xiang" disabled={busy}>
        <legend>教材正文字号</legend>
        <p>只调整教材阅读区域，保留实验和操作控件的布局。</p>
        <div className="pianhao-danxuan">
          {(
            [
              ["standard", "标准"],
              ["comfortable", "舒适"],
              ["large", "大字"],
            ] as const
          ).map(([size, label]) => (
            <label
              key={size}
              className={draft.textSize === size ? "active" : ""}
            >
              <input
                type="radio"
                name="text-size"
                checked={draft.textSize === size}
                onChange={() => setDraft({ ...draft, textSize: size })}
              />
              {label}
            </label>
          ))}
        </div>
        <div className={`zhengwen-yulan ${draft.textSize}`}>
          <small>阅读效果预览</small>
          <p>
            学习不只是记住一个答案，也是看见知识之间的联系。按照自己的节奏，读懂每一个新的发现。
          </p>
        </div>
      </fieldset>
      <div className="pianhao-dongxiao">
        <div>
          <label htmlFor="reduce-motion">减少界面动效</label>
          <p>减弱切换动画和平滑滚动。系统的减少动效设置始终受到尊重。</p>
        </div>
        <input
          id="reduce-motion"
          type="checkbox"
          role="switch"
          checked={draft.reduceMotion}
          disabled={busy}
          onChange={(e) =>
            setDraft({ ...draft, reduceMotion: e.target.checked })
          }
        />
      </div>
      {error && (
        <p role="alert" className="biaodan-cuowu">
          {error}
        </p>
      )}
      <footer className="geren-baocun">
        <Button
          type="button"
          variant="ghost"
          disabled={busy}
          onClick={() => setDraft(defaultPreferences)}
        >
          恢复默认设置
        </Button>
        <Button type="submit" disabled={busy || !dirty}>
          <Save size={16} />
          {busy ? "正在保存…" : "保存设置"}
        </Button>
      </footer>
    </form>
  );
}
