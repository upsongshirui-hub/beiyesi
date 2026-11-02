/**
 * 界面文案不能与实现相反（T9.4 / §11.2 B3、B4）。
 *
 * 这里保护的是"**界面在向教师谎报功能缺失**"这类缺陷：讲解配音其实早已实现
 * （CosyVoice 合成、词级时间戳、音频哈希缓存、随课件发布），但教师工作台上
 * 仍写着"正式音频生成仍待接入"——教师会因此不去用已经做好的能力。
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {dirname, join} from 'node:path';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const read = name => readFileSync(join(root, 'web', name), 'utf8');

test('the teacher portal no longer claims narration audio is unimplemented', () => {
  const teacher = read('teacher.js');
  assert(!teacher.includes('正式音频生成仍待接入'), '配音早已实现，不能再这么写');
  assert(!teacher.includes('试听示例课程的语音'), '讲解工作室做的是真实讲稿与配音');
  // 2026-10 UI 改版把讲解与视频合并为一个工作室并更新了文案；断言跟随新文案，
  // 但保留原意：不能含糊其辞，必须说明讲解真的能产出讲稿与配音。
  assert(teacher.includes('为课件小节制作讲解') || teacher.includes('制作课件讲解或自主教学视频'),
    '工作台/工作室要说明讲解与视频真的能做什么');
  assert(teacher.includes('配音') || teacher.includes('声音'), '必须说明讲解包含真实配音');
  // 2026-10-18：旧设计原型与 /teacher/design 已下线，教师端不得再把 iframe 原型当页面展示。
  assert(!teacher.includes('交互设计原型'), '旧设计原型已移除，不应再出现"交互设计原型"字样');
  assert(!teacher.includes('/teacher/design'), '旧原型地址已下线，不应再被引用');
  assert(!teacher.includes('mountPreview'), '原型 iframe 挂载逻辑应已删除');
});

test('the old shell serves only admin and keeps no stale teacher UI', () => {
  const shell = read('workspace.js');
  assert(!/async function teacher\(/.test(shell),
    '教师端已迁到 /teacher/（teacher.html + teacher.js），旧 teacher 分支必须移除');
  assert(!shell.includes('将逐步接入'), '这句"将逐步接入"早已不成立');
  assert(/identity\.role !== 'admin'/.test(shell.replace(/\s/g, ' ')) ||
    shell.includes("identity.role!=='admin'"), '旧壳层只服务管理端，必须只允许 admin');
  assert(!shell.includes('portal=teacher'), '它的登录入口不该再指向教师端');
});

test('the old shell is labelled as the admin console, not a teaching space', () => {
  const page = read('workspace.html');
  assert(page.includes('管理控制台'), '标题要说明它是管理控制台');
  assert(!page.includes('YOUR TEACHING SPACE'), '它不再是教师工作台');
});
