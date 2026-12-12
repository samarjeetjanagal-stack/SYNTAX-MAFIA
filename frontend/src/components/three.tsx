import { useState, type CSSProperties, type ReactNode, type MouseEvent } from "react";
import { motion, useMotionValue, useReducedMotion, useSpring, useTransform } from "framer-motion";

/** Mouse-tracking 3D tilt card with shine. Flat when the user prefers reduced motion. */
export function TiltCard({ children, className = "", max = 12 }: { children: ReactNode; className?: string; max?: number }) {
  const reduce = useReducedMotion();
  const x = useMotionValue(0);
  const y = useMotionValue(0);
  const rotateX = useSpring(useTransform(y, [-0.5, 0.5], [max, -max]), { stiffness: 260, damping: 26 });
  const rotateY = useSpring(useTransform(x, [-0.5, 0.5], [-max, max]), { stiffness: 260, damping: 26 });
  const shineX = useTransform(x, [-0.5, 0.5], ["0%", "100%"]);
  const shineY = useTransform(y, [-0.5, 0.5], ["0%", "100%"]);
  const shine = useTransform([shineX, shineY], ([sx, sy]) => `radial-gradient(circle at ${sx} ${sy}, rgba(198,242,78,0.16), transparent 55%)`);

  const move = (e: MouseEvent<HTMLDivElement>) => {
    if (reduce) return;
    const r = e.currentTarget.getBoundingClientRect();
    x.set((e.clientX - r.left) / r.width - 0.5);
    y.set((e.clientY - r.top) / r.height - 0.5);
  };
  const leave = () => {
    x.set(0);
    y.set(0);
  };

  return (
    <div style={{ perspective: 900 }} className={className}>
      <motion.div
        onMouseMove={move}
        onMouseLeave={leave}
        style={reduce ? undefined : { rotateX, rotateY, transformStyle: "preserve-3d" }}
        className="relative h-full rounded-2xl border border-ink-600 bg-ink-850 shadow-[0_30px_60px_-30px_rgba(0,0,0,0.8)]"
      >
        {!reduce && <motion.div className="pointer-events-none absolute inset-0 rounded-2xl" style={{ background: shine }} />}
        <div style={reduce ? undefined : { transform: "translateZ(40px)" }} className="relative h-full">
          {children}
        </div>
      </motion.div>
    </div>
  );
}

/** Click-to-flip 3D card. With reduced motion it swaps faces without rotation. */
export function FlipCard({ front, back, className = "" }: { front: ReactNode; back: ReactNode; className?: string }) {
  const [flipped, setFlipped] = useState(false);
  const reduce = useReducedMotion();
  const toggle = () => setFlipped((f) => !f);
  if (reduce)
    return (
      <div className={`relative cursor-pointer ${className}`} onClick={toggle} role="button" aria-pressed={flipped} tabIndex={0} onKeyDown={(e) => e.key === "Enter" && toggle()}>
        <div className="absolute inset-0 rounded-2xl border border-ink-600 bg-ink-850 p-6">{flipped ? back : front}</div>
      </div>
    );
  return (
    <div className={`relative cursor-pointer ${className}`} style={{ perspective: 1200 }} onClick={toggle} role="button" aria-pressed={flipped} tabIndex={0} onKeyDown={(e) => e.key === "Enter" && toggle()}>
      <motion.div className="relative h-full w-full" style={{ transformStyle: "preserve-3d" }} animate={{ rotateY: flipped ? 180 : 0 }} transition={{ type: "spring", stiffness: 90, damping: 16 }}>
        <div className="absolute inset-0 rounded-2xl border border-ink-600 bg-ink-850 p-6" style={{ backfaceVisibility: "hidden", WebkitBackfaceVisibility: "hidden" }}>
          {front}
        </div>
        <div className="absolute inset-0 rounded-2xl border border-lime/40 bg-ink-850 p-6" style={{ backfaceVisibility: "hidden", WebkitBackfaceVisibility: "hidden", transform: "rotateY(180deg)" }}>
          {back}
        </div>
      </motion.div>
    </div>
  );
}

/** Layered parallax hero: layers sit at different translateZ depths and respond to the pointer. */
export function ParallaxHero({ title, subtitle, children }: { title: ReactNode; subtitle: ReactNode; children?: ReactNode }) {
  const reduce = useReducedMotion();
  const mx = useMotionValue(0);
  const my = useMotionValue(0);
  const rx = useSpring(useTransform(my, [-0.5, 0.5], [6, -6]), { stiffness: 120, damping: 20 });
  const ry = useSpring(useTransform(mx, [-0.5, 0.5], [-8, 8]), { stiffness: 120, damping: 20 });

  const move = (e: MouseEvent<HTMLDivElement>) => {
    if (reduce) return;
    const r = e.currentTarget.getBoundingClientRect();
    mx.set((e.clientX - r.left) / r.width - 0.5);
    my.set((e.clientY - r.top) / r.height - 0.5);
  };
  const layer = (z: number): CSSProperties => (reduce ? {} : { transform: `translateZ(${z}px)` });

  return (
    <div className="relative overflow-hidden rounded-3xl border border-ink-700 bg-ink-900" style={{ perspective: 1100 }} onMouseMove={move} onMouseLeave={() => { mx.set(0); my.set(0); }}>
      <motion.div className="relative min-h-[260px] px-8 py-10 md:px-12" style={reduce ? undefined : { rotateX: rx, rotateY: ry, transformStyle: "preserve-3d" }}>
        {/* depth layer: grid plane */}
        <div
          aria-hidden
          className="pointer-events-none absolute -inset-10 opacity-60"
          style={{
            ...layer(-120),
            backgroundImage: "linear-gradient(rgba(198,242,78,0.08) 1px, transparent 1px), linear-gradient(90deg, rgba(198,242,78,0.08) 1px, transparent 1px)",
            backgroundSize: "44px 44px",
            maskImage: "radial-gradient(ellipse at 70% 40%, black 20%, transparent 70%)",
          }}
        />
        {/* depth layer: stacked document sheets (signifies resumes) */}
        <div aria-hidden className="pointer-events-none absolute right-10 top-8 hidden md:block" style={{ ...layer(-40), transformStyle: "preserve-3d" }}>
          {[0, 1, 2, 3].map((i) => (
            <div
              key={i}
              className="absolute h-44 w-32 rounded-lg border border-ink-500 bg-ink-800/90"
              style={{ transform: `translate3d(${i * 22}px, ${i * 14}px, ${i * 30}px) rotate(${-8 + i * 4}deg)` }}
            >
              <div className="m-3 h-1.5 w-16 rounded bg-ink-500" />
              <div className="mx-3 mt-2 h-1 w-20 rounded bg-ink-600" />
              <div className="mx-3 mt-1.5 h-1 w-14 rounded bg-ink-600" />
              <div className="mx-3 mt-1.5 h-1 w-[4.5rem] rounded bg-ink-600" />
              {i === 3 && <div className="mx-3 mt-3 h-1 w-10 rounded bg-lime" />}
            </div>
          ))}
        </div>
        {/* foreground: copy */}
        <div className="relative max-w-2xl" style={layer(60)}>
          <div className="label mb-3 text-lime">Multi-Agent Candidate Intelligence</div>
          <h1 className="font-display text-4xl font-bold leading-[1.05] tracking-tight text-ink-100 md:text-5xl">{title}</h1>
          <p className="mt-4 max-w-xl text-sm leading-relaxed text-ink-300">{subtitle}</p>
          {children && <div className="mt-6 flex flex-wrap gap-2">{children}</div>}
        </div>
      </motion.div>
    </div>
  );
}
