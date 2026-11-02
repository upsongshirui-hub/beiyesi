import { TutorCharacterSwitch } from "@/zhujiao/xingxiang";
import { useTutorMotion } from "@/zhujiao/pianhao";
import type { AiStatus, SpeechId } from "./jiekou";
import { useAiPreferences } from "./pianhao";

const speechHints: Record<SpeechId, string> = {
  browser: "无需联网配置，音色取决于设备",
  edge: "微软神经语音，自然流畅，免密钥",
  aliyun: "阿里云百炼语音合成",
  xunfei: "科大讯飞在线语音合成",
  tencent: "腾讯云语音合成",
};

/** 声音、语速与形象设置；不可用的语音会显示原因，学生可自由切换。 */
export function SettingsPanel({ status, onPreview }: { status?: AiStatus; onPreview: () => void }) {
  const prefs = useAiPreferences();
  const motion = useTutorMotion();
  const voices = status?.tts || [{ id: "browser" as const, label: "浏览器语音", available: true, server: false }];
  return (
    <section className="aiz-shezhi" aria-label="助教设置">
      <fieldset>
        <legend>老师的声音</legend>
        {voices.map((voice) => (
          <label key={voice.id} className={voice.available ? undefined : "aiz-bukeyong"}>
            <input type="radio" name="aiz-speech" value={voice.id} disabled={!voice.available}
              checked={prefs.speech === voice.id} onChange={() => prefs.update({ speech: voice.id })} />
            <span><strong>{voice.label}</strong><small>{voice.available ? speechHints[voice.id] : "管理员尚未配置"}</small></span>
          </label>
        ))}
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
