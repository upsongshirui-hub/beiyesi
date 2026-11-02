import { useEffect, useRef, useState } from "react";
import { ShowcaseVisual } from "./huamian";
import type { ShowcaseSlide } from "./neirong";
export function ShowcaseCarousel({ slides }: { slides: ShowcaseSlide[] }) {
  const [index, setIndex] = useState(0);
  const region = useRef<HTMLElement>(null);
  const [hidden, setHidden] = useState(document.hidden);
  const [reduced, setReduced] = useState(
    () => matchMedia("(prefers-reduced-motion: reduce)").matches,
  );
  const active = Math.min(index, slides.length - 1);
  const automatic = !hidden && !reduced && slides.length > 1;
  useEffect(() => {
    const media = matchMedia("(prefers-reduced-motion: reduce)");
    const change = () => setReduced(media.matches);
    const visibility = () => setHidden(document.hidden);
    media.addEventListener("change", change);
    document.addEventListener("visibilitychange", visibility);
    return () => {
      media.removeEventListener("change", change);
      document.removeEventListener("visibilitychange", visibility);
    };
  }, []);
  useEffect(() => {
    if (!automatic) return;
    const timer = setInterval(() => {
      if (!region.current?.matches(":hover, :focus-within"))
        setIndex((current) => (current + 1) % slides.length);
    }, 7000);
    return () => clearInterval(timer);
  }, [automatic, slides.length]);
  if (!slides.length) return null;
  const firstDot = Math.min(
    Math.max(active - 2, 0),
    Math.max(slides.length - 5, 0),
  );
  return (
    <section
      className="denglu-lunbo"
      ref={region}
      aria-label="教学体验展示"
      aria-roledescription="轮播"
      tabIndex={0}
    >
      <div className="lunbo-shichuang">
        <div
          className="lunbo-guidao"
          style={{ transform: `translateX(-${active * 100}%)` }}
        >
          {slides.map((slide, i) => (
            <article
              key={slide.id}
              className="lunbo-yiye"
              aria-hidden={i !== active}
              inert={i !== active}
              aria-roledescription="幻灯片"
              aria-label={`${i + 1} / ${slides.length}`}
            >
              <span className="lunbo-meibiao">{slide.eyebrow}</span>
              <h1>{slide.title}</h1>
              <p>{slide.description}</p>
              <ShowcaseVisual slide={slide} />
            </article>
          ))}
        </div>
      </div>
      {slides.length > 1 && (
        <div className="lunbo-kongzhi" aria-hidden="true">
          <div className="lunbo-dingwei">
            <span className="lunbo-yema">
              <b>{String(active + 1).padStart(2, "0")}</b>
              <i>/</i>
              {String(slides.length).padStart(2, "0")}
            </span>
            <div className="lunbo-yuandian">
              {slides.slice(firstDot, firstDot + 5).map((slide, i) => (
                <span
                  key={slide.id}
                  className={active === firstDot + i ? "active" : undefined}
                />
              ))}
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
