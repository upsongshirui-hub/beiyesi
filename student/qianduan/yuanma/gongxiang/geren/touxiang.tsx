import { Leaf, Mountain, Sparkles, Waves } from "lucide-react";
import { useGexinghua } from "./gexinghua";

export const avatars = [
  { id: "ye", label: "新叶", Icon: Leaf },
  { id: "shan", label: "远山", Icon: Mountain },
  { id: "hai", label: "潮汐", Icon: Waves },
  { id: "xing", label: "星光", Icon: Sparkles },
] as const;

export function Avatar({
  kind,
  size = "small",
}: {
  kind?: (typeof avatars)[number]["id"];
  size?: "small" | "large";
}) {
  const prefs = useGexinghua();
  const picked = kind ?? prefs.avatar;
  const { Icon } = avatars.find((a) => a.id === picked) || avatars[0];
  return (
    <span aria-hidden="true" className={`geren-touxiang ${picked} ${size}`}>
      <Icon strokeWidth={1.4} />
    </span>
  );
}
