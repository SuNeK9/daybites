import { useEffect, useLayoutEffect, useRef, type ReactNode } from "react";
import { AlertCircle, X } from "lucide-react";

export function Brand() {
  return <div className="brand"><img src="/art/mark.svg" alt="" width="46" height="46" />
    <span>食迹</span><span className="brand-en">DayBites</span></div>;
}

export function ErrorNotice({ message }: { message: string }) {
  return message && <div role="alert" className="error"><AlertCircle size={18} />{message}</div>;
}

export function Sheet({ title, children, close, wide, busy, error, headerAction }: {
  title: string; children: ReactNode; close: () => void; wide?: boolean; busy: boolean; error: string;
  headerAction?: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  useEffect(() => {
    if (error) ref.current?.querySelector('[role="alert"]')?.scrollIntoView({ block: "nearest" });
  }, [error]);
  return <dialog ref={ref} className={wide ? "wide" : ""} aria-label={title}
    onCancel={event => { event.preventDefault(); if (!busy) close(); }}
    onClick={event => { if (event.target === ref.current && !busy) close(); }}>
    <div className="sheet">
      <header><h2>{title}</h2>{headerAction}<button aria-label="关闭" className="icon-button" disabled={busy} onClick={close}><X /></button></header>
      <fieldset disabled={busy}>{children}</fieldset>
      <ErrorNotice message={error} />
    </div>
  </dialog>;
}
