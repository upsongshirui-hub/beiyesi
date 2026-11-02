import { Button } from "@/gongxiang/jichu/anniu";
import { EmptyView } from "@/gongxiang/jichu/fankui";
import { cn } from "@/gongxiang/jichu/yangshi";
import type { Course } from "@/gongxiang/kecheng/xieyi";
import { ChevronRight, FileText, FlaskConical, MessageCircle } from "lucide-react";
import { Link } from "react-router-dom";
import { availableActivities } from "../xuexi/liucheng";

const icons = { experiment: FlaskConical, assessment: FileText, discussion: MessageCircle };

export function CourseActivities({ course, link, compact = false, active }: {
  course: Course; link: (page: string) => string; compact?: boolean; active?: string;
}) {
  return availableActivities(course).map((activity) => {
    const Icon = icons[activity.key];
    return <Link key={activity.key} to={link(activity.path)}
      className={compact ? cn("mulu-xiang", active === activity.path && "active") : undefined}>
      <Icon size={compact ? 16 : 21} />
      {compact ? <span>{activity.label}</span> : <div><strong>{activity.label}</strong><small>{activity.description}</small></div>}
      <ChevronRight size={16} />
    </Link>;
  });
}

export function ActivityUnavailable({ title, back }: { title: string; back: string }) {
  return <div className="ye-rongqi"><EmptyView title={title + "暂未开放"}
    description="当前可以阅读课件和向助教提问。其他学习任务开放后会显示在课程目录中。"
    action={<Button asChild><Link to={back}>回到课件</Link></Button>} /></div>;
}
