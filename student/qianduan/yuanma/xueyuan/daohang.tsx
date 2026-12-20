import { createPath, NavLink, useLocation } from "react-router-dom";

export function AcademyNav() {
  const location = useLocation();
  return <nav className="xy-local-nav" aria-label="学苑功能">
    <NavLink to="/xueyuan/xuezhe">与大师对话</NavLink>
    <NavLink to="/xueyuan/tushuguan">理论书架</NavLink>
    <NavLink to="/xueyuan/tupu">学科知识图谱</NavLink>
    <NavLink to="/shijian" state={{ fromStudentPage: createPath(location) }}>经管实验</NavLink>
  </nav>;
}

