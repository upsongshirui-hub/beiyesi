import { type ReactNode } from "react";
export function PageHeading({
  eyebrow,
  title,
  description,
  action,
  level = 1,
}: {
  eyebrow?: string;
  title: string;
  description?: string;
  action?: ReactNode;
  level?: 1 | 2;
}) {
  const Heading = level === 1 ? "h1" : "h2";
  return (
    <div className="yemei">
      <div>
        {eyebrow && <div className="meibiao">{eyebrow}</div>}
        <Heading>{title}</Heading>
        {description && <p>{description}</p>}
      </div>
      {action}
    </div>
  );
}
