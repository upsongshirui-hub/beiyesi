import { cn } from "@/gongxiang/jichu/yangshi";
import type { Course } from "@/gongxiang/kecheng/xieyi";
export function CourseArt({
  kind = "regression",
  className = "",
}: {
  kind?: Course["cover"];
  className?: string;
}) {
  return (
    <div className={cn("kecheng-tu", kind, className)} aria-hidden="true">
      <div className="tu-wangge" />
      <svg viewBox="0 0 400 240">
        {kind === "regression" ? (
          <>
            <path
              d="M60 185H350 M70 195V36"
              stroke="currentColor"
              opacity=".25"
            />
            <path d="M80 172L335 66" stroke="#d4b87d" strokeWidth="3" />
            {[
              [95, 155],
              [125, 163],
              [147, 129],
              [175, 148],
              [196, 110],
              [223, 96],
              [245, 116],
              [272, 76],
              [303, 85],
              [327, 45],
            ].map(([x, y], i) => (
              <g key={i}>
                <path
                  d={"M" + x + " " + y + "V" + (205 - x * 0.42)}
                  stroke="#acc4b2"
                  strokeDasharray="3 4"
                  opacity=".4"
                />
                <circle
                  cx={x}
                  cy={y}
                  r={4.5}
                  fill={i % 3 ? "#bbcebc" : "#d4b87d"}
                />
              </g>
            ))}
            <text
              x="244"
              y="187"
              fill="#e2ddbd"
              fontSize="27"
              fontFamily="Georgia"
              fontStyle="italic"
            >
              ŷ = wx + b
            </text>
          </>
        ) : kind === "statistics" ? (
          <>
            <path
              d="M45 178H355 M200 40V194"
              stroke="currentColor"
              opacity=".25"
            />
            <path
              d="M45 178C122 179 136 48 200 48S280 179 355 178"
              fill="none"
              stroke="#bc8263"
              strokeWidth="3"
            />
            <path
              d="M45 178C122 179 136 48 200 48S280 179 355 178Z"
              fill="#bc8263"
              opacity=".13"
            />
            <text
              x="285"
              y="63"
              fill="currentColor"
              opacity=".6"
              fontSize="25"
              fontFamily="Georgia"
            >
              μ, σ²
            </text>
          </>
        ) : (
          <>
            <path
              d="M71 61L43 91L71 121 M318 120L346 150L318 180"
              fill="none"
              stroke="#c3bd95"
              strokeWidth="3"
            />
            {[95, 122, 149, 176].map((y, i) => (
              <g key={y}>
                <path
                  d={
                    "M" + (110 + (i % 2) * 18) + " " + y + "H" + (280 - i * 16)
                  }
                  stroke={i % 2 ? "#97b5a2" : "#cdb479"}
                  strokeWidth="7"
                  strokeLinecap="round"
                  opacity=".75"
                />
              </g>
            ))}
            <text
              x="274"
              y="65"
              fill="#dddfc9"
              fontSize="18"
              fontFamily="monospace"
            >
              f(x)
            </text>
          </>
        )}
      </svg>
      <span className="tu-zhang">
        {kind === "regression"
          ? "LINEAR REGRESSION"
          : kind === "statistics"
            ? "PROBABILITY & STATISTICS"
            : "DATA & DISCOVERY"}
      </span>
    </div>
  );
}
