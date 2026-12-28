"use client";

import { useEffect, useState, RefObject } from "react";

interface ArrowPath {
  d: string;
  key: string;
}

interface OrderedFlowArrowsProps {
  containerRef: RefObject<HTMLDivElement | null>;
  itemCount: number;
  revisionKey: string;
}

export default function OrderedFlowArrows({
  containerRef,
  itemCount,
  revisionKey,
}: OrderedFlowArrowsProps) {
  const [size, setSize] = useState({ w: 0, h: 0 });
  const [paths, setPaths] = useState<ArrowPath[]>([]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || itemCount < 2) {
      setPaths([]);
      return;
    }

    const measure = () => {
      const containerRect = el.getBoundingClientRect();
      const cards = Array.from(el.querySelectorAll<HTMLElement>("[data-flow-card='true']"));
      if (cards.length < 2) {
        setPaths([]);
        return;
      }

      const boxes = cards.map((node) => {
        const r = node.getBoundingClientRect();
        return {
          x: r.left - containerRect.left,
          y: r.top - containerRect.top,
          w: r.width,
          h: r.height,
        };
      });

      const nextPaths: ArrowPath[] = [];
      for (let i = 0; i < boxes.length - 1; i++) {
        const a = boxes[i];
        const b = boxes[i + 1];
        const aCy = a.y + a.h / 2;
        const bCy = b.y + b.h / 2;
        const sameRow = Math.abs(bCy - aCy) < Math.min(a.h, b.h) * 0.45;

        if (sameRow) {
          const x1 = a.x + a.w + 1;
          const x2 = b.x - 2;
          const y1 = a.y + a.h * (i % 2 === 0 ? 0.34 : 0.42);
          const y2 = b.y + b.h * (i % 2 === 0 ? 0.42 : 0.34);
          const dx = Math.max(x2 - x1, 12);
          const bend = i % 2 === 0 ? -16 : 16;
          nextPaths.push({
            key: `same-${i}`,
            d: `M ${x1} ${y1} C ${x1 + dx * 0.35} ${y1 + bend}, ${x2 - dx * 0.35} ${y2 - bend}, ${x2} ${y2}`,
          });
        } else {
          const x1 = a.x + a.w * 0.5;
          const y1 = a.y + a.h + 1;
          const x2 = b.x + b.w * 0.5;
          const y2 = b.y - 3;
          const gapY = Math.max(y2 - y1, 18);
          const c1y = y1 + gapY * 0.52;
          const c2y = y2 - gapY * 0.52;
          nextPaths.push({
            key: `wrap-${i}`,
            d: `M ${x1} ${y1} C ${x1} ${c1y}, ${x2} ${c2y}, ${x2} ${y2}`,
          });
        }
      }

      setSize({ w: containerRect.width, h: containerRect.height });
      setPaths(nextPaths);
    };

    const rafId = requestAnimationFrame(measure);
    const observer = new ResizeObserver(() => measure());
    observer.observe(el);
    window.addEventListener("resize", measure);

    return () => {
      cancelAnimationFrame(rafId);
      observer.disconnect();
      window.removeEventListener("resize", measure);
    };
  }, [containerRef, itemCount, revisionKey]);

  if (paths.length === 0 || size.w === 0 || size.h === 0) return null;

  return (
    <svg
      aria-hidden="true"
      width={size.w}
      height={size.h}
      viewBox={`0 0 ${size.w} ${size.h}`}
      className="pointer-events-none absolute inset-0 z-20 overflow-visible"
    >
      <defs>
        <marker
          id="seq-flow-arrow"
          viewBox="0 0 10 10"
          refX="8"
          refY="5"
          markerWidth="6.5"
          markerHeight="6.5"
          orient="auto"
        >
          <path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="#E50914" />
        </marker>
      </defs>
      {paths.map((p) => (
        <g key={p.key}>
          <path
            d={p.d}
            fill="none"
            stroke="#E50914"
            strokeOpacity="0.22"
            strokeWidth="5"
            strokeLinecap="round"
          />
          <path
            d={p.d}
            fill="none"
            stroke="#E50914"
            strokeWidth="2.2"
            strokeLinecap="round"
            markerEnd="url(#seq-flow-arrow)"
          />
        </g>
      ))}
    </svg>
  );
}
