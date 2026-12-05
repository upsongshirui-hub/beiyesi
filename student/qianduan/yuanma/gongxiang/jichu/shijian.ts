export const dateText = (date: string) =>
  new Intl.DateTimeFormat("zh-CN", {
    month: "long",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(date));

export function formatMinuteTime(value?: string): string {
  if (!value) return "";
  const raw = String(value).trim();
  const date = new Date(/(?:Z|[+-]\d\d:\d\d)$/i.test(raw) ? raw : raw.replace(" ", "T") + "Z");
  if (Number.isNaN(date.getTime())) return "";
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}
