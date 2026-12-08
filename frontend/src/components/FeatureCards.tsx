import type { Tab } from "../App";
import { AdaptIcon, AuditIcon, PolishIcon } from "./icons";

const CARDS: Array<{
  key: Tab;
  icon: () => JSX.Element;
  title: string;
  arrow?: boolean;
  desc: string;
}> = [
  {
    key: "audit",
    icon: AuditIcon,
    title: "智能审稿",
    arrow: true,
    desc: "AI智能审核文稿内容，识别敏感词、错误语法、逻辑问题等"
  },
  {
    key: "polish",
    icon: PolishIcon,
    title: "稿件润色",
    desc: "智能优化文稿表达，提升文采，让文章更生动有力"
  },
  {
    key: "adapt",
    icon: AdaptIcon,
    title: "风格适配",
    desc: "根据不同平台和场景，智能调整文稿风格（正式/轻松/专业等）"
  }
];

export function FeatureCards({
  active,
  onSelect
}: {
  active: Tab;
  onSelect: (tab: Tab) => void;
}) {
  return (
    <div className="cards">
      {CARDS.map((card) => {
        const Icon = card.icon;
        return (
          <button
            key={card.key}
            type="button"
            className={`card${active === card.key ? " active" : ""}`}
            onClick={() => onSelect(card.key)}
          >
            <span className="card-icon">
              <Icon />
            </span>
            <h3>
              {card.title}
              {card.arrow && <span className="card-arrow">→</span>}
            </h3>
            <p>{card.desc}</p>
          </button>
        );
      })}
    </div>
  );
}
