/* 剧情和工作台共用的 ECharts 容器生命周期。 */
const coffeeCharts = (() => {
  const mounted = new Map();
  const observer = new ResizeObserver(entries => {
    for (const { target, contentRect } of entries) {
      const chart = mounted.get(target);
      if (chart && contentRect.width && contentRect.height &&
          (chart.getWidth() !== target.clientWidth || chart.getHeight() !== target.clientHeight)) chart.resize();
    }
  });
  function dispose(el) {
    observer.unobserve(el);
    mounted.get(el).dispose();
    mounted.delete(el);
  }
  function replace(chart, option) {
    const settings = {
      aria: { enabled: true }, animationDuration: 320,
      textStyle: { fontFamily: 'Microsoft YaHei, Noto Sans SC, sans-serif' }, ...option,
    };
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) settings.animation = false;
    if (option.tooltip) settings.tooltip = { confine: true, ...option.tooltip };
    if (option.legend) settings.legend = { type: 'scroll', ...option.legend };
    if (option.xAxis && !Array.isArray(option.xAxis)) {
      settings.xAxis = { ...option.xAxis, axisLabel: { hideOverlap: true, ...option.xAxis.axisLabel } };
    }
    chart.setOption(settings, true);
  }
  function create(el, option) {
    for (const old of mounted.keys()) if (!old.isConnected || old === el) dispose(old);
    const chart = echarts.init(el, null, { renderer: 'canvas' });
    replace(chart, option);
    mounted.set(el, chart);
    observer.observe(el);
    return chart;
  }
  return { create, replace, clear() { for (const el of mounted.keys()) dispose(el); } };
})();
