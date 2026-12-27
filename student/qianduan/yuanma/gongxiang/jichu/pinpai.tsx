import { cn } from "@/gongxiang/jichu/yangshi";
import { Link } from "react-router-dom";
export function Logo({ small = false }: { small?: boolean }) {
  return (
    <Link
      to="/"
      className={cn("pinpai", small && "pinpai-small")}
      aria-label="智商博学学习首页"
    >
      <span className="pinpai-tu" aria-hidden="true">
        <img src="/portal-assets/brand.svg?v=20261222-zsboxue" alt="" width="40" height="40" style={{ width: "100%", height: "100%", display: "block" }} />
      </span>
      <span>
        智商博学<small>让每一次学习，都有据可循</small>
      </span>
    </Link>
  );
}
