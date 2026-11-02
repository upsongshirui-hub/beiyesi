import { useId } from "react";
import type { ShowcaseSlide } from "./neirong";
export function ShowcaseVisual({ slide }: { slide: ShowcaseSlide }) {
  const patternId = useId();
  if (slide.visual === "image")
    return (
      <div className="lunbo-huamian tupian">
        <img
          src={slide.imageUrl}
          alt={slide.imageAlt}
          loading="lazy"
          draggable={false}
        />
      </div>
    );
  return (
    <div className={`lunbo-huamian ${slide.visual}`}>
      <div className="huamian-biaotou">
        <span>
          {slide.visual === "curve"
            ? "MATHEMATICS / 数学之美"
            : slide.visual === "orbit"
              ? "PHYSICS / 探索规律"
              : "HUMANITIES / 知识相连"}
        </span>
        <span>课程体验示意</span>
      </div>
      <svg
        viewBox="0 0 560 276"
        role="img"
        aria-label={
          slide.visual === "curve"
            ? "散点、拟合曲线与坐标网格"
            : slide.visual === "orbit"
              ? "环绕中心运动的轨道与观测点"
              : "连接人文、自然与技术的知识地图"
        }
      >
        <defs>
          <pattern
            id={patternId}
            width="32"
            height="32"
            patternUnits="userSpaceOnUse"
          >
            <path
              d="M32 0H0V32"
              fill="none"
              stroke="currentColor"
              strokeOpacity=".09"
            />
          </pattern>
        </defs>
        <rect width="560" height="276" fill={`url(#${patternId})`} />
        {slide.visual === "curve" ? (
          <>
            <path
              d="M45 230H527M68 253V23"
              stroke="currentColor"
              strokeOpacity=".3"
              fill="none"
            />
            <path
              d="M69 225C152 221 187 164 246 161S369 157 407 106S480 42 520 43"
              fill="none"
              stroke="currentColor"
              strokeWidth="3"
            />
            <path
              d="M69 225C152 221 187 164 246 161S369 157 407 106S480 42 520 43V230H69Z"
              fill="currentColor"
              opacity=".06"
            />
            {[
              [98, 206],
              [149, 207],
              [200, 173],
              [244, 148],
              [286, 169],
              [335, 146],
              [379, 132],
              [420, 85],
              [466, 63],
              [505, 37],
            ].map(([x, y], i) => (
              <circle
                key={i}
                cx={x}
                cy={y}
                r="4.5"
                fill={i === 6 ? "#aa7948" : "currentColor"}
                opacity=".65"
              />
            ))}
            <circle
              cx="379"
              cy="132"
              r="14"
              fill="none"
              stroke="#aa7948"
              strokeOpacity=".45"
            />
            <path d="M386 119L411 76H490" stroke="#a3834d" fill="none" />
            <text x="413" y="64" fontSize="12" fill="currentColor">
              在变化中，发现规律
            </text>
            <text
              x="78"
              y="37"
              fontSize="15"
              fill="currentColor"
              fontFamily="Georgia,serif"
            >
              y = f(x)
            </text>
          </>
        ) : slide.visual === "orbit" ? (
          <>
            {[0, 60, 120].map((angle) => (
              <ellipse
                key={angle}
                cx="282"
                cy="136"
                rx="178"
                ry="60"
                transform={`rotate(${angle} 282 136)`}
                stroke="currentColor"
                strokeOpacity=".5"
                fill="none"
                strokeWidth="1.2"
              />
            ))}
            <circle
              cx="282"
              cy="136"
              r="28"
              fill="currentColor"
              fillOpacity=".08"
            />
            <circle cx="282" cy="136" r="11" fill="currentColor" />
            <circle cx="428" cy="101" r="8" fill="#a3834d" />
            <circle cx="171" cy="39" r="6" fill="currentColor" />
            <circle cx="226" cy="243" r="6" fill="currentColor" />
            <path
              d="M436 96L464 61H529M163 42H73"
              stroke="currentColor"
              strokeOpacity=".35"
              fill="none"
            />
            <text x="464" y="49" fontSize="12" fill="currentColor">
              观察
            </text>
            <text x="74" y="30" fontSize="12" fill="currentColor">
              改变一个条件
            </text>
            <text x="24" y="257" fontSize="12" fill="currentColor">
              提出猜想 → 动手实验 → 理解结果
            </text>
          </>
        ) : (
          <>
            <path
              d="M60 141C140 141 153 65 239 65S369 204 493 204M60 141C134 141 173 216 250 216S398 72 493 72"
              stroke="currentColor"
              strokeOpacity=".3"
              strokeWidth="1.5"
              fill="none"
            />
            <path
              d="M60 141H496"
              stroke="currentColor"
              strokeDasharray="4 6"
              strokeOpacity=".3"
            />
            {[
              [90, 141, "人文"],
              [239, 65, "自然"],
              [266, 216, "社会"],
              [414, 141, "技术"],
              [493, 72, "艺术"],
            ].map(([x, y, t]) => (
              <g key={t}>
                <circle
                  cx={x}
                  cy={y}
                  r="20"
                  fill="#eef0e4"
                  stroke="currentColor"
                  strokeOpacity=".3"
                />
                <circle cx={x} cy={y} r="5" fill="currentColor" />
                <text
                  x={Number(x)}
                  y={Number(y) + 40}
                  textAnchor="middle"
                  fontSize="12"
                  fill="currentColor"
                >
                  {t}
                </text>
              </g>
            ))}
            <text x="27" y="31" fontSize="12" fill="currentColor">
              知识从不孤立，理解始于连接。
            </text>
          </>
        )}
      </svg>
      <div className="huamian-jiaozhu">
        <span>
          {slide.visual === "curve"
            ? "从一个问题出发"
            : slide.visual === "orbit"
              ? "把好奇变成一次实验"
              : "循着联系，拓宽视野"}
        </span>
        <span>贝叶斯 · 交互式学习</span>
      </div>
    </div>
  );
}
