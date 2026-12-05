export type Theme = "light";
const KEY = "bayes-theme";

export function currentTheme(): Theme {
  return "light";
}

/** 仅使用浅色模式，并清理旧版缓存的暗色设置。 */
export function initTheme() {
  document.documentElement.dataset.theme = "light";
  document.documentElement.classList.remove("dark", "bx-theme-shift");
  try { localStorage.removeItem(KEY); } catch { /* ignore */ }
}

export function setTheme(_theme?: Theme) {
  initTheme();
}

export function useTheme(): Theme {
  return "light";
}
