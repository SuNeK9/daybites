import { useEffect, useRef, useState } from "react";
import styles from "./Letter.module.css";

export type LetterData = {
  id: string; to: string; title: string; lines: string[];
  total: string; signature: string;
};

export function Letter({data, historySize}: {data: LetterData; historySize: number}) {
  const key = "daybites:folded:" + data.id;
  const initial = useRef(historySize);
  const [open, setOpen] = useState(() => {
    try { return !localStorage.getItem(key); } catch { return true; }
  });
  function fold() {
    setOpen(false);
    try { localStorage.setItem(key, "1"); } catch { /* private browsing */ }
  }
  useEffect(() => {
    if (initial.current !== historySize) {
      initial.current = historySize;
      setOpen(false);
    }
  }, [historySize]);
  if (!open) return <button className={styles.stub} onClick={() => setOpen(true)}>✉　给 {data.to} 的认错小票 · 展开</button>;
  return <div className={styles.paper} role="note" aria-label="食迹认错小票">
    <div className={styles.ribbon}><span>食迹  /  认错小票</span><span>NO. 0001</span></div>
    <div className={styles.body}>
      <div className={styles.to}>致 {data.to}　✦</div>
      <div className={styles.title}>{data.title}</div>
      <svg className={styles.rice} viewBox="0 0 110 101" aria-hidden="true">
        <g stroke="#351d44" strokeWidth="3.8" strokeLinecap="round" strokeLinejoin="round">
          <path d="M54 23Q30 22 31 6Q47 5 54 23Q58 6 78 5Q77 23 54 23" fill="#b5dc70"/>
          <path d="M54 18C35 17 10 59 10 75Q9 92 53 92T99 76C99 60 74 18 54 18Z" fill="#fffef4"/>
          <path d="M39 91V76Q39 72 43 72H65Q69 72 69 76V91Z" fill="#382641"/>
          <path d="M31 49l10 5-11 2m47-7-10 5 11 2M49 61q5-6 10 0" fill="none"/>
          <path d="M34 61q-7 8-7 13a6 6 0 0 0 12 0q0-5-5-13M74 61q-6 8-6 13a6 6 0 0 0 12 0q0-5-6-13" fill="#6bdbf3" strokeWidth="2.4"/>
          <path d="M9 37l9 4m-3-17 9 9m68 7 9-6" stroke="#e14b40"/>
        </g>
      </svg>
      {data.lines.map((line,i)=><div className={styles.line} key={i}>{line}</div>)}
      <div className={styles.total}>{data.total}</div>
      <div className={styles.bottom}><span>{data.signature}</span><button onClick={fold}>收起小票 ↑</button></div>
    </div>
  </div>;
}
