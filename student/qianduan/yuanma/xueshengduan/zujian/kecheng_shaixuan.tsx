import { Button } from "@/gongxiang/jichu/anniu";
import { ToggleGroup, ToggleGroupItem } from "@/gongxiang/jichu/qiehuanzu";

type Option = { value: string; label: string; count: number };
export function CourseFilters({ categories, states, classes, category, status, classroom, order, filtered, onChange, onReset }: {
  categories: Option[];
  states: Option[];
  classes: { value: string; label: string }[];
  category: string;
  status: string;
  classroom: string;
  order: string;
  filtered: boolean;
  onChange: (name: string, value: string) => void;
  onReset: () => void;
}) {
  return <section className="kecheng-shaixuan" aria-label="课程筛选">
    <div className="shaixuan-hang">
      <span className="shaixuan-biaoqian">学科分类</span>
      <ToggleGroup type="single" value={category || "all"} aria-label="学科分类"
        onValueChange={(value) => value && onChange("category", value === "all" ? "" : value)}>
        {categories.map((option) => <ToggleGroupItem key={option.value} value={option.value}>
          {option.label}<span className="shaixuan-jishu">{option.count}</span>
        </ToggleGroupItem>)}
      </ToggleGroup>
    </div>
    <div className="shaixuan-hang">
      <span className="shaixuan-biaoqian">学习状态</span>
      <ToggleGroup type="single" value={status} aria-label="学习状态"
        onValueChange={(value) => value && onChange("status", value === "all" ? "" : value)}>
        {states.map((option) => <ToggleGroupItem key={option.value} value={option.value}>
          {option.label}<span className="shaixuan-jishu">{option.count}</span>
        </ToggleGroupItem>)}
      </ToggleGroup>
      <div className="shaixuan-xuanxiang">
        {classes.length > 0 && <label>所属班级<select aria-label="所属班级" value={classroom} onChange={(event) => onChange("class", event.target.value)}>
          <option value="">全部班级</option>
          {classes.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
        </select></label>}
        <label>排序<select aria-label="课程排序" value={order} onChange={(event) => onChange("sort", event.target.value === "default" ? "" : event.target.value)}>
          <option value="default">默认顺序</option><option value="learning">继续学习优先</option><option value="name">课程名称</option>
        </select></label>
      </div>
    </div>
    {filtered && <div className="shaixuan-tishi"><span>正在显示符合筛选条件的课程</span><Button size="sm" variant="ghost" onClick={onReset}>清空筛选</Button></div>}
  </section>;
}
