// The front page: the TWIGGY wordmark over the dish slideshow, then "How Twiggy works". "Try now" opens the app.
import { useEffect, useRef } from "react";
import { Link } from "react-router-dom";
import { API_URL } from "../api";
import { useSlideshow } from "../components/DishBackdrop";

export default function Landing() {
  const { dish, playing, toggle } = useSlideshow();
  const list = useRef<HTMLDivElement>(null);
  const route = useRef<SVGSVGElement>(null);

  // Wake the backend while the visitor reads, so "Try now" opens the form without a cold-start wait.
  useEffect(() => {
    fetch(`${API_URL}/health`).catch(() => {});
  }, []);

  // Route line: runs through the four icons and fills in as you scroll.
  useEffect(() => {
    const box = list.current!, svg = route.current!;
    const [plan, done] = svg.querySelectorAll("path");
    const head = svg.querySelector("circle")!;
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    let length = 0, tick = 0;

    const follow = () => {
      if (!length) return;
      const y = innerHeight * 0.6 - box.getBoundingClientRect().top;
      let a = 0, b = length;
      if (still) a = length;
      else for (let n = 0; n < 16; n++) { const m = (a + b) / 2; plan.getPointAtLength(m).y < y ? (a = m) : (b = m); }
      done.style.strokeDasharray = `${a} ${length + 50}`;
      const p = plan.getPointAtLength(a);
      head.setAttribute("cx", String(p.x));
      head.setAttribute("cy", String(p.y));
    };
    const lay = () => {
      const o = box.getBoundingClientRect();
      const pts = [...box.querySelectorAll(".disc")].map((e) => {
        const r = e.getBoundingClientRect();
        return [r.x + r.width / 2 - o.x, r.y + r.height / 2 - o.y];
      });
      const d = pts
        .map(([x, y], i) => {
          if (!i) return `M${x} ${y}`;
          const [px, py] = pts[i - 1], m = (py + y) / 2;
          return `C${px} ${m} ${x} ${m} ${x} ${y}`;
        })
        .join("");
      plan.setAttribute("d", d);
      done.setAttribute("d", d);
      length = plan.getTotalLength();
      follow();
    };
    const onScroll = () => { tick ||= requestAnimationFrame(() => { tick = 0; follow(); }); };

    const ro = new ResizeObserver(lay);
    ro.observe(box);
    addEventListener("scroll", onScroll, { passive: true });
    return () => {
      ro.disconnect();
      removeEventListener("scroll", onScroll);
      cancelAnimationFrame(tick);
    };
  }, []);

  const toSteps = (e: React.MouseEvent) => {
    e.preventDefault();
    document.getElementById("steps")?.scrollIntoView({ behavior: "smooth" });
  };

  return (
    <div className="landing">
      <header className="hero">
        <div className="lead">
          <h1>TWIGGY</h1>
          <Link className="try" to="/app">Try now</Link>
        </div>
        <div className="bar">
          <div className="now">
            <button type="button" onClick={toggle} aria-label={playing ? "Pause slideshow" : "Play slideshow"}>
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <path d={playing ? "M8 5v14M16 5v14" : "M7 4.500v15l12-7.500Z"} />
              </svg>
            </button>
            <span>{dish}</span>
          </div>
          <a href="#steps" onClick={toSteps}>
            How it works <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4v16M5 13l7 7 7-7" /></svg>
          </a>
        </div>
      </header>

      <main className="steps" id="steps">
        <h2>How Twiggy works</h2>
        <div className="track" ref={list}>
          <svg className="route" ref={route} aria-hidden="true"><path className="plan" /><path className="done" /><circle r="10" /></svg>
          <ol>
            <li>
              <div className="disc">
                <svg viewBox="0 0 120 120" aria-hidden="true">
                  <g transform="rotate(-8 54 62)">
                    <rect className="w" x="26" y="12" width="54" height="100" rx="12" />
                    <rect className="y" x="34" y="26" width="38" height="68" rx="3" />
                    <path d="M48 19h10M49 103h8" />
                  </g>
                  <path className="r" d="M66 24h38a10 10 0 0 1 10 10v20a10 10 0 0 1-10 10H80L67 76V64h-1a10 10 0 0 1-10-10V34a10 10 0 0 1 10-10Z" />
                  <g className="wave lw"><path d="M69 40v8" /><path d="M80 34v20" /><path d="M91 38v12" /><path d="M102 41v6" /></g>
                </svg>
              </div>
              <div>
                <h3>Talk to your agent</h3>
                <p>Type or speak and say what you’re craving. Twiggy supports MCP, so the AI agent you already use can order for you.</p>
              </div>
            </li>

            <li>
              <div className="disc">
                <svg viewBox="0 0 120 120" aria-hidden="true">
                  <path className="y" d="M26 40h64l7 70H19Z" />
                  <path d="M42 54V30a16 16 0 0 1 32 0v24" />
                  <circle className="k" cx="42" cy="55" r="2" /><circle className="k" cx="74" cy="55" r="2" />
                  <circle className="r" cx="90" cy="90" r="22" />
                  <path className="lw" strokeWidth="5" d="m80 91 7 7 13-15" />
                </svg>
              </div>
              <div>
                <h3>Place the order</h3>
                <p>The agent reads back your dishes and the total. Say yes and the order is placed.</p>
              </div>
            </li>

            <li>
              <div className="disc">
                <svg viewBox="0 0 120 120" aria-hidden="true">
                  <g className="steam"><path d="M38 24c-6-6 6-10 0-18" /><path d="M82 24c-6-6 6-10 0-18" /></g>
                  <path className="y" d="M26 54c2-16 16-22 34-22s32 6 34 22Z" />
                  <circle className="k" cx="60" cy="27" r="4" />
                  <path className="r" d="M20 64c-8 26 10 48 40 48s48-22 40-48Z" />
                  <path className="lw" d="M31 80c1 8 5 14 11 18" />
                  <rect className="w" x="12" y="54" width="96" height="11" rx="5.500" />
                </svg>
              </div>
              <div>
                <h3>Food gets prepared</h3>
                <p>The restaurant starts cooking, and your agent can tell you how it’s going.</p>
              </div>
            </li>

            <li>
              <div className="disc">
                <svg viewBox="0 0 120 120" aria-hidden="true">
                  <g className="ride">
                    <path className="r" d="M12 92c0-18 10-28 28-28h20l5 16h13L73 40h10c2 18 10 26 20 40l-9 12Z" />
                    <rect className="k" x="38" y="57" width="25" height="7" rx="3.500" />
                    <rect className="y" x="8" y="22" width="38" height="32" rx="4" />
                    <path d="M20 22v10h14V22M24 54v10M78 40l-4-12H63" />
                    <circle className="y" cx="86" cy="45" r="5" />
                  </g>
                  <circle className="w" cx="32" cy="96" r="14" /><circle className="k" cx="32" cy="96" r="3" />
                  <circle className="w" cx="97" cy="96" r="14" /><circle className="k" cx="97" cy="96" r="3" />
                </svg>
              </div>
              <div>
                <h3>Delivered</h3>
                <p>A rider brings it to your door while it’s still hot.</p>
              </div>
            </li>
          </ol>
        </div>
      </main>

      <footer>
        <strong>TWIGGY</strong>
      </footer>
    </div>
  );
}
