import { TutorCharacterSwitch } from "@/zhujiao/xingxiang";
import { useTutorMotion } from "@/zhujiao/pianhao";
import type { AiStatus, OnlineVoice } from "./jiekou";
import { useAiPreferences } from "./pianhao";

const speechHints: Record<OnlineVoice, string> = {
  edge: "微软神经语音，自然流畅，免密钥",
  aliyun: "阿里云百炼语音合成",
  xunfei: "科大讯飞在线语音合成",
  tencent: "腾讯云语音合成",
};

export function SettingsPanel({ status, onPreview }: { status?: AiStatus; onPreview: () => void }) {
  const prefs = useAiPreferences();
  const motion = useTutorMotion();
  return (
    <section className="aiz-shezhi" aria-label="智能助教设置">
      <fieldset>
        <legend>朗读声音</legend>
        <label>
          <input type="radio" name="aiz-speech" value="auto" checked={prefs.speech === "auto"}
            onChange={() => prefs.update({ speech: "auto" })} />
          <span><strong>在线优先</strong><small>自动选择可用的在线语音</small></span>
        </label>
        {status?.tts.map(({ id, label, available }) => id !== "browser" && (
          <label key={id} className={available ? undefined : "aiz-bukeyong"}>
            <input type="radio" name="aiz-speech" value={id} disabled={!available}
              checked={prefs.speech === id} onChange={() => prefs.update({ speech: id })} />
            <span><strong>{label}</strong><small>{available ? speechHints[id] : "管理员尚未配置"}</small></span>
          </label>
        ))}
        <small>在线语音不可用时，自动切换到本机朗读。</small>
      </fieldset>
      <label className="aiz-yusu">
        <span>语速 {prefs.rate.toFixed(1)}×</span>
        <input type="range" min={0.6} max={1.6} step={0.1} value={prefs.rate}
          onChange={(event) => prefs.update({ rate: Number(event.target.value) })} />
      </label>
      <div className="aiz-kaiguan">
        <label><input type="checkbox" checked={prefs.autoRead} onChange={(e) => prefs.update({ autoRead: e.target.checked })} />回答完成后自动朗读</label>
        <label><input type="checkbox" checked={prefs.subtitles} onChange={(e) => prefs.update({ subtitles: e.target.checked })} />朗读时显示字幕</label>
        <label><input type="checkbox" checked={motion.enabled} onChange={(e) => motion.select(e.target.checked)} />形象动作与表情</label>
      </div>
      <button type="button" className="aiz-shiting" onClick={onPreview}>试听当前声音</button>
      <TutorCharacterSwitch />
    </section>
  );
}
