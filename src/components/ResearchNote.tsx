import { ExternalLink } from "lucide-react";
import type { Research } from "@/lib/journal";

const labels = { history: "历史", library: "食品库", official: "官网", web: "网页" };
export function ResearchNote({ research }: { research?: Research }) {
  if (!research) return null;
  return <div className="research">
    {research.comparison && <p>{research.comparison}</p>}
    {research.sources.map((source, index) => <div key={index} className="research-source">
      <div><span>{labels[source.kind]}</span>
        {source.url ? <a href={source.url} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">
          {source.title}<ExternalLink aria-hidden size={12} />
        </a> : <strong>{source.title}</strong>}
      </div>
      <p>{source.detail}</p>
    </div>)}
  </div>;
}
