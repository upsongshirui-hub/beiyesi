import { ArrowRight } from "lucide-react";
import { Link } from "react-router-dom";
import "./yangshi.css";

export function ExploreCards() {
  return <section aria-labelledby="academy-entry">
    <div className="qukuai-tou"><h2 id="academy-entry">探索专区</h2><span>智商博学学苑空间</span></div>
    <article className="xy-explore-card xy-explore-library">
      <div className="xy-card-art xy-book-art" aria-hidden="true">
        <div className="xy-mini-shelf">{["国富论", "通论", "利率与价格"].map((title,i) => <span key={title} className={"xy-spine tone-" + i}>{title}</span>)}</div>
        <svg className="xy-explore-net" viewBox="0 0 200 150"><g><path d="M30 40 110 60 175 30 M110 60 60 120 170 115 175 30 M110 60 170 115" />
          <text x="30" y="40">分工</text><text x="110" y="60">有效需求</text><text x="175" y="30">预期</text><text x="60" y="120">市场范围</text><text x="170" y="115">利率</text></g></svg>
      </div>
      <div className="xy-card-body"><span className="xy-card-index">图书馆与知识图谱</span><h3>从书到概念，从概念到联系</h3>
        <p>书架上查导读、论证链与原文；图谱里看概念之间是前置、推导还是对照，并连回自己的课程。</p>
        <div className="xy-card-tags"><span>馆藏图书</span><span>课外拓展</span><span>对话沉淀</span></div>
        <div className="xy-explore-pair">
          <Link to="/xueyuan/tushuguan">理论书架 <ArrowRight size={15} /></Link>
          <Link to="/xueyuan/tupu">学科知识图谱 <ArrowRight size={15} /></Link>
        </div></div>
    </article>
  </section>;
}
