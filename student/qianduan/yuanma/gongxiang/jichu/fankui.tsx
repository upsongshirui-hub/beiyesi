import { Button } from "@/gongxiang/jichu/anniu";
import { Skeleton } from "@/gongxiang/jichu/guping";
import {
  Empty,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "@/gongxiang/jichu/kongzhuangtai";
import { Alert, AlertDescription, AlertTitle } from "@/gongxiang/jichu/tishi";
import { BookOpen, CircleHelp, RefreshCw } from "lucide-react";
import { type ReactNode } from "react";
export function Loading({ label = "正在准备学习内容…" }: { label?: string }) {
  return (
    <div className="jiazai" role="status">
      <Skeleton className="h-8 w-1/3" />
      <Skeleton className="h-32 w-full" />
      <Skeleton className="h-5 w-2/3" />
      <span>{label}</span>
    </div>
  );
}

export function ErrorView({
  error,
  retry,
}: {
  error: unknown;
  retry?: () => void;
}) {
  return (
    <div className="cuowu">
      <Alert variant="destructive">
        <CircleHelp />
        <AlertTitle>暂时无法载入</AlertTitle>
        <AlertDescription>
          {error instanceof Error ? error.message : "请稍后再试。"}
        </AlertDescription>
      </Alert>
      {retry && (
        <Button variant="outline" onClick={retry}>
          <RefreshCw data-icon="inline-start" />
          重新载入
        </Button>
      )}
    </div>
  );
}

export function EmptyView({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <Empty>
      <EmptyHeader>
        <EmptyMedia variant="icon">
          <BookOpen />
        </EmptyMedia>
        <EmptyTitle>{title}</EmptyTitle>
        <EmptyDescription>{description}</EmptyDescription>
      </EmptyHeader>
      {action}
    </Empty>
  );
}
