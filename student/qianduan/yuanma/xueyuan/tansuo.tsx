import { ArrowRight } from "lucide-react";
import { Link } from "react-router-dom";
import { portraits } from "./tupian";
import "./yangshi.css";

export function ExploreCards() {
  return <section aria-labelledby="academy-entry">
    <div className="qukuai-tou"><h2 id="academy-entry">探索专区</h2><span>贝叶斯学苑空间</span></div>
    <div className="xy-explore-grid">
      <Link to="/xueyuan/xuezhe" className="xy-explore-card">
        <div className="xy-card-art xy-portrait-art" aria-hidden="true">
          <div className="xy-portrait-group">{["smith", "keynes", "woodford"].map(id => <img key={id} src={portraits[id]} alt="" />)}</div>
        </div>
        <div className="xy-card-body"><span className="xy-card-index">01 · 学者对话</span><h3>与经济学家对话</h3><p>每位学者依据自己的著作作答、按自己的方式思考：可自由提问，接受追问，或与他辩论。</p>
          <div className="xy-card-tags"><span>自由对话</span><span>追问</span><span>辩论</span></div>
          <b>走进书房 <ArrowRight size={16} /></b></div>
      </Link>
      <article className="xy-explore-card xy-explore-library">
        <div className="xy-card-art xy-book-art" aria-hidden="true">
          <div className="xy-mini-shelf">{["国富论", "通论", "利率与价格"].map((title,i) => <span key={title} className={"xy-spine tone-" + i}>{title}</span>)}</div>
          <svg className="xy-explore-net" viewBox="0 0 200 150"><g><path d="M30 40 110 60 175 30 M110 60 60 120 170 115 175 30 M110 60 170 115" />
            <text x="30" y="40">分工</text><text x="110" y="60">有效需求</text><text x="175" y="30">预期</text><text x="60" y="120">市场范围</text><text x="170" y="115">利率</text></g></svg>
        </div>
        <div className="xy-card-body"><span className="xy-card-index">02 · 图书馆与知识图谱</span><h3>从书到概念，从概念到联系</h3>
          <p>书架上查导读、论证链与原文；图谱里看概念之间是前置、推导还是对照，并连回自己的课程。</p>
          <div className="xy-card-tags"><span>馆藏图书</span><span>课外拓展</span><span>对话沉淀</span></div>
          <div className="xy-explore-pair">
            <Link to="/xueyuan/tushuguan">理论书架 <ArrowRight size={15} /></Link>
            <Link to="/xueyuan/tupu">学科知识图谱 <ArrowRight size={15} /></Link>
          </div></div>
      </article>
      <Link to="/shijian" className="xy-explore-card xy-explore-practice">
        <div className="xy-card-art xy-practice-art" aria-hidden="true">
          <svg viewBox="0 0 240 150"><path className="r" d="M18 106 C58 106 72 68 118 68 S166 86 218 52" />
            <path className="b" d="M118 68 C144 42 172 34 218 28" /><path className="b" d="M118 68 C148 96 176 112 218 114" />
            {[[18, 106], [118, 68], [218, 52], [218, 28], [218, 114]].map(([x, y], i) => <circle key={i} cx={x} cy={y} r={i < 2 ? 6 : 5} />)}
            <text x="12" y="130">广场</text><text x="106" y="92">贝叶斯小镇</text><text x="192" y="42">银行</text><text x="184" y="132">咖啡店</text></svg>
        </div>
        <div className="xy-card-body"><span className="xy-card-index">03 · 贝叶斯小镇</span><h3>贝叶斯小镇</h3>
          <p>走进小镇，在银行办理贷款审批，在咖啡店制定备货与排班计划……</p>
          <div className="xy-card-tags"><span>银行信贷</span><span>咖啡经营</span><span>情境实验</span></div>
          <b>进入小镇 <ArrowRight size={16} /></b></div>
      </Link>
    </div>
  </section>;
}
