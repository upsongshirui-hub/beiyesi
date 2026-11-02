import { lazy, Suspense, useMemo, useState } from "react";

import { Button } from "@/gongxiang/jichu/anniu";
import { Field, FieldGroup, FieldLabel } from "@/gongxiang/jichu/biaodan";
import { Badge } from "@/gongxiang/jichu/biaoqian";
import { Textarea } from "@/gongxiang/jichu/duohang_shuru";
import { Loading } from "@/gongxiang/jichu/fankui";
import { ToggleGroup, ToggleGroupItem } from "@/gongxiang/jichu/qiehuanzu";
import { Alert, AlertDescription, AlertTitle } from "@/gongxiang/jichu/tishi";
import type { Lesson } from "@/gongxiang/kecheng/xieyi";
import {
  bestFit,
  createSnapshot,
  meanSquaredError,
} from "@/gongxiang/shiyan/jisuan";
import type { Snapshot } from "@/gongxiang/shiyan/leixing";
import {
  Check,
  ChevronDown,
  Code2,
  FlaskConical,
  Play,
  RotateCcw,
  Save,
  TriangleAlert,
} from "lucide-react";
import { toast } from "sonner";
import type { ExperimentHost } from "./suzhu";
import { linearFitDefaults as defaults } from "./canshu";
const Chart = lazy(() => import("@/gongxiang/shiyan/tubiao"));
const CodeEditor = lazy(() => import("@/gongxiang/shiyan/daima_bianji"));
export default function LinearFit({
  lesson,
  mode,
  host,
}: {
  lesson: Lesson;
  mode: "inline" | "workspace";
  host: ExperimentHost;
}) {
  const expanded = mode === "workspace";
  const history = { data: host.history, error: host.historyError };
  const [w, setW] = useState<number>(defaults.slope.initial),
    [b, setB] = useState<number>(defaults.intercept.initial),
    [dataset, setDataset] = useState("original"),
    [tab, setTab] = useState("parameters");
  const [prediction, setPrediction] = useState(""),
    [code, setCode] = useState(lesson.experiment.template),
    [result, setResult] = useState<Snapshot | null>(null),
    [saving, setSaving] = useState(false),
    [running, setRunning] = useState(false),
    [showData, setShowData] = useState(false);
  const points = useMemo(
    () =>
      lesson.experiment.points.map(
        ([x, y], i) =>
          [
            x,
            dataset === "shift"
              ? y + 1
              : dataset === "outlier" && i === 8
                ? y + 2
                : y,
          ] as [number, number],
      ),
    [lesson.experiment.points, dataset],
  );
  const mse = meanSquaredError(points, w, b);
  const stale =
    !!result &&
    (result.mode === "python"
      ? result.code !== code
      : result.w !== w ||
        result.b !== b ||
        result.datasetId !== lesson.experiment.datasetId + "-" + dataset ||
        (result.prediction || "") !== prediction);
  function pause() {
    host.onInteract();
  }
  function changeW(v: number) {
    pause();
    setW(v);
  }
  function changeB(v: number) {
    pause();
    setB(v);
  }
  async function run() {
    pause();
    setRunning(true);
    host.onRunningChange(true);
    try {
      if (tab === "code") {
        const output = await host.onRunCode({
          code,
          version: lesson.version,
          activityId: lesson.experiment.id,
          datasetId: lesson.experiment.datasetId,
        });
        setResult(output);
      } else {
        setResult(
          createSnapshot({
            activityId: lesson.experiment.id,
            version: lesson.version,
            datasetId: lesson.experiment.datasetId + "-" + dataset,
            w,
            b,
            points,
            code: "",
            mode: "parameters",
            prediction,
          }),
        );
        toast.success("参数实验已计算，可以保存结果。");
      }
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setRunning(false);
      host.onRunningChange(false);
    }
  }
  async function save() {
    if (!result || stale) return;
    setSaving(true);
    try {
      const snapshot = result.id ? result : await host.onSave(result);
      setResult(snapshot);
      toast.success("实验结果已保存到本章学习记录。");
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setSaving(false);
    }
  }
  function reset() {
    pause();
    setW(defaults.slope.initial);
    setB(defaults.intercept.initial);
    setDataset("original");
    setResult(null);
    toast("参数已恢复初始值。");
  }
  function fit() {
    pause();
    const fit = bestFit(points);
    setW(Number(fit.w.toFixed(3)));
    setB(Number(fit.b.toFixed(3)));
    setResult(null);
  }
  return (
    <div className={expanded ? "shiyan gongzuotai" : "shiyan neizhi"}>
      {expanded && (
        <>
          <div className="shiyan-buzhou">
            <span className="active">
              <b>01</b>先预测
            </span>
            <i />
            <span>
              <b>02</b>动手调节
            </span>
            <i />
            <span>
              <b>03</b>观察与解释
            </span>
          </div>
          <FieldGroup>
            <Field>
              <FieldLabel htmlFor="prediction">
                先想一想：保持截距不变，增大斜率，直线会怎样变化？
              </FieldLabel>
              <Textarea
                id="prediction"
                value={prediction}
                onChange={(e) => {
                  pause();
                  setPrediction(e.target.value);
                }}
                placeholder="写下你的预测，再用实验验证（选填）"
                rows={2}
              />
            </Field>
          </FieldGroup>
        </>
      )}
      <div className="shiyan-biaoti">
        <div>
          <FlaskConical size={17} />
          <h3>{expanded ? lesson.experiment.title : "动手试一试"}</h3>
        </div>
        <Badge variant="outline">实时参数预览</Badge>
      </div>
      <div className="shiyan-lianglan">
        <div className="shiyan-canshu">
          <div className="canshu-tou">
            参数控制<span>ŷ = wx + b</span>
          </div>
          <label htmlFor={expanded ? "lab-w" : "inline-w"}>
            斜率 <i>w</i>
            <output>{w.toFixed(2)}</output>
          </label>
          <input
            id={expanded ? "lab-w" : "inline-w"}
            aria-label="斜率 w"
            type="range"
            min={defaults.slope.min}
            max={defaults.slope.max}
            step={defaults.slope.step}
            value={w}
            onChange={(e) => changeW(+e.target.value)}
          />
          <div className="canshu-kedu">
            <span>0.00</span>
            <span>3.00</span>
          </div>
          <label htmlFor={expanded ? "lab-b" : "inline-b"}>
            截距 <i>b</i>
            <output>{b.toFixed(2)}</output>
          </label>
          <input
            id={expanded ? "lab-b" : "inline-b"}
            aria-label="截距 b"
            type="range"
            min={defaults.intercept.min}
            max={defaults.intercept.max}
            step={defaults.intercept.step}
            value={b}
            onChange={(e) => changeB(+e.target.value)}
          />
          <div className="canshu-kedu">
            <span>−2.00</span>
            <span>4.00</span>
          </div>
          {expanded ? (
            <>
              <label htmlFor="dataset">观察数据</label>
              <select
                id="dataset"
                value={dataset}
                onChange={(e) => {
                  pause();
                  setDataset(e.target.value);
                }}
              >
                <option value="original">原始观测数据</option>
                <option value="shift">全部观测上移 1 单位</option>
                <option value="outlier">增大一个观测值</option>
              </select>
              <Button variant="outline" onClick={fit}>
                求最小二乘拟合
              </Button>
              <Button variant="ghost" onClick={reset}>
                <RotateCcw data-icon="inline-start" />
                重置参数
              </Button>
            </>
          ) : (
            <Button asChild>
              <a href={host.workspaceHref}>
                进入完整实验
                <FlaskConical data-icon="inline-end" />
              </a>
            </Button>
          )}
        </div>
        <div className="tubiao-qu">
          <div className="tubiao-biaoti">
            <strong>数据的变化，在线上看见</strong>
            <div>
              <span>
                <i className="san-dian" />
                观测值
              </span>
              <span>
                <i className="nihe-xian" />
                拟合线
              </span>
            </div>
          </div>
          <Suspense fallback={<Loading label="正在准备图表…" />}>
            <Chart points={points} w={w} b={b} />
          </Suspense>
          <div className="tubiao-jiaozhu">
            <span>
              当前直线{" "}
              <b>
                ŷ = {w.toFixed(2)}x {b >= 0 ? "+" : "−"}{" "}
                {Math.abs(b).toFixed(2)}
              </b>
            </span>
            <span>
              预览 MSE <b data-testid="preview-mse">{mse.toFixed(4)}</b>
            </span>
          </div>
        </div>
      </div>
      {expanded && (
        <>
          <div className="shiyan-yunxing">
            <ToggleGroup
              type="single"
              value={tab}
              onValueChange={(v) => {
                if (v) {
                  pause();
                  setTab(v);
                }
              }}
              aria-label="实验运行方式"
            >
              <ToggleGroupItem value="parameters">
                <FlaskConical size={15} />
                参数实验
              </ToggleGroupItem>
              <ToggleGroupItem value="code">
                <Code2 size={15} />
                Python 代码
              </ToggleGroupItem>
            </ToggleGroup>
            <div className="hang">
              <Button
                onClick={run}
                disabled={running || (tab === "code" && !host.codeExecution)}
              >
                <Play data-icon="inline-start" />
                {running
                  ? "正在计算…"
                  : tab === "code"
                    ? "运行 Python"
                    : "运行参数实验"}
              </Button>
              <Button
                variant="outline"
                onClick={() => void save()}
                disabled={!result || stale || saving}
              >
                <Save data-icon="inline-start" />
                {saving
                  ? "正在保存…"
                  : result?.id
                    ? "结果已保存"
                    : "保存实验结果"}
              </Button>
            </div>
          </div>
          {tab === "code" ? (
            <div className="daima-qu">
              <Alert>
                <Code2 />
                <AlertTitle>
                  {host.codeExecution
                    ? "Python 执行服务已连接"
                    : "Python 执行服务尚未接入"}
                </AlertTitle>
                <AlertDescription>
                  这里可以编辑代码。参数图表由浏览器计算，只有接通受控执行服务后，才会运行你编辑的
                  Python。
                </AlertDescription>
              </Alert>
              <Suspense fallback={<Loading label="正在加载代码编辑器…" />}>
                <CodeEditor
                  value={code}
                  onChange={(v) => {
                    pause();
                    setCode(v);
                  }}
                />
              </Suspense>
              <Button
                variant="ghost"
                onClick={() => {
                  void navigator.clipboard
                    .writeText(lesson.experiment.template)
                    .then(
                      () => toast.success("原始模板已复制。"),
                      () => toast.error("复制失败，请手动选择代码。"),
                    );
                }}
              >
                复制原始模板
              </Button>
            </div>
          ) : null}
          <div className="shiyan-jieguo">
            <div>
              <span className="meibiao">EXPERIMENT RESULT</span>
              <h3>
                {!result
                  ? "先运行，再记录你的发现"
                  : stale
                    ? "参数已变化，请重新运行"
                    : "这一次，数据告诉我们"}
              </h3>
              <p>
                {!result
                  ? "上方图表随参数即时预览。运行后会固定本次参数与计算结果。"
                  : stale
                    ? "下方保留上次结果；重新运行后，才可保存。"
                    : "结果与运行时的数据、参数对应。保存后可计入实验完成记录。"}
              </p>
              {result && (
                <>
                  <div className="jieguo-shuzi">
                    <span>
                      均方误差
                      <b data-testid="result-mse">{result.mse.toFixed(4)}</b>
                    </span>
                    <span>
                      观测数量<b>{result.points.length}</b>
                    </span>
                    <span>
                      斜率 / 截距
                      <b className="canshu-shuzi">
                        {result.w.toFixed(2)} / {result.b.toFixed(2)}
                      </b>
                    </span>
                  </div>
                  {result.id && (
                    <span className="yi-baocun">
                      <Check size={14} />
                      已保存本次快照
                    </span>
                  )}
                </>
              )}
            </div>
            <div>
              {result ? (
                <Suspense fallback={<Loading />}>
                  <Chart
                    points={result.points}
                    w={result.w}
                    b={result.b}
                    residual
                  />
                </Suspense>
              ) : (
                <div className="dengdai-jieguo">
                  <FlaskConical size={32} />
                  <p>残差图将在运行后呈现</p>
                  <span>先预测，再观察，最后解释</span>
                </div>
              )}
            </div>
          </div>
          <details
            className="yuanshi-shuju"
            open={showData}
            onToggle={(e) => setShowData(e.currentTarget.open)}
          >
            <summary>
              查看原始数据与当前预测
              <ChevronDown size={16} />
            </summary>
            <table>
              <thead>
                <tr>
                  <th>输入 x</th>
                  <th>观测 y</th>
                  <th>预测 ŷ</th>
                  <th>残差 e</th>
                </tr>
              </thead>
              <tbody>
                {points.map(([x, y]) => (
                  <tr key={x}>
                    <td>{x.toFixed(1)}</td>
                    <td>{y.toFixed(2)}</td>
                    <td>{(w * x + b).toFixed(2)}</td>
                    <td>{(y - w * x - b).toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
          {history.data?.length ? (
            <section className="shiyan-lishi">
              <h3>本章已保存的实验</h3>
              {history.data.slice(0, 5).map((s) => (
                <div key={s.id}>
                  <span>
                    MSE <b>{s.mse.toFixed(4)}</b>
                  </span>
                  <span>
                    w = {s.w.toFixed(2)} · b = {s.b.toFixed(2)}
                  </span>
                  <small>{new Date(s.createdAt).toLocaleString("zh-CN")}</small>
                </div>
              ))}
            </section>
          ) : null}
          {history.error && (
            <p role="alert" className="biaodan-cuowu">
              <TriangleAlert size={15} />
              历史实验暂未载入，请刷新重试。
            </p>
          )}
        </>
      )}
    </div>
  );
}
