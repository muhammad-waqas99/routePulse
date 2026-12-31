import { useId, useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Check, ChevronDown } from "lucide-react";

interface Props {
  label: string;
  options: { value: string; label: string; detail?: string }[];
  value: string;
  onChange: (value: string) => void;
  icon?: ReactNode;
  disabled?: boolean;
  placeholder?: string;
  compact?: boolean;
}

export default function AnalysisSelect({ label, options, value, onChange, icon, disabled, placeholder, compact }: Props) {
  const id = useId();
  const trigger = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLUListElement>(null);
  const search = useRef({ text: "", time: 0 });
  const [active, setActive] = useState<number | null>(null);
  const selected = options.findIndex(option => option.value === value);
  const open = active !== null && !disabled && !!options.length;

  useLayoutEffect(() => {
    if (!open) return;
    function position() {
      if (!trigger.current || !menu.current) return;
      const rect = trigger.current.getBoundingClientRect();
      if (rect.bottom < 0 || rect.top > window.innerHeight) {
        setActive(null);
        return;
      }
      const below = window.innerHeight - rect.bottom - 12;
      const above = rect.top - 12;
      const upward = below < Math.min(menu.current.scrollHeight, 300) && above > below;
      const width = Math.min(Math.max(172, rect.width), window.innerWidth - 16);
      Object.assign(menu.current.style, {
        width: width + "px",
        left: Math.max(8, Math.min(rect.left, window.innerWidth - width - 8)) + "px",
        top: upward ? "auto" : rect.bottom + 6 + "px",
        bottom: upward ? window.innerHeight - rect.top + 6 + "px" : "auto",
        maxHeight: Math.min(290, upward ? above : below) + "px",
      });
    }
    function dismiss(event: PointerEvent) {
      if (event.target instanceof Node && !menu.current?.contains(event.target) && !trigger.current?.contains(event.target)) setActive(null);
    }
    position();
    window.addEventListener("resize", position);
    function handleScroll(event: Event) {
      if (event.target !== menu.current) setActive(null);
    }
    window.addEventListener("scroll", handleScroll, true);
    document.addEventListener("pointerdown", dismiss);
    return () => {
      window.removeEventListener("resize", position);
      window.removeEventListener("scroll", handleScroll, true);
      document.removeEventListener("pointerdown", dismiss);
    };
  }, [open]);

  useLayoutEffect(() => {
    if (!open || !menu.current) return;
    const list = menu.current;
    const option = list.children[active];
    if (!(option instanceof HTMLElement)) return;
    const top = option.offsetTop;
    const bottom = top + option.offsetHeight;
    if (top < list.scrollTop) list.scrollTop = top;
    else if (bottom > list.scrollTop + list.clientHeight) list.scrollTop = bottom - list.clientHeight;
  }, [active, open]);

  function choose(index: number) {
    setActive(null);
    if (index !== selected) onChange(options[index].value);
    trigger.current?.focus({ preventScroll: true });
  }

  function navigate(event: KeyboardEvent<HTMLButtonElement>) {
    const { key } = event;
    if (key === "Tab") {
      setActive(null);
      return;
    }
    if (key === "Escape") setActive(null);
    else if (key === "ArrowDown" || key === "ArrowUp") {
      const step = key === "ArrowDown" ? 1 : -1;
      setActive(open ? (active + step + options.length) % options.length : Math.max(selected, 0));
    } else if (key === "Home") setActive(0);
    else if (key === "End") setActive(options.length - 1);
    else if (open && (key === "Enter" || key === " ")) choose(active);
    else if (key.length === 1 && key !== " " && !event.ctrlKey && !event.metaKey && !event.altKey) {
      const time = Date.now();
      const text = (time - search.current.time < 650 ? search.current.text : "") + key.toLowerCase();
      search.current = { time, text };
      const index = options.findIndex(option => option.label.toLowerCase().split(" ").some(word => word.startsWith(text)));
      if (index >= 0) setActive(index);
    } else return;
    event.preventDefault();
  }

  return (
    <div className="min-w-0">
      <label htmlFor={id} className={compact ? "sr-only" : "mb-1.5 block text-sm font-medium"}>{label}</label>
      <button ref={trigger} id={id} type="button" role="combobox" aria-expanded={open}
        aria-controls={open ? id + "-list" : undefined} aria-activedescendant={open ? id + "-" + active : undefined}
        disabled={disabled || !options.length}
        onClick={() => setActive(open ? null : Math.max(selected, 0))}
        onKeyDown={navigate}
        className="flex h-11 w-full items-center gap-2 rounded-lg border border-border bg-white px-3 text-left text-sm text-foreground hover:border-primary/60 focus-visible:outline-2 focus-visible:outline-primary disabled:cursor-default disabled:bg-surface-secondary disabled:text-secondary aria-expanded:border-primary aria-expanded:ring-2 aria-expanded:ring-primary/10">
        {icon}
        <span className="flex-1 truncate tabular-nums">{options[selected]?.label ?? placeholder}</span>
        <ChevronDown size={16} aria-hidden className={open ? "rotate-180" : "text-secondary"} />
      </button>
      {open && createPortal(
        <ul id={id + "-list"} role="listbox" aria-label={label} ref={menu}
          onMouseDown={event => event.preventDefault()}
          className="fixed z-[1100] overflow-y-auto overscroll-contain rounded-xl border border-border bg-white p-1 text-sm text-foreground shadow-lg">
          {options.map((option, index) => (
            <li key={option.value} id={id + "-" + index} role="option" aria-selected={index === selected}
              onClick={() => choose(index)}
              className={`flex min-h-10 cursor-pointer items-center justify-between gap-2 rounded-lg px-3 py-2 hover:bg-surface-secondary aria-selected:font-medium aria-selected:text-primary ${active === index ? "bg-primary-soft" : ""}`}>
              <span>{option.label}{option.detail && <span className="block text-xs font-normal text-secondary">{option.detail}</span>}</span>
              {selected === index && <Check size={16} aria-hidden />}
            </li>
          ))}
        </ul>, document.body,
      )}
    </div>
  );
}
