import { NavLink } from "react-router-dom";

export function AcademyNav() {
  return <nav className="xy-local-nav" aria-label="学苑功能">
    <NavLink to="/xueyuan/xuezhe">学者对话</NavLink>
    <NavLink to="/xueyuan/tushuguan">理论书架</NavLink>
    <NavLink to="/xueyuan/tupu">学科知识图谱</NavLink>
    <NavLink to="/shijian">贝叶斯小镇</NavLink>
  </nav>;
}
